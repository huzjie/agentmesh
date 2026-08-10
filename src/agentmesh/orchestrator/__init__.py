"""
AgentMesh Orchestrator — Multi-agent workflow orchestration engine.

Supports 5 workflow topologies:
- Sequential: agents execute one after another
- Parallel: agents run concurrently
- DAG: directed acyclic graph with dependencies
- Router: intelligent task routing to specialized agents
- Swarm: decentralized agent swarm with emergent coordination

The package is split into focused submodules:

``engine``
    :class:`WorkflowOrchestrator` (topology execution) and
    :class:`OrchestratorEngine` (scheduling, telemetry, history).
``scheduler``
    Priority-based bounded task scheduler.
``workflow``
    Graph model, topology builders and the fluent :class:`WorkflowBuilder`.
``planner``
    Goal decomposition into agent sub-tasks (heuristic or LLM-driven).

Everything is re-exported here so ``from agentmesh.orchestrator import
WorkflowOrchestrator`` keeps working unchanged.
"""

from __future__ import annotations

import structlog

from agentmesh.orchestrator.engine import (
    OrchestratorEngine,
    WorkflowOrchestrator,
    get_orchestrator,
    set_orchestrator,
)
from agentmesh.orchestrator.planner import (
    Capability,
    HeuristicPlanner,
    LLMPlanner,
    Plan,
    Planner,
    PlanningStrategy,
    SubTask,
    classify,
    split_goal,
)
from agentmesh.orchestrator.scheduler import (
    ScheduledTask,
    Scheduler,
    TaskPriority,
    TaskState,
)
from agentmesh.orchestrator.workflow import (
    TOPOLOGY_BUILDERS,
    StepKind,
    WorkflowBuilder,
    WorkflowGraph,
    WorkflowStep,
    build_debate,
    build_hierarchical,
    build_parallel,
    build_reducer,
    build_sequential,
    make_agent,
)

logger = structlog.get_logger("agentmesh.orchestrator")

__all__ = [
    # engine
    "WorkflowOrchestrator",
    "OrchestratorEngine",
    "get_orchestrator",
    "set_orchestrator",
    # scheduler
    "Scheduler",
    "ScheduledTask",
    "TaskPriority",
    "TaskState",
    # workflow
    "WorkflowGraph",
    "WorkflowStep",
    "WorkflowBuilder",
    "StepKind",
    "TOPOLOGY_BUILDERS",
    "build_sequential",
    "build_parallel",
    "build_hierarchical",
    "build_debate",
    "build_reducer",
    "make_agent",
    # planner
    "Planner",
    "PlanningStrategy",
    "HeuristicPlanner",
    "LLMPlanner",
    "Plan",
    "SubTask",
    "Capability",
    "classify",
    "split_goal",
]
