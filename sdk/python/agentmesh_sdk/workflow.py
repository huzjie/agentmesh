"""
Workflow models and builder.

:class:`Workflow` mirrors ``agentmesh.core.models.WorkflowDefinition`` so that
``workflow.to_payload()`` is a valid body for both
``POST /api/v1/workflows`` and ``POST /api/v1/workflows/{workflow_id}/execute``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field

from .agent import Agent
from .exceptions import ValidationError

__all__ = [
    "WorkflowTopology",
    "WorkflowStatus",
    "Workflow",
    "WorkflowRunResult",
    "ExecutionSummary",
    "WorkflowBuilder",
]


class WorkflowTopology(str, Enum):
    """Mirrors ``agentmesh.core.models.WorkflowTopology``."""

    SEQUENTIAL = "sequential"
    PARALLEL = "parallel"
    DAG = "dag"
    ROUTER = "router"
    SWARM = "swarm"


class WorkflowStatus(str, Enum):
    """Mirrors ``agentmesh.core.models.WorkflowStatus``."""

    PENDING = "pending"
    RUNNING = "running"
    PARTIAL = "partial"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _new_workflow_id() -> str:
    return f"wf-{uuid.uuid4().hex[:12]}"


class Workflow(BaseModel):
    """
    A workflow definition.

    Field names match ``WorkflowDefinition``: ``workflow_id, name, description,
    topology, agents, edges, conditions, timeout, auto_retry, max_retries,
    metadata``.

    ``edges`` entries use the ``{"from": <agent_id>, "to": <agent_id>}`` shape
    consumed by ``WorkflowOrchestrator._execute_dag``.
    """

    model_config = ConfigDict(extra="ignore")

    workflow_id: str = Field(default_factory=_new_workflow_id)
    name: str
    description: str = ""
    topology: WorkflowTopology = WorkflowTopology.SEQUENTIAL
    agents: List[Agent] = Field(default_factory=list)
    edges: List[Dict[str, str]] = Field(default_factory=list)
    conditions: Dict[str, str] = Field(default_factory=dict)
    timeout: int = 3600
    auto_retry: bool = True
    max_retries: int = 3
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def to_payload(self) -> Dict[str, Any]:
        """JSON body for the workflow create/execute endpoints."""
        return self.model_dump(mode="json")

    @classmethod
    def from_api(cls, data: Mapping[str, Any]) -> "Workflow":
        return cls.model_validate(dict(data))

    def agent_by_name(self, name: str) -> Optional[Agent]:
        return next((a for a in self.agents if a.name == name), None)

    def __str__(self) -> str:
        names = ", ".join(a.name for a in self.agents)
        return f"Workflow({self.name}, topology={self.topology.value}, agents=[{names}])"


class WorkflowRunResult(BaseModel):
    """
    Response of ``POST /api/v1/workflows/{workflow_id}/execute``.

    Server shape: ``{execution_id, status, results, errors, duration}``.
    """

    model_config = ConfigDict(extra="ignore")

    execution_id: str
    status: WorkflowStatus
    results: Dict[str, Any] = Field(default_factory=dict)
    errors: List[str] = Field(default_factory=list)
    duration: float = 0.0

    @property
    def succeeded(self) -> bool:
        return self.status == WorkflowStatus.COMPLETED and not self.errors

    def result_for(self, agent: Agent | str) -> Any:
        """Look up one agent's output from ``results`` (keyed by ``agent_id``)."""
        agent_id = agent.agent_id if isinstance(agent, Agent) else agent
        return self.results.get(agent_id)

    def raise_for_status(self) -> "WorkflowRunResult":
        """Raise :class:`~agentmesh_sdk.exceptions.WorkflowError` if the run failed."""
        if not self.succeeded:
            from .exceptions import WorkflowError

            raise WorkflowError(
                f"Workflow execution {self.execution_id} finished with status "
                f"'{self.status.value}'",
                execution_id=self.execution_id,
                errors=self.errors,
            )
        return self

    def __str__(self) -> str:
        return (
            f"WorkflowRunResult({self.execution_id}, status={self.status.value}, "
            f"agents={len(self.results)}, duration={self.duration:.2f}s)"
        )


class ExecutionSummary(BaseModel):
    """One entry of ``GET /api/v1/workflows/executions``."""

    model_config = ConfigDict(extra="ignore")

    execution_id: str
    workflow_id: str
    status: WorkflowStatus
    started_at: Optional[datetime] = None
    current_step: int = 0
    total_steps: int = 0

    @property
    def progress(self) -> float:
        if self.total_steps <= 0:
            return 0.0
        return min(1.0, self.current_step / self.total_steps)

    def __str__(self) -> str:
        return (
            f"{self.execution_id}  wf={self.workflow_id}  {self.status.value:<10} "
            f"step {self.current_step}/{self.total_steps}"
        )


class WorkflowBuilder:
    """
    Fluent builder for :class:`Workflow`.

    Chaining agents implicitly creates DAG edges, so the same builder works for
    ``sequential`` and ``dag`` topologies:

    >>> from agentmesh_sdk import AgentBuilder
    >>> planner = AgentBuilder("Planner").build()
    >>> writer = AgentBuilder("Writer").build()
    >>> wf = (
    ...     WorkflowBuilder("Research pipeline")
    ...     .describe("Plan then write")
    ...     .topology(WorkflowTopology.SEQUENTIAL)
    ...     .chain(planner, writer)
    ...     .build()
    ... )
    >>> [e["from"] == planner.agent_id for e in wf.edges]
    [True]
    """

    def __init__(self, name: str = "", workflow_id: Optional[str] = None) -> None:
        self._name = name
        self._workflow_id = workflow_id or _new_workflow_id()
        self._description = ""
        self._topology: WorkflowTopology = WorkflowTopology.SEQUENTIAL
        self._agents: List[Agent] = []
        self._edges: List[Dict[str, str]] = []
        self._conditions: Dict[str, str] = {}
        self._timeout = 3600
        self._auto_retry = True
        self._max_retries = 3
        self._metadata: Dict[str, Any] = {}

    def name(self, name: str) -> "WorkflowBuilder":
        self._name = name
        return self

    def workflow_id(self, workflow_id: str) -> "WorkflowBuilder":
        self._workflow_id = workflow_id
        return self

    def describe(self, description: str) -> "WorkflowBuilder":
        """Set the description — the orchestrator passes it to agents as the task."""
        self._description = description
        return self

    def topology(self, topology: WorkflowTopology | str) -> "WorkflowBuilder":
        self._topology = (
            WorkflowTopology(topology) if not isinstance(topology, WorkflowTopology) else topology
        )
        return self

    def step(self, agent: Agent) -> "WorkflowBuilder":
        """Append a single agent step (no edge created)."""
        self._add_agent(agent)
        return self

    def steps(self, agents: Iterable[Agent]) -> "WorkflowBuilder":
        for agent in agents:
            self._add_agent(agent)
        return self

    def chain(self, *agents: Agent) -> "WorkflowBuilder":
        """Append agents and wire ``a -> b -> c`` edges between them."""
        if not agents:
            return self

        previous: Optional[Agent] = self._agents[-1] if self._agents else None
        for agent in agents:
            self._add_agent(agent)
            if previous is not None:
                self.edge(previous, agent)
            previous = agent
        return self

    def edge(self, source: Agent | str, target: Agent | str) -> "WorkflowBuilder":
        """Add an explicit dependency edge (used by the ``dag`` topology)."""
        from_id = source.agent_id if isinstance(source, Agent) else source
        to_id = target.agent_id if isinstance(target, Agent) else target
        known = {a.agent_id for a in self._agents}
        for agent_id in (from_id, to_id):
            if agent_id not in known:
                raise ValidationError(
                    f"Edge references unknown agent_id {agent_id!r}; add the agent first"
                )
        edge = {"from": from_id, "to": to_id}
        if edge not in self._edges:
            self._edges.append(edge)
        return self

    def condition(self, key: str, expression: str) -> "WorkflowBuilder":
        self._conditions[key] = expression
        return self

    def timeout(self, seconds: int) -> "WorkflowBuilder":
        if seconds <= 0:
            raise ValidationError(f"timeout must be > 0, got {seconds}")
        self._timeout = seconds
        return self

    def retries(self, max_retries: int, auto_retry: bool = True) -> "WorkflowBuilder":
        if max_retries < 0:
            raise ValidationError(f"max_retries must be >= 0, got {max_retries}")
        self._max_retries = max_retries
        self._auto_retry = auto_retry
        return self

    def meta(self, **metadata: Any) -> "WorkflowBuilder":
        self._metadata.update(metadata)
        return self

    def build(self) -> Workflow:
        if not self._name:
            raise ValidationError("Workflow name is required - call .name(...) first")
        if not self._agents:
            raise ValidationError("A workflow needs at least one agent")
        if self._topology == WorkflowTopology.ROUTER and len(self._agents) < 2:
            raise ValidationError(
                "Router topology needs a router agent plus at least one worker agent"
            )
        if self._topology == WorkflowTopology.DAG and not self._edges:
            raise ValidationError(
                "DAG topology needs edges - use .chain(...) or .edge(a, b)"
            )
        return Workflow(
            workflow_id=self._workflow_id,
            name=self._name,
            description=self._description,
            topology=self._topology,
            agents=list(self._agents),
            edges=list(self._edges),
            conditions=dict(self._conditions),
            timeout=self._timeout,
            auto_retry=self._auto_retry,
            max_retries=self._max_retries,
            metadata=dict(self._metadata),
        )

    # --- internals ------------------------------------------------------------

    def _add_agent(self, agent: Agent) -> None:
        if any(a.agent_id == agent.agent_id for a in self._agents):
            return
        self._agents.append(agent)


def edges_from_sequence(agents: Sequence[Agent]) -> List[Dict[str, str]]:
    """Build linear ``from -> to`` edges for a sequence of agents."""
    return [
        {"from": agents[i].agent_id, "to": agents[i + 1].agent_id}
        for i in range(len(agents) - 1)
    ]
