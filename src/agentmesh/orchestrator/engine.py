"""
AgentMesh Orchestrator Engine.

Hosts the concrete workflow execution engine. ``WorkflowOrchestrator`` implements
the five supported topologies (sequential, parallel, DAG, router, swarm) on top of
the message bus. ``OrchestratorEngine`` layers scheduling, concurrency limits,
event emission, metrics and execution history on top of it.

The public name ``WorkflowOrchestrator`` is re-exported from
``agentmesh.orchestrator`` so existing imports keep working.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Dict, List, Optional, Set

import structlog

from agentmesh.core.config import get_config
from agentmesh.core.events import EventNames, EventSeverity, get_event_bus
from agentmesh.core.exceptions import WorkflowError
from agentmesh.core.metrics import get_metrics_collector
from agentmesh.core.models import (
    AgentConfig,
    AgentMessage,
    MessageType,
    SessionInfo,
    WorkflowDefinition,
    WorkflowExecution,
    WorkflowStatus,
    WorkflowTopology,
)
from agentmesh.message_bus import MessageBus, get_message_bus
from agentmesh.orchestrator.scheduler import Scheduler, TaskPriority

logger = structlog.get_logger("agentmesh.orchestrator.engine")


class WorkflowOrchestrator:
    """
    Orchestrates multi-agent workflows across the message bus.

    The orchestrator is responsible for:
    - Parsing workflow definitions
    - Instantiating agent sessions
    - Executing workflow topologies
    - Handling errors, retries, and timeouts
    - Collecting and aggregating results
    """

    def __init__(self, message_bus: Optional[MessageBus] = None):
        self._bus = message_bus or get_message_bus()
        self._active_executions: Dict[str, WorkflowExecution] = {}
        self._config = get_config()
        self._agent_registry: Dict[str, AgentConfig] = {}
        logger.info("orchestrator_initialized")

    def register_agent(self, config: AgentConfig) -> None:
        """Register an agent configuration for workflow use."""
        self._agent_registry[config.agent_id] = config
        logger.info("agent_registered", agent_id=config.agent_id, role=config.role.value)

    def unregister_agent(self, agent_id: str) -> None:
        """Remove an agent from the registry."""
        self._agent_registry.pop(agent_id, None)

    async def execute(self, workflow: WorkflowDefinition) -> WorkflowExecution:
        """
        Execute a workflow definition.

        Creates a new execution, instantiates agents, runs the topology,
        and returns the final execution state.
        """
        execution = WorkflowExecution(
            workflow_id=workflow.workflow_id,
            status=WorkflowStatus.RUNNING,
            started_at=datetime.utcnow(),
            total_steps=len(workflow.agents),
        )
        self._active_executions[execution.execution_id] = execution
        sessions: Dict[str, SessionInfo] = {}

        logger.info("workflow_started", workflow_id=workflow.workflow_id, execution_id=execution.execution_id)

        try:
            # Register all agents for this workflow
            for agent_config in workflow.agents:
                # The session id doubles as the bus mailbox address so that the
                # orchestrator can address agents by their agent_id.
                session = SessionInfo(
                    session_id=agent_config.agent_id,
                    agent_id=agent_config.agent_id,
                    workflow_execution_id=execution.execution_id,
                )
                await self._bus.register_session(session)
                sessions[agent_config.agent_id] = session
                execution.agent_states[agent_config.agent_id] = session

            # Execute based on topology
            topology_handlers = {
                WorkflowTopology.SEQUENTIAL: self._execute_sequential,
                WorkflowTopology.PARALLEL: self._execute_parallel,
                WorkflowTopology.DAG: self._execute_dag,
                WorkflowTopology.ROUTER: self._execute_router,
                WorkflowTopology.SWARM: self._execute_swarm,
            }

            handler = topology_handlers.get(workflow.topology)
            if handler is None:
                raise WorkflowError(f"Unknown topology: {workflow.topology}", workflow_id=workflow.workflow_id)

            results = await handler(workflow, sessions, execution)

            execution.status = WorkflowStatus.COMPLETED
            execution.results = results
            execution.completed_at = datetime.utcnow()
            logger.info("workflow_completed", execution_id=execution.execution_id)

        except Exception as e:
            execution.status = WorkflowStatus.FAILED
            execution.errors.append(str(e))
            execution.completed_at = datetime.utcnow()
            logger.error("workflow_failed", execution_id=execution.execution_id, error=str(e))

        finally:
            # Cleanup sessions
            for session in list(sessions.values()):
                await self._bus.unregister_session(session.session_id)
            self._active_executions.pop(execution.execution_id, None)

        return execution

    async def _execute_sequential(
        self,
        workflow: WorkflowDefinition,
        sessions: Dict[str, SessionInfo],
        execution: WorkflowExecution,
    ) -> Dict[str, Any]:
        """Execute agents sequentially, passing results from one to the next."""
        results: Dict[str, Any] = {}
        previous_output = None

        for i, agent_config in enumerate(workflow.agents):
            execution.current_step = i + 1
            logger.info("sequential_step", step=i + 1, total=len(workflow.agents), agent=agent_config.name)

            # Send task to agent
            task_msg = AgentMessage(
                message_type=MessageType.TASK,
                sender_id="orchestrator",
                receiver_id=agent_config.agent_id,
                content={"task": workflow.description, "previous_output": previous_output, "step": i + 1},
            )
            await self._bus.send(task_msg)

            # Wait for result
            response = await self._bus.receive(
                agent_config.agent_id, timeout=self._config.orchestrator.workflow_timeout
            )
            if response:
                results[agent_config.agent_id] = response.content
                previous_output = response.content
            else:
                raise WorkflowError(f"Agent {agent_config.name} did not respond", workflow_id=workflow.workflow_id)

        return results

    async def _execute_parallel(
        self,
        workflow: WorkflowDefinition,
        sessions: Dict[str, SessionInfo],
        execution: WorkflowExecution,
    ) -> Dict[str, Any]:
        """Execute all agents in parallel."""
        tasks = []
        for agent_config in workflow.agents:
            task_msg = AgentMessage(
                message_type=MessageType.TASK,
                sender_id="orchestrator",
                receiver_id=agent_config.agent_id,
                content={"task": workflow.description, "agent_role": agent_config.role.value},
            )
            tasks.append(self._bus.send(task_msg))

        await asyncio.gather(*tasks, return_exceptions=True)

        # Collect results
        results: Dict[str, Any] = {}
        collect_tasks = []
        for agent_config in workflow.agents:
            collect_tasks.append(self._bus.receive(agent_config.agent_id, timeout=60.0))

        responses = await asyncio.gather(*collect_tasks, return_exceptions=True)
        for agent_config, response in zip(workflow.agents, responses):
            if isinstance(response, AgentMessage):
                results[agent_config.agent_id] = response.content
            else:
                results[agent_config.agent_id] = {"error": str(response)}

        return results

    async def _execute_dag(
        self,
        workflow: WorkflowDefinition,
        sessions: Dict[str, SessionInfo],
        execution: WorkflowExecution,
    ) -> Dict[str, Any]:
        """
        Execute agents as a Directed Acyclic Graph.
        Respects edge dependencies defined in workflow.edges.
        """
        # Build dependency graph
        dependencies: Dict[str, Set[str]] = {}
        dependents: Dict[str, Set[str]] = {}
        for agent in workflow.agents:
            dependencies[agent.agent_id] = set()
            dependents[agent.agent_id] = set()

        for edge in workflow.edges:
            from_id = edge["from"]
            to_id = edge["to"]
            dependencies[to_id].add(from_id)
            dependents[from_id].add(to_id)

        results: Dict[str, Any] = {}
        completed: Set[str] = set()
        in_progress: Dict[str, asyncio.Task] = {}

        async def run_agent(agent_config: AgentConfig) -> None:
            task_msg = AgentMessage(
                message_type=MessageType.TASK,
                sender_id="orchestrator",
                receiver_id=agent_config.agent_id,
                content={"task": workflow.description, "agent_role": agent_config.role.value},
            )
            await self._bus.send(task_msg)
            response = await self._bus.receive(
                agent_config.agent_id, timeout=self._config.orchestrator.workflow_timeout
            )
            if response:
                results[agent_config.agent_id] = response.content
            completed.add(agent_config.agent_id)

        # Execute in topological order
        while len(completed) < len(workflow.agents):
            for agent in workflow.agents:
                aid = agent.agent_id
                if aid in completed or aid in in_progress:
                    continue
                if dependencies[aid].issubset(completed):
                    in_progress[aid] = asyncio.create_task(run_agent(agent))

            if not in_progress and len(completed) < len(workflow.agents):
                raise WorkflowError("DAG deadlock detected", workflow_id=workflow.workflow_id)

            # Wait for at least one agent to complete
            if in_progress:
                done, _ = await asyncio.wait(in_progress.values(), return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    if task.exception():
                        raise WorkflowError(f"DAG agent failed: {task.exception()}", workflow_id=workflow.workflow_id)
                for aid in [k for k, t in in_progress.items() if t in done]:
                    in_progress.pop(aid, None)
                execution.current_step = len(completed)

        return results

    async def _execute_router(
        self,
        workflow: WorkflowDefinition,
        sessions: Dict[str, SessionInfo],
        execution: WorkflowExecution,
    ) -> Dict[str, Any]:
        """
        Router topology: orchestrator agent analyzes the task and routes
        to the most appropriate specialized worker agent.
        """
        if not workflow.agents:
            raise WorkflowError("Router topology requires at least one agent", workflow_id=workflow.workflow_id)

        orchestrator = workflow.agents[0]  # First agent is the router
        workers = workflow.agents[1:]  # Rest are specialized workers

        # Send task to router
        task_msg = AgentMessage(
            message_type=MessageType.TASK,
            sender_id="orchestrator",
            receiver_id=orchestrator.agent_id,
            content={
                "task": workflow.description,
                "available_workers": [w.name for w in workers],
                "instruction": "Analyze the task and route to the most appropriate worker.",
            },
        )
        await self._bus.send(task_msg)
        route_response = await self._bus.receive(orchestrator.agent_id, timeout=60.0)

        if not route_response:
            raise WorkflowError("Router did not respond", workflow_id=workflow.workflow_id)

        if not workers:
            return {"router": route_response.content, "worker": {"error": "No worker agents configured"}}

        # Route to selected worker
        selected_worker_name = route_response.content.get("route_to", workers[0].name)
        selected_worker = next((w for w in workers if w.name == selected_worker_name), workers[0])

        worker_msg = AgentMessage(
            message_type=MessageType.TASK,
            sender_id="orchestrator",
            receiver_id=selected_worker.agent_id,
            content={"task": workflow.description, "routing_reason": route_response.content.get("reason", "")},
        )
        await self._bus.send(worker_msg)
        worker_response = await self._bus.receive(selected_worker.agent_id, timeout=300.0)

        return {
            "router": route_response.content,
            "worker": worker_response.content if worker_response else {"error": "No response"},
        }

    async def _execute_swarm(
        self,
        workflow: WorkflowDefinition,
        sessions: Dict[str, SessionInfo],
        execution: WorkflowExecution,
    ) -> Dict[str, Any]:
        """
        Swarm topology: decentralized agents coordinate via the message bus.
        Each agent can discover peers and hand off subtasks autonomously.
        """
        results: Dict[str, Any] = {}
        swarm_finished = asyncio.Event()

        async def swarm_agent(agent_config: AgentConfig) -> None:
            session = sessions[agent_config.agent_id]
            await self._bus.list_agents(session.session_id)

            # Announce presence
            announce = AgentMessage(
                message_type=MessageType.NOTIFICATION,
                sender_id=agent_config.agent_id,
                content={
                    "event": "joined_swarm",
                    "agent_name": agent_config.name,
                    "capabilities": agent_config.role.value,
                },
            )
            await self._bus.send(announce)

            # Listen for tasks
            task_count = 0
            max_tasks = 3  # Each agent handles up to 3 tasks
            while task_count < max_tasks:
                msg = await self._bus.receive(agent_config.agent_id, timeout=30.0)
                if msg is None:
                    break
                if msg.message_type in (MessageType.TASK, MessageType.HANDOFF):
                    results[agent_config.agent_id] = {"handled": task_count + 1, "last_task": msg.content}
                    task_count += 1

            swarm_finished.set()

        # Launch all swarm agents
        agent_tasks = [asyncio.create_task(swarm_agent(agent)) for agent in workflow.agents]

        # Wait for all to finish (with overall timeout)
        try:
            await asyncio.wait_for(
                asyncio.gather(*agent_tasks, return_exceptions=True),
                timeout=self._config.orchestrator.workflow_timeout,
            )
        except asyncio.TimeoutError:
            logger.warning("swarm_timeout", execution_id=execution.execution_id)
            for task in agent_tasks:
                task.cancel()

        return results

    def get_execution(self, execution_id: str) -> Optional[WorkflowExecution]:
        """Get the status of a workflow execution."""
        return self._active_executions.get(execution_id)

    def list_executions(self) -> List[WorkflowExecution]:
        """List all active workflow executions."""
        return list(self._active_executions.values())

    def cancel_execution(self, execution_id: str) -> bool:
        """Cancel a running workflow execution."""
        execution = self._active_executions.get(execution_id)
        if execution and execution.status == WorkflowStatus.RUNNING:
            execution.status = WorkflowStatus.CANCELLED
            execution.completed_at = datetime.utcnow()
            return True
        return False

    @property
    def registered_agents(self) -> List[AgentConfig]:
        """All agent configurations currently registered with the orchestrator."""
        return list(self._agent_registry.values())

    def get_agent(self, agent_id: str) -> Optional[AgentConfig]:
        """Look up a registered agent configuration."""
        return self._agent_registry.get(agent_id)

    @property
    def message_bus(self) -> MessageBus:
        """The message bus this orchestrator publishes through."""
        return self._bus


class OrchestratorEngine(WorkflowOrchestrator):
    """
    Production execution engine built on top of :class:`WorkflowOrchestrator`.

    Adds:
    - A bounded :class:`~agentmesh.orchestrator.scheduler.Scheduler` so that many
      workflows can be submitted without exhausting the event loop.
    - Fire-and-forget submission (``submit``) plus awaited execution (``run``).
    - Cancellation that also cancels the in-flight asyncio task.
    - Execution history retained after completion (``history`` / ``get_execution``).
    - Event bus notifications and Prometheus counters/histograms.
    """

    def __init__(
        self,
        message_bus: Optional[MessageBus] = None,
        scheduler: Optional[Scheduler] = None,
        max_concurrent_workflows: Optional[int] = None,
        history_size: int = 500,
    ):
        super().__init__(message_bus=message_bus)
        limit = max_concurrent_workflows or max(1, min(self._config.orchestrator.max_agents_per_workflow, 16))
        self._scheduler = scheduler or Scheduler(max_concurrency=limit, name="orchestrator")
        self._owns_scheduler = scheduler is None
        self._history: Dict[str, WorkflowExecution] = {}
        self._history_order: List[str] = []
        self._history_size = max(1, history_size)
        self._running_tasks: Dict[str, asyncio.Task] = {}
        self._events = get_event_bus()
        self._metrics = get_metrics_collector()
        self._started = False

    # ------------------------------------------------------------------ #
    # lifecycle
    # ------------------------------------------------------------------ #

    async def start(self) -> None:
        """Start the underlying scheduler."""
        if self._started:
            return
        if self._owns_scheduler:
            await self._scheduler.start()
        self._started = True
        logger.info("orchestrator_engine_started", concurrency=self._scheduler.max_concurrency)

    async def stop(self, drain: bool = True, timeout: float = 30.0) -> None:
        """Stop the engine, optionally draining queued workflows."""
        if not self._started:
            return
        for execution_id in list(self._running_tasks):
            if not drain:
                self.cancel_execution(execution_id)
        if self._owns_scheduler:
            await self._scheduler.stop(drain=drain, timeout=timeout)
        self._started = False
        logger.info("orchestrator_engine_stopped")

    async def __aenter__(self) -> "OrchestratorEngine":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.stop(drain=exc_type is None)

    # ------------------------------------------------------------------ #
    # execution
    # ------------------------------------------------------------------ #

    async def execute(self, workflow: WorkflowDefinition) -> WorkflowExecution:
        """Run a workflow inline (bypassing the scheduler queue) with telemetry."""
        topology = workflow.topology.value
        started = asyncio.get_running_loop().time()
        self._metrics.inc(
            "agentmesh_workflow_executions_total", labels={"topology": topology, "status": "started"}
        )
        await self._events.emit(
            EventNames.WORKFLOW_STARTED,
            {"workflow_id": workflow.workflow_id, "topology": topology, "name": workflow.name},
            source="orchestrator",
        )

        try:
            execution = await super().execute(workflow)
        finally:
            self._metrics.set_gauge("agentmesh_workflows_active", len(self._active_executions))

        duration = asyncio.get_running_loop().time() - started
        self._metrics.observe("agentmesh_workflow_duration_seconds", duration, labels={"topology": topology})
        self._metrics.inc(
            "agentmesh_workflow_executions_total",
            labels={"topology": topology, "status": execution.status.value},
        )
        self._remember(execution)

        if execution.status == WorkflowStatus.COMPLETED:
            await self._events.emit(
                EventNames.WORKFLOW_COMPLETED,
                {"execution_id": execution.execution_id, "duration": duration, "steps": execution.total_steps},
                source="orchestrator",
            )
        else:
            await self._events.emit(
                EventNames.WORKFLOW_FAILED,
                {"execution_id": execution.execution_id, "errors": execution.errors},
                source="orchestrator",
                severity=EventSeverity.ERROR,
            )
        return execution

    async def run(
        self,
        workflow: WorkflowDefinition,
        priority: TaskPriority = TaskPriority.NORMAL,
        timeout: Optional[float] = None,
    ) -> WorkflowExecution:
        """Queue a workflow on the scheduler and await its completion."""
        await self.start()
        return await self._scheduler.run(
            lambda: self.execute(workflow),
            name=f"workflow:{workflow.name}",
            priority=priority,
            timeout=timeout or float(self._config.orchestrator.workflow_timeout),
        )

    async def submit(
        self,
        workflow: WorkflowDefinition,
        priority: TaskPriority = TaskPriority.NORMAL,
        timeout: Optional[float] = None,
    ) -> str:
        """
        Queue a workflow without waiting for it.

        Returns the scheduler task id; use :meth:`result_of` to await it later.
        """
        await self.start()
        future = await self._scheduler.submit(
            lambda: self.execute(workflow),
            name=f"workflow:{workflow.name}",
            priority=priority,
            timeout=timeout or float(self._config.orchestrator.workflow_timeout),
        )
        return str(getattr(future, "task_id", ""))

    async def result_of(self, task_id: str, timeout: Optional[float] = None) -> WorkflowExecution:
        """Await the result of a workflow previously handed to :meth:`submit`."""
        task = self._scheduler.get_task(task_id)
        if task is None:
            raise WorkflowError(f"Unknown scheduler task: {task_id}")
        if timeout is None:
            return await task.future
        return await asyncio.wait_for(asyncio.shield(task.future), timeout=timeout)

    async def execute_many(
        self,
        workflows: List[WorkflowDefinition],
        priority: TaskPriority = TaskPriority.NORMAL,
    ) -> List[WorkflowExecution]:
        """Run several workflows concurrently, bounded by the scheduler."""
        await self.start()
        return await asyncio.gather(*(self.run(wf, priority=priority) for wf in workflows))

    # ------------------------------------------------------------------ #
    # agent-level helpers
    # ------------------------------------------------------------------ #

    async def dispatch(
        self,
        agent_id: str,
        content: Any,
        message_type: MessageType = MessageType.TASK,
        wait: bool = True,
        timeout: float = 60.0,
    ) -> Optional[AgentMessage]:
        """
        Send a single task to one registered agent and optionally await a reply.

        Useful for ad-hoc invocations that do not warrant a full workflow.
        """
        message = AgentMessage(
            message_type=message_type,
            sender_id="orchestrator",
            receiver_id=agent_id,
            content=content,
        )
        await self._bus.send(message)
        self._metrics.inc("agentmesh_agent_dispatch_total", labels={"agent_id": agent_id})
        if not wait:
            return None
        return await self._bus.receive(agent_id, timeout=timeout)

    async def broadcast(self, content: Any, message_type: MessageType = MessageType.NOTIFICATION) -> int:
        """Send a message to every registered agent. Returns the number of sends."""
        sent = 0
        for agent_id in list(self._agent_registry):
            await self._bus.send(
                AgentMessage(
                    message_type=message_type,
                    sender_id="orchestrator",
                    receiver_id=agent_id,
                    content=content,
                )
            )
            sent += 1
        return sent

    # ------------------------------------------------------------------ #
    # cancellation & history
    # ------------------------------------------------------------------ #

    def cancel_execution(self, execution_id: str) -> bool:
        """Cancel a running workflow and its underlying asyncio task."""
        cancelled = super().cancel_execution(execution_id)
        task = self._running_tasks.pop(execution_id, None)
        if task is not None and not task.done():
            task.cancel()
            cancelled = True
        if cancelled:
            self._metrics.inc("agentmesh_workflows_cancelled_total")
            self._events.emit_nowait(
                EventNames.WORKFLOW_CANCELLED,
                {"execution_id": execution_id},
                source="orchestrator",
                severity=EventSeverity.WARNING,
            )
        return cancelled

    def get_execution(self, execution_id: str) -> Optional[WorkflowExecution]:
        """Look up an execution, falling back to completed history."""
        return super().get_execution(execution_id) or self._history.get(execution_id)

    def list_executions(self, include_history: bool = False) -> List[WorkflowExecution]:
        """List active executions, optionally including completed ones."""
        active = super().list_executions()
        if not include_history:
            return active
        seen = {e.execution_id for e in active}
        return active + [e for e in self.history if e.execution_id not in seen]

    @property
    def history(self) -> List[WorkflowExecution]:
        """Completed executions, oldest first."""
        return [self._history[eid] for eid in self._history_order if eid in self._history]

    def clear_history(self) -> int:
        """Drop retained execution history. Returns the number of entries removed."""
        count = len(self._history)
        self._history.clear()
        self._history_order.clear()
        return count

    def _remember(self, execution: WorkflowExecution) -> None:
        self._history[execution.execution_id] = execution
        self._history_order.append(execution.execution_id)
        while len(self._history_order) > self._history_size:
            evicted = self._history_order.pop(0)
            self._history.pop(evicted, None)

    # ------------------------------------------------------------------ #
    # introspection
    # ------------------------------------------------------------------ #

    @property
    def scheduler(self) -> Scheduler:
        """The scheduler used to bound workflow concurrency."""
        return self._scheduler

    def stats(self) -> Dict[str, Any]:
        """Aggregate engine statistics for the ``/metrics`` and admin endpoints."""
        completed = sum(1 for e in self.history if e.status == WorkflowStatus.COMPLETED)
        failed = sum(1 for e in self.history if e.status == WorkflowStatus.FAILED)
        return {
            "running": self._started,
            "registered_agents": len(self._agent_registry),
            "active_executions": len(self._active_executions),
            "history_size": len(self._history),
            "completed": completed,
            "failed": failed,
            "scheduler": self._scheduler.stats(),
        }


_engine: Optional[OrchestratorEngine] = None


def get_orchestrator() -> OrchestratorEngine:
    """Return the process-wide orchestrator engine, creating it on first use."""
    global _engine
    if _engine is None:
        _engine = OrchestratorEngine()
    return _engine


def set_orchestrator(engine: Optional[OrchestratorEngine]) -> None:
    """Override (or reset with ``None``) the process-wide orchestrator engine."""
    global _engine
    _engine = engine


__all__ = [
    "WorkflowOrchestrator",
    "OrchestratorEngine",
    "get_orchestrator",
    "set_orchestrator",
]
