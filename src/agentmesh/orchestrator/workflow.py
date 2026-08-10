"""
AgentMesh Workflow Graph — Topology construction and validation.

A :class:`WorkflowGraph` is the authoring-time representation of a multi-agent
workflow: a set of :class:`WorkflowStep` nodes plus dependency edges. It can be
validated (cycle detection, dangling references), split into parallel execution
layers, and compiled into the runtime
:class:`~agentmesh.core.models.WorkflowDefinition` consumed by the orchestrator.

Five topology builders are provided:

``sequential``   A -> B -> C
``parallel``     fan-out from a single entry
``hierarchical`` supervisor -> workers -> supervisor
``debate``       N debaters over R rounds, then a judge
``reducer``      map/reduce: mappers in parallel then one reducer
"""

from __future__ import annotations

import uuid
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

import structlog
from pydantic import BaseModel, Field

from agentmesh.core.exceptions import ValidationError, WorkflowError
from agentmesh.core.models import (
    AgentConfig,
    AgentRole,
    WorkflowDefinition,
    WorkflowTopology,
)

logger = structlog.get_logger("agentmesh.orchestrator.workflow")


class StepKind(str, Enum):
    """What a step does when the engine reaches it."""

    AGENT = "agent"
    GATE = "gate"
    AGGREGATE = "aggregate"
    BRANCH = "branch"


class WorkflowStep(BaseModel):
    """A single node in a :class:`WorkflowGraph`."""

    step_id: str = Field(default_factory=lambda: f"step-{uuid.uuid4().hex[:10]}")
    name: str
    agent_id: str = ""
    kind: StepKind = StepKind.AGENT
    depends_on: List[str] = Field(default_factory=list)
    instruction: str = ""
    condition: str = ""
    timeout: int = 300
    max_retries: int = 1
    optional: bool = False
    params: Dict[str, Any] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def requires(self, step_id: str) -> "WorkflowStep":
        """Declare a dependency (fluent)."""
        if step_id not in self.depends_on:
            self.depends_on.append(step_id)
        return self


class WorkflowGraph:
    """
    Mutable DAG of workflow steps.

    Steps are keyed by ``step_id``; edges are stored on the steps themselves as
    ``depends_on`` so the graph can round-trip through
    :class:`WorkflowDefinition` without losing information.
    """

    def __init__(
        self,
        name: str,
        description: str = "",
        topology: WorkflowTopology = WorkflowTopology.DAG,
        workflow_id: Optional[str] = None,
    ):
        self.workflow_id = workflow_id or f"wf-{uuid.uuid4().hex[:12]}"
        self.name = name
        self.description = description
        self.topology = topology
        self._steps: Dict[str, WorkflowStep] = {}
        self._agents: Dict[str, AgentConfig] = {}
        self._order: List[str] = []
        self.metadata: Dict[str, Any] = {}

    # --- construction ---

    def add_step(self, step: WorkflowStep, agent: Optional[AgentConfig] = None) -> WorkflowStep:
        """Add a step, optionally binding the agent that executes it."""
        if step.step_id in self._steps:
            raise ValidationError(f"Duplicate step id: {step.step_id}")
        if agent is not None:
            self._agents[agent.agent_id] = agent
            step.agent_id = step.agent_id or agent.agent_id
        self._steps[step.step_id] = step
        self._order.append(step.step_id)
        return step

    def add_agent_step(
        self,
        name: str,
        agent: AgentConfig,
        depends_on: Sequence[str] = (),
        instruction: str = "",
        **kwargs: Any,
    ) -> WorkflowStep:
        """Shorthand for adding an agent-backed step."""
        step = WorkflowStep(
            name=name,
            agent_id=agent.agent_id,
            depends_on=list(depends_on),
            instruction=instruction,
            **kwargs,
        )
        return self.add_step(step, agent)

    def add_edge(self, from_step: str, to_step: str) -> None:
        """Create a dependency edge ``from_step -> to_step``."""
        if from_step not in self._steps:
            raise ValidationError(f"Unknown source step: {from_step}")
        if to_step not in self._steps:
            raise ValidationError(f"Unknown target step: {to_step}")
        target = self._steps[to_step]
        if from_step not in target.depends_on:
            target.depends_on.append(from_step)

    def register_agent(self, agent: AgentConfig) -> AgentConfig:
        """Attach an agent config without creating a step for it."""
        self._agents[agent.agent_id] = agent
        return agent

    # --- inspection ---

    @property
    def steps(self) -> List[WorkflowStep]:
        return [self._steps[sid] for sid in self._order]

    @property
    def agents(self) -> List[AgentConfig]:
        return list(self._agents.values())

    def get_step(self, step_id: str) -> Optional[WorkflowStep]:
        return self._steps.get(step_id)

    def get_agent(self, agent_id: str) -> Optional[AgentConfig]:
        return self._agents.get(agent_id)

    def dependents(self, step_id: str) -> List[WorkflowStep]:
        """Steps that depend on the given step."""
        return [s for s in self.steps if step_id in s.depends_on]

    def roots(self) -> List[WorkflowStep]:
        """Steps with no dependencies."""
        return [s for s in self.steps if not s.depends_on]

    def leaves(self) -> List[WorkflowStep]:
        """Steps nothing depends on."""
        referenced: Set[str] = set()
        for step in self.steps:
            referenced.update(step.depends_on)
        return [s for s in self.steps if s.step_id not in referenced]

    # --- validation & ordering ---

    def validate(self) -> None:
        """
        Validate the graph.

        Raises :class:`ValidationError` on dangling references, unknown agents
        or cycles.
        """
        if not self._steps:
            raise ValidationError(f"Workflow '{self.name}' has no steps")

        for step in self.steps:
            for dependency in step.depends_on:
                if dependency not in self._steps:
                    raise ValidationError(f"Step '{step.name}' depends on unknown step '{dependency}'")
            if step.kind is StepKind.AGENT and step.agent_id and step.agent_id not in self._agents:
                raise ValidationError(f"Step '{step.name}' references unregistered agent '{step.agent_id}'")

        cycle = self.find_cycle()
        if cycle:
            raise ValidationError(f"Workflow '{self.name}' contains a cycle: {' -> '.join(cycle)}")

    def find_cycle(self) -> Optional[List[str]]:
        """Return one cycle as a list of step ids, or None when acyclic."""
        WHITE, GREY, BLACK = 0, 1, 2
        colors: Dict[str, int] = {sid: WHITE for sid in self._steps}
        stack: List[str] = []

        def visit(node: str) -> Optional[List[str]]:
            colors[node] = GREY
            stack.append(node)
            for dependency in self._steps[node].depends_on:
                if dependency not in colors:
                    continue
                if colors[dependency] == GREY:
                    start = stack.index(dependency)
                    return stack[start:] + [dependency]
                if colors[dependency] == WHITE:
                    found = visit(dependency)
                    if found:
                        return found
            colors[node] = BLACK
            stack.pop()
            return None

        for step_id in self._steps:
            if colors[step_id] == WHITE:
                cycle = visit(step_id)
                if cycle:
                    return cycle
        return None

    def topological_order(self) -> List[WorkflowStep]:
        """Steps in dependency-respecting order."""
        return [step for layer in self.layers() for step in layer]

    def layers(self) -> List[List[WorkflowStep]]:
        """
        Group steps into layers that can execute in parallel.

        Layer *n* only depends on steps in layers ``< n``.
        """
        remaining = {sid: set(step.depends_on) for sid, step in self._steps.items()}
        resolved: Set[str] = set()
        result: List[List[WorkflowStep]] = []

        while remaining:
            ready = [sid for sid, deps in remaining.items() if deps <= resolved]
            if not ready:
                raise WorkflowError(
                    f"Cannot linearize workflow '{self.name}': unresolved dependencies remain",
                    workflow_id=self.workflow_id,
                )
            ready.sort(key=self._order.index)
            result.append([self._steps[sid] for sid in ready])
            resolved.update(ready)
            for sid in ready:
                remaining.pop(sid)
        return result

    @property
    def depth(self) -> int:
        """Number of sequential layers."""
        return len(self.layers())

    @property
    def width(self) -> int:
        """Maximum parallelism across layers."""
        return max((len(layer) for layer in self.layers()), default=0)

    # --- compilation ---

    def to_definition(self, timeout: int = 3600, max_retries: int = 3) -> WorkflowDefinition:
        """Compile the graph into a runtime :class:`WorkflowDefinition`."""
        self.validate()
        ordered_agents: List[AgentConfig] = []
        seen: Set[str] = set()
        for step in self.topological_order():
            agent = self._agents.get(step.agent_id)
            if agent is not None and agent.agent_id not in seen:
                ordered_agents.append(agent)
                seen.add(agent.agent_id)
        for agent in self._agents.values():
            if agent.agent_id not in seen:
                ordered_agents.append(agent)
                seen.add(agent.agent_id)

        edges: List[Dict[str, str]] = []
        for step in self.steps:
            for dependency in step.depends_on:
                source = self._steps[dependency]
                if source.agent_id and step.agent_id:
                    edges.append({"from": source.agent_id, "to": step.agent_id})

        return WorkflowDefinition(
            workflow_id=self.workflow_id,
            name=self.name,
            description=self.description,
            topology=self.topology,
            agents=ordered_agents,
            edges=edges,
            conditions={s.step_id: s.condition for s in self.steps if s.condition},
            timeout=timeout,
            max_retries=max_retries,
            metadata={**self.metadata, "steps": [s.model_dump(mode="json") for s in self.steps]},
        )

    @classmethod
    def from_definition(cls, definition: WorkflowDefinition) -> "WorkflowGraph":
        """Rebuild a graph from a compiled definition."""
        graph = cls(
            name=definition.name,
            description=definition.description,
            topology=definition.topology,
            workflow_id=definition.workflow_id,
        )
        graph.metadata = {k: v for k, v in definition.metadata.items() if k != "steps"}

        for agent in definition.agents:
            graph.register_agent(agent)

        serialized_steps = definition.metadata.get("steps")
        if isinstance(serialized_steps, list) and serialized_steps:
            for raw in serialized_steps:
                graph.add_step(WorkflowStep(**raw))
            return graph

        # No step metadata: reconstruct one step per agent using the edges.
        by_agent: Dict[str, WorkflowStep] = {}
        for agent in definition.agents:
            step = graph.add_step(WorkflowStep(name=agent.name, agent_id=agent.agent_id), agent)
            by_agent[agent.agent_id] = step
        for edge in definition.edges:
            source = by_agent.get(edge.get("from", ""))
            target = by_agent.get(edge.get("to", ""))
            if source and target:
                target.requires(source.step_id)
        return graph

    def describe(self) -> Dict[str, Any]:
        """Human/JSON friendly summary used by the API."""
        return {
            "workflow_id": self.workflow_id,
            "name": self.name,
            "topology": self.topology.value,
            "steps": len(self._steps),
            "agents": len(self._agents),
            "depth": self.depth,
            "width": self.width,
            "layers": [[s.name for s in layer] for layer in self.layers()],
        }

    def __len__(self) -> int:
        return len(self._steps)

    def __repr__(self) -> str:
        return f"WorkflowGraph(name={self.name!r}, steps={len(self._steps)}, topology={self.topology.value})"


# --- topology builders ---------------------------------------------------


def build_sequential(name: str, agents: Sequence[AgentConfig], description: str = "") -> WorkflowGraph:
    """Chain agents so each one consumes the previous agent's output."""
    if not agents:
        raise ValidationError("Sequential workflow requires at least one agent")

    graph = WorkflowGraph(name, description, WorkflowTopology.SEQUENTIAL)
    previous: Optional[WorkflowStep] = None
    for index, agent in enumerate(agents):
        step = graph.add_agent_step(
            name=agent.name,
            agent=agent,
            depends_on=[previous.step_id] if previous else [],
            instruction=f"Step {index + 1} of {len(agents)}",
        )
        previous = step
    graph.validate()
    return graph


def build_parallel(name: str, agents: Sequence[AgentConfig], description: str = "") -> WorkflowGraph:
    """Run every agent concurrently on the same input."""
    if not agents:
        raise ValidationError("Parallel workflow requires at least one agent")

    graph = WorkflowGraph(name, description, WorkflowTopology.PARALLEL)
    for agent in agents:
        graph.add_agent_step(name=agent.name, agent=agent, instruction="Work independently on the shared task")
    graph.validate()
    return graph


def build_hierarchical(
    name: str,
    supervisor: AgentConfig,
    workers: Sequence[AgentConfig],
    description: str = "",
    with_review: bool = True,
) -> WorkflowGraph:
    """
    Supervisor fans work out to workers, then (optionally) reviews the results.

    Produces: ``plan -> [worker_1 .. worker_n] -> review``.
    """
    if not workers:
        raise ValidationError("Hierarchical workflow requires at least one worker")

    graph = WorkflowGraph(name, description, WorkflowTopology.DAG)
    plan = graph.add_agent_step(
        name=f"{supervisor.name} (plan)",
        agent=supervisor,
        instruction="Decompose the goal and assign work to the available workers",
    )

    worker_steps: List[WorkflowStep] = []
    for worker in workers:
        worker_steps.append(
            graph.add_agent_step(
                name=worker.name,
                agent=worker,
                depends_on=[plan.step_id],
                instruction="Execute the assigned sub-task",
            )
        )

    if with_review:
        graph.add_step(
            WorkflowStep(
                name=f"{supervisor.name} (review)",
                agent_id=supervisor.agent_id,
                kind=StepKind.AGGREGATE,
                depends_on=[s.step_id for s in worker_steps],
                instruction="Merge worker output and verify the goal is met",
            )
        )

    graph.validate()
    return graph


def build_debate(
    name: str,
    debaters: Sequence[AgentConfig],
    judge: AgentConfig,
    rounds: int = 2,
    description: str = "",
) -> WorkflowGraph:
    """
    Multi-round debate: every debater speaks each round seeing the previous
    round, then a judge produces the verdict.
    """
    if len(debaters) < 2:
        raise ValidationError("Debate workflow requires at least two debaters")
    if rounds < 1:
        raise ValidationError("Debate workflow requires at least one round")

    graph = WorkflowGraph(name, description, WorkflowTopology.SWARM)
    previous_round: List[WorkflowStep] = []

    for round_index in range(1, rounds + 1):
        current_round: List[WorkflowStep] = []
        for debater in debaters:
            step = graph.add_agent_step(
                name=f"{debater.name} r{round_index}",
                agent=debater,
                depends_on=[s.step_id for s in previous_round],
                instruction=(
                    "Present your opening position"
                    if round_index == 1
                    else f"Round {round_index}: rebut the previous round's arguments"
                ),
                params={"round": round_index},
            )
            current_round.append(step)
        previous_round = current_round

    graph.add_agent_step(
        name=f"{judge.name} (verdict)",
        agent=judge,
        depends_on=[s.step_id for s in previous_round],
        instruction="Weigh all arguments and produce the final decision with reasoning",
    )
    graph.validate()
    return graph


def build_reducer(
    name: str,
    mappers: Sequence[AgentConfig],
    reducer: AgentConfig,
    description: str = "",
) -> WorkflowGraph:
    """Map/reduce: mappers run in parallel, a reducer aggregates their output."""
    if not mappers:
        raise ValidationError("Reducer workflow requires at least one mapper")

    graph = WorkflowGraph(name, description, WorkflowTopology.DAG)
    mapper_steps = [
        graph.add_agent_step(
            name=mapper.name,
            agent=mapper,
            instruction="Process your shard of the input",
            params={"shard": index},
        )
        for index, mapper in enumerate(mappers)
    ]
    graph.add_agent_step(
        name=f"{reducer.name} (reduce)",
        agent=reducer,
        depends_on=[s.step_id for s in mapper_steps],
        instruction="Combine all mapper outputs into a single result",
    )
    graph.validate()
    return graph


TOPOLOGY_BUILDERS: Dict[str, Any] = {
    "sequential": build_sequential,
    "parallel": build_parallel,
    "hierarchical": build_hierarchical,
    "debate": build_debate,
    "reducer": build_reducer,
}


class WorkflowBuilder:
    """
    Fluent helper for assembling graphs step by step::

        graph = (WorkflowBuilder("research")
                 .agent(researcher)
                 .then(writer)
                 .then(reviewer)
                 .build())
    """

    def __init__(self, name: str, description: str = "", topology: WorkflowTopology = WorkflowTopology.DAG):
        self._graph = WorkflowGraph(name, description, topology)
        self._last: Optional[WorkflowStep] = None
        self._frontier: List[WorkflowStep] = []

    def agent(self, config: AgentConfig, instruction: str = "") -> "WorkflowBuilder":
        """Add a root-level agent step."""
        step = self._graph.add_agent_step(config.name, config, instruction=instruction)
        self._last = step
        self._frontier = [step]
        return self

    def then(self, config: AgentConfig, instruction: str = "") -> "WorkflowBuilder":
        """Add a step depending on everything currently on the frontier."""
        step = self._graph.add_agent_step(
            config.name,
            config,
            depends_on=[s.step_id for s in self._frontier],
            instruction=instruction,
        )
        self._last = step
        self._frontier = [step]
        return self

    def fan_out(self, configs: Iterable[AgentConfig], instruction: str = "") -> "WorkflowBuilder":
        """Add several parallel steps depending on the current frontier."""
        depends = [s.step_id for s in self._frontier]
        steps = [
            self._graph.add_agent_step(c.name, c, depends_on=depends, instruction=instruction)
            for c in configs
        ]
        if steps:
            self._frontier = steps
            self._last = steps[-1]
        return self

    def gate(self, name: str, condition: str) -> "WorkflowBuilder":
        """Insert a conditional gate on the current frontier."""
        step = self._graph.add_step(
            WorkflowStep(
                name=name,
                kind=StepKind.GATE,
                condition=condition,
                depends_on=[s.step_id for s in self._frontier],
            )
        )
        self._frontier = [step]
        self._last = step
        return self

    def build(self) -> WorkflowGraph:
        self._graph.validate()
        return self._graph

    def build_definition(self) -> WorkflowDefinition:
        return self.build().to_definition()


def make_agent(
    name: str,
    role: AgentRole = AgentRole.WORKER,
    provider: str = "local",
    model: str = "",
    system_prompt: str = "",
) -> AgentConfig:
    """Small helper used by builders, examples and tests."""
    return AgentConfig(
        name=name,
        role=role,
        provider=provider,
        model=model,
        system_prompt=system_prompt or f"You are {name}, a {role.value} agent in an AgentMesh workflow.",
    )


__all__ = [
    "StepKind",
    "TOPOLOGY_BUILDERS",
    "WorkflowBuilder",
    "WorkflowGraph",
    "WorkflowStep",
    "build_debate",
    "build_hierarchical",
    "build_parallel",
    "build_reducer",
    "build_sequential",
    "make_agent",
]
