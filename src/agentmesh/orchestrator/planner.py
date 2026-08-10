"""
AgentMesh Planner — Goal decomposition into executable sub-tasks.

The planner turns a natural-language goal into a :class:`Plan` of ordered
:class:`SubTask` objects and can compile that plan into a
:class:`~agentmesh.orchestrator.workflow.WorkflowGraph`.

Two strategies are available:

- :class:`HeuristicPlanner` — deterministic, offline. Splits the goal on
  enumerations/connectives, classifies each fragment into a capability
  (research / analysis / implementation / review / synthesis) and assigns the
  best-matching agent. Always available, used as the fallback.
- :class:`LLMPlanner` — asks a configured provider for a JSON plan and falls
  back to the heuristic planner when the provider is unavailable or returns
  something unparseable.

:class:`Planner` is the facade that picks a strategy automatically.
"""

from __future__ import annotations

import json
import re
import uuid
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence

import structlog
from pydantic import BaseModel, Field

from agentmesh.core.exceptions import ValidationError
from agentmesh.core.models import AgentConfig, AgentRole, WorkflowDefinition, WorkflowTopology
from agentmesh.orchestrator.workflow import WorkflowGraph, WorkflowStep

logger = structlog.get_logger("agentmesh.orchestrator.planner")


class Capability(str, Enum):
    """Coarse skill buckets used to match sub-tasks with agents."""

    RESEARCH = "research"
    ANALYSIS = "analysis"
    IMPLEMENTATION = "implementation"
    REVIEW = "review"
    SYNTHESIS = "synthesis"


#: Keyword signals for capability classification (lower-cased substrings).
CAPABILITY_KEYWORDS: Dict[Capability, tuple[str, ...]] = {
    Capability.RESEARCH: (
        "research", "find", "search", "gather", "collect", "investigate", "explore",
        "调研", "搜索", "收集", "查找",
    ),
    Capability.ANALYSIS: (
        "analyze", "analyse", "compare", "evaluate", "assess", "measure", "profile",
        "分析", "评估", "对比",
    ),
    Capability.IMPLEMENTATION: (
        "implement", "build", "write", "create", "generate", "code", "develop", "refactor",
        "实现", "构建", "编写", "生成",
    ),
    Capability.REVIEW: (
        "review", "verify", "validate", "test", "check", "audit", "qa",
        "审查", "校验", "测试",
    ),
    Capability.SYNTHESIS: (
        "summarize", "summarise", "report", "aggregate", "conclude", "combine", "merge",
        "总结", "汇总", "报告",
    ),
}

#: Preferred agent role per capability.
CAPABILITY_ROLE: Dict[Capability, AgentRole] = {
    Capability.RESEARCH: AgentRole.WORKER,
    Capability.ANALYSIS: AgentRole.WORKER,
    Capability.IMPLEMENTATION: AgentRole.WORKER,
    Capability.REVIEW: AgentRole.REVIEWER,
    Capability.SYNTHESIS: AgentRole.ORCHESTRATOR,
}

_SPLIT_PATTERN = re.compile(
    r"(?:^\s*\d+[\.\)]\s*)|(?:\n\s*[-*]\s+)|(?:;\s*)|(?:\n+)|(?:\s+then\s+)|(?:，然后)|(?:。\s*)",
    re.IGNORECASE,
)


class SubTask(BaseModel):
    """One unit of work produced by the planner."""

    task_id: str = Field(default_factory=lambda: f"sub-{uuid.uuid4().hex[:10]}")
    description: str
    capability: Capability = Capability.IMPLEMENTATION
    agent_id: str = ""
    depends_on: List[str] = Field(default_factory=list)
    order: int = 0
    estimated_effort: int = 1
    acceptance: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)


class Plan(BaseModel):
    """An ordered decomposition of a goal."""

    plan_id: str = Field(default_factory=lambda: f"plan-{uuid.uuid4().hex[:10]}")
    goal: str
    strategy: str = "heuristic"
    subtasks: List[SubTask] = Field(default_factory=list)
    parallelizable: bool = False
    notes: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def get(self, task_id: str) -> Optional[SubTask]:
        return next((t for t in self.subtasks if t.task_id == task_id), None)

    def roots(self) -> List[SubTask]:
        return [t for t in self.subtasks if not t.depends_on]

    def total_effort(self) -> int:
        return sum(t.estimated_effort for t in self.subtasks)

    def describe(self) -> str:
        lines = [f"Plan for: {self.goal}", f"Strategy: {self.strategy}", ""]
        for index, task in enumerate(self.subtasks, start=1):
            deps = f" (after {', '.join(task.depends_on)})" if task.depends_on else ""
            lines.append(f"{index}. [{task.capability.value}] {task.description}{deps}")
        return "\n".join(lines)

    def __len__(self) -> int:
        return len(self.subtasks)


def classify(text: str) -> Capability:
    """Classify a task fragment into a :class:`Capability`."""
    lowered = text.lower()
    scores: Dict[Capability, int] = {}
    for capability, keywords in CAPABILITY_KEYWORDS.items():
        scores[capability] = sum(1 for keyword in keywords if keyword in lowered)
    best = max(scores.items(), key=lambda item: item[1])
    return best[0] if best[1] > 0 else Capability.IMPLEMENTATION


def split_goal(goal: str, max_parts: int = 8) -> List[str]:
    """Split a goal into candidate sub-task fragments."""
    parts = [p.strip(" \t-*.·、") for p in _SPLIT_PATTERN.split(goal) if p and p.strip(" \t-*.·、")]
    # Drop fragments that are too short to be actionable.
    parts = [p for p in parts if len(p) >= 3]
    if not parts:
        parts = [goal.strip()]
    return parts[:max_parts]


class PlanningStrategy(ABC):
    """Strategy interface for goal decomposition."""

    name = "abstract"

    @abstractmethod
    async def decompose(self, goal: str, agents: Sequence[AgentConfig], max_subtasks: int) -> Plan:
        """Produce a plan for the goal."""


class HeuristicPlanner(PlanningStrategy):
    """Deterministic, dependency-free planner. Always available."""

    name = "heuristic"

    async def decompose(self, goal: str, agents: Sequence[AgentConfig], max_subtasks: int = 8) -> Plan:
        if not goal or not goal.strip():
            raise ValidationError("Cannot plan an empty goal")

        fragments = split_goal(goal, max_parts=max_subtasks)
        plan = Plan(goal=goal, strategy=self.name)

        previous_id: Optional[str] = None
        for index, fragment in enumerate(fragments):
            capability = classify(fragment)
            subtask = SubTask(
                description=fragment,
                capability=capability,
                order=index,
                agent_id=self._match_agent(capability, agents, index),
                depends_on=[previous_id] if previous_id and capability in (
                    Capability.REVIEW,
                    Capability.SYNTHESIS,
                ) else [],
                estimated_effort=self._estimate(fragment),
                acceptance=f"'{fragment[:60]}' produces a concrete, checkable artifact",
            )
            plan.subtasks.append(subtask)
            previous_id = subtask.task_id

        # A single fragment that is not already a synthesis step gets a closing
        # summary so the workflow always ends with a consolidated result.
        if len(plan.subtasks) > 1 and plan.subtasks[-1].capability is not Capability.SYNTHESIS:
            closing = SubTask(
                description=f"Consolidate the results for: {goal.strip()[:120]}",
                capability=Capability.SYNTHESIS,
                order=len(plan.subtasks),
                agent_id=self._match_agent(Capability.SYNTHESIS, agents, len(plan.subtasks)),
                depends_on=[t.task_id for t in plan.subtasks],
                acceptance="A single answer that covers every sub-task result",
            )
            plan.subtasks.append(closing)

        plan.parallelizable = all(not t.depends_on for t in plan.subtasks[:-1])
        return plan

    @staticmethod
    def _estimate(fragment: str) -> int:
        words = len(fragment.split())
        if words <= 5:
            return 1
        if words <= 15:
            return 2
        return 3

    @staticmethod
    def _match_agent(capability: Capability, agents: Sequence[AgentConfig], index: int) -> str:
        if not agents:
            return ""
        keywords = CAPABILITY_KEYWORDS[capability]
        preferred_role = CAPABILITY_ROLE[capability]

        # 1) name/system-prompt keyword match
        for agent in agents:
            haystack = f"{agent.name} {agent.system_prompt}".lower()
            if any(keyword in haystack for keyword in keywords):
                return agent.agent_id
        # 2) role match
        for agent in agents:
            if agent.role is preferred_role:
                return agent.agent_id
        # 3) round-robin
        return agents[index % len(agents)].agent_id


class LLMPlanner(PlanningStrategy):
    """
    Provider-backed planner.

    Sends a strict JSON contract to the model and validates the response. Any
    failure (missing provider, network error, malformed JSON) degrades to the
    heuristic planner so planning never blocks a workflow.
    """

    name = "llm"

    PROMPT = (
        "You are a planning module for a multi-agent system.\n"
        "Decompose the GOAL into at most {max_subtasks} concrete sub-tasks.\n"
        "Respond with JSON only, matching exactly:\n"
        '{{"subtasks": [{{"description": str, "capability": '
        '"research|analysis|implementation|review|synthesis", "depends_on": [int]}}]}}\n'
        "depends_on holds zero-based indices of earlier sub-tasks.\n\n"
        "AVAILABLE AGENTS:\n{agents}\n\nGOAL:\n{goal}"
    )

    def __init__(self, provider_registry: Any = None, provider: str = "", model: str = ""):
        self._registry = provider_registry
        self._provider = provider
        self._model = model
        self._fallback = HeuristicPlanner()

    async def decompose(self, goal: str, agents: Sequence[AgentConfig], max_subtasks: int = 8) -> Plan:
        raw = await self._ask_model(goal, agents, max_subtasks)
        if raw is None:
            return await self._fallback.decompose(goal, agents, max_subtasks)

        parsed = self._parse(raw)
        if not parsed:
            logger.warning("llm_plan_unparseable_falling_back")
            return await self._fallback.decompose(goal, agents, max_subtasks)

        plan = Plan(goal=goal, strategy=self.name, notes="Generated by LLM planner")
        created: List[SubTask] = []
        for index, item in enumerate(parsed[:max_subtasks]):
            capability = self._coerce_capability(item.get("capability"))
            subtask = SubTask(
                description=str(item.get("description", "")).strip() or f"Sub-task {index + 1}",
                capability=capability,
                order=index,
                agent_id=HeuristicPlanner._match_agent(capability, agents, index),
            )
            created.append(subtask)

        for index, item in enumerate(parsed[:max_subtasks]):
            for dependency in item.get("depends_on", []) or []:
                if isinstance(dependency, int) and 0 <= dependency < len(created) and dependency != index:
                    created[index].depends_on.append(created[dependency].task_id)

        plan.subtasks = created
        plan.parallelizable = all(not t.depends_on for t in created)
        return plan

    async def _ask_model(self, goal: str, agents: Sequence[AgentConfig], max_subtasks: int) -> Optional[str]:
        if self._registry is None:
            return None
        provider = self._provider or getattr(self._registry, "_default_provider", "openai")
        available = getattr(self._registry, "available_providers", [])
        if provider not in available:
            logger.debug("llm_planner_provider_unavailable", provider=provider)
            return None

        agent_lines = "\n".join(f"- {a.name} ({a.role.value}): {a.system_prompt[:120]}" for a in agents) or "- none"
        prompt = self.PROMPT.format(max_subtasks=max_subtasks, agents=agent_lines, goal=goal)
        try:
            response = await self._registry.chat(
                provider,
                [{"role": "user", "content": prompt}],
                model=self._model,
                temperature=0.2,
                max_tokens=1200,
            )
            return response.content
        except Exception as exc:  # noqa: BLE001 - planner must not break workflows
            logger.warning("llm_planner_request_failed", error=str(exc))
            return None

    @staticmethod
    def _parse(raw: str) -> List[Dict[str, Any]]:
        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
            text = re.sub(r"```$", "", text).strip()
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end == -1:
            return []
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return []
        subtasks = data.get("subtasks")
        return subtasks if isinstance(subtasks, list) else []

    @staticmethod
    def _coerce_capability(value: Any) -> Capability:
        try:
            return Capability(str(value).lower())
        except ValueError:
            return Capability.IMPLEMENTATION


class Planner:
    """
    Planning facade.

    Picks :class:`LLMPlanner` when a provider registry is supplied and the
    requested provider is configured, otherwise the deterministic
    :class:`HeuristicPlanner`.
    """

    def __init__(
        self,
        provider_registry: Any = None,
        provider: str = "",
        model: str = "",
        max_subtasks: int = 8,
    ):
        self.max_subtasks = max_subtasks
        self._heuristic = HeuristicPlanner()
        self._llm = LLMPlanner(provider_registry, provider, model) if provider_registry else None

    @property
    def strategy_name(self) -> str:
        return self._llm.name if self._llm else self._heuristic.name

    async def plan(
        self,
        goal: str,
        agents: Sequence[AgentConfig] = (),
        max_subtasks: Optional[int] = None,
    ) -> Plan:
        """Decompose a goal into a :class:`Plan`."""
        limit = max_subtasks or self.max_subtasks
        strategy: PlanningStrategy = self._llm or self._heuristic
        plan = await strategy.decompose(goal, list(agents), limit)
        logger.info(
            "plan_created",
            plan_id=plan.plan_id,
            strategy=plan.strategy,
            subtasks=len(plan.subtasks),
            effort=plan.total_effort(),
        )
        return plan

    def to_graph(
        self,
        plan: Plan,
        agents: Sequence[AgentConfig] = (),
        name: str = "",
        topology: WorkflowTopology = WorkflowTopology.DAG,
    ) -> WorkflowGraph:
        """Compile a plan into an executable :class:`WorkflowGraph`."""
        graph = WorkflowGraph(
            name=name or f"plan-{plan.plan_id}",
            description=plan.goal,
            topology=topology,
        )
        by_agent = {a.agent_id: a for a in agents}
        for agent in agents:
            graph.register_agent(agent)

        id_map: Dict[str, str] = {}
        for subtask in plan.subtasks:
            agent = by_agent.get(subtask.agent_id)
            step = WorkflowStep(
                name=subtask.description[:60] or subtask.task_id,
                agent_id=subtask.agent_id if agent else "",
                instruction=subtask.description,
                metadata={
                    "capability": subtask.capability.value,
                    "acceptance": subtask.acceptance,
                    "subtask_id": subtask.task_id,
                },
            )
            graph.add_step(step, agent)
            id_map[subtask.task_id] = step.step_id

        for subtask in plan.subtasks:
            target = graph.get_step(id_map[subtask.task_id])
            if target is None:
                continue
            for dependency in subtask.depends_on:
                mapped = id_map.get(dependency)
                if mapped:
                    target.requires(mapped)

        graph.validate()
        return graph

    async def plan_workflow(
        self,
        goal: str,
        agents: Sequence[AgentConfig],
        name: str = "",
        topology: WorkflowTopology = WorkflowTopology.DAG,
    ) -> WorkflowDefinition:
        """One-shot: goal in, runnable :class:`WorkflowDefinition` out."""
        plan = await self.plan(goal, agents)
        graph = self.to_graph(plan, agents, name=name or goal[:48], topology=topology)
        definition = graph.to_definition()
        definition.metadata["plan"] = plan.model_dump(mode="json")
        return definition


__all__ = [
    "CAPABILITY_KEYWORDS",
    "CAPABILITY_ROLE",
    "Capability",
    "HeuristicPlanner",
    "LLMPlanner",
    "Plan",
    "Planner",
    "PlanningStrategy",
    "SubTask",
    "classify",
    "split_goal",
]
