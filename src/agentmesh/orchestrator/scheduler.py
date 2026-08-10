"""
AgentMesh Scheduler — Priority queue with concurrency control.

The scheduler decouples *what* should run from *when* it runs. Work items are
submitted as zero-argument coroutine factories, ordered by priority and FIFO
sequence, and executed by a fixed pool of worker tasks bounded by
``max_concurrency``.

Every submission returns an :class:`asyncio.Future` so callers can await the
result, and a task id so they can cancel it while it is still queued.
"""

from __future__ import annotations

import asyncio
import heapq
import time
import uuid
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Awaitable, Callable, Dict, List, Optional

import structlog

from agentmesh.core.config import get_config
from agentmesh.core.models import MessagePriority

logger = structlog.get_logger("agentmesh.orchestrator.scheduler")

CoroFactory = Callable[[], Awaitable[Any]]


class TaskPriority(IntEnum):
    """Lower numeric value == earlier execution."""

    CRITICAL = 0
    HIGH = 10
    NORMAL = 50
    LOW = 100

    @classmethod
    def from_message_priority(cls, priority: MessagePriority) -> "TaskPriority":
        mapping = {
            MessagePriority.CRITICAL: cls.CRITICAL,
            MessagePriority.HIGH: cls.HIGH,
            MessagePriority.NORMAL: cls.NORMAL,
            MessagePriority.LOW: cls.LOW,
        }
        return mapping.get(priority, cls.NORMAL)


class TaskState(str):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(order=True)
class ScheduledTask:
    """A queued unit of work."""

    priority: int
    sequence: int
    task_id: str = field(compare=False)
    factory: CoroFactory = field(compare=False, repr=False)
    future: asyncio.Future = field(compare=False, repr=False)
    name: str = field(compare=False, default="")
    timeout: Optional[float] = field(compare=False, default=None)
    submitted_at: float = field(compare=False, default_factory=time.time)
    started_at: Optional[float] = field(compare=False, default=None)
    finished_at: Optional[float] = field(compare=False, default=None)
    state: str = field(compare=False, default=TaskState.QUEUED)

    @property
    def wait_time(self) -> float:
        start = self.started_at or time.time()
        return start - self.submitted_at

    @property
    def run_time(self) -> float:
        if self.started_at is None:
            return 0.0
        return (self.finished_at or time.time()) - self.started_at

    def describe(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "name": self.name,
            "priority": self.priority,
            "state": self.state,
            "wait_time": round(self.wait_time, 4),
            "run_time": round(self.run_time, 4),
        }


class Scheduler:
    """
    Priority scheduler with a bounded worker pool.

    Usage::

        scheduler = Scheduler(max_concurrency=8)
        await scheduler.start()
        future = await scheduler.submit(lambda: run_agent(cfg), priority=TaskPriority.HIGH)
        result = await future
        await scheduler.stop()
    """

    def __init__(self, max_concurrency: Optional[int] = None, name: str = "scheduler"):
        config = get_config()
        self.name = name
        self.max_concurrency = max_concurrency or max(1, min(config.orchestrator.max_agents_per_workflow, 16))
        self._heap: List[ScheduledTask] = []
        self._tasks: Dict[str, ScheduledTask] = {}
        self._workers: List[asyncio.Task] = []
        self._wakeup = asyncio.Event()
        self._running = False
        self._sequence = 0
        self._lock = asyncio.Lock()
        self._completed = 0
        self._failed = 0
        self._cancelled = 0
        self._active = 0

    # --- lifecycle ---

    async def start(self) -> None:
        """Spawn the worker pool."""
        if self._running:
            return
        self._running = True
        self._workers = [
            asyncio.create_task(self._worker(i), name=f"{self.name}-worker-{i}")
            for i in range(self.max_concurrency)
        ]
        logger.info("scheduler_started", name=self.name, workers=self.max_concurrency)

    async def stop(self, drain: bool = True, timeout: float = 30.0) -> None:
        """
        Stop the scheduler.

        With ``drain`` the scheduler first waits for the queue to empty
        (bounded by ``timeout``), then cancels the workers.
        """
        if not self._running:
            return
        if drain:
            try:
                await asyncio.wait_for(self.join(), timeout=timeout)
            except asyncio.TimeoutError:
                logger.warning("scheduler_drain_timeout", name=self.name, pending=len(self._heap))

        self._running = False
        self._wakeup.set()
        for worker in self._workers:
            worker.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        logger.info("scheduler_stopped", name=self.name, completed=self._completed, failed=self._failed)

    async def join(self) -> None:
        """Wait until every queued and running task has finished."""
        while self._heap or self._active:
            await asyncio.sleep(0.02)

    # --- submission ---

    async def submit(
        self,
        factory: CoroFactory,
        priority: int = TaskPriority.NORMAL,
        name: str = "",
        timeout: Optional[float] = None,
        task_id: Optional[str] = None,
    ) -> asyncio.Future:
        """
        Queue a coroutine factory and return a future for its result.

        ``factory`` must be callable with no arguments and return an awaitable;
        it is only invoked once a worker slot is free.
        """
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()

        async with self._lock:
            self._sequence += 1
            task = ScheduledTask(
                priority=int(priority),
                sequence=self._sequence,
                task_id=task_id or f"task-{uuid.uuid4().hex[:12]}",
                factory=factory,
                future=future,
                name=name,
                timeout=timeout,
            )
            heapq.heappush(self._heap, task)
            self._tasks[task.task_id] = task

        self._wakeup.set()
        logger.debug("task_submitted", task_id=task.task_id, name=name, priority=int(priority))
        future.task_id = task.task_id  # type: ignore[attr-defined]
        return future

    async def run(
        self,
        factory: CoroFactory,
        priority: int = TaskPriority.NORMAL,
        name: str = "",
        timeout: Optional[float] = None,
    ) -> Any:
        """Submit and await in one call."""
        future = await self.submit(factory, priority=priority, name=name, timeout=timeout)
        return await future

    async def map(
        self,
        factories: List[CoroFactory],
        priority: int = TaskPriority.NORMAL,
        name: str = "batch",
    ) -> List[Any]:
        """Submit a batch and gather the results in submission order."""
        futures = [
            await self.submit(factory, priority=priority, name=f"{name}[{i}]")
            for i, factory in enumerate(factories)
        ]
        return await asyncio.gather(*futures, return_exceptions=True)

    def cancel(self, task_id: str) -> bool:
        """
        Cancel a task.

        Queued tasks are removed from the heap; running tasks have their future
        cancelled, which propagates to the awaiting caller.
        """
        task = self._tasks.get(task_id)
        if task is None or task.state in (TaskState.DONE, TaskState.FAILED, TaskState.CANCELLED):
            return False

        task.state = TaskState.CANCELLED
        task.finished_at = time.time()
        if not task.future.done():
            task.future.cancel()
        self._heap = [t for t in self._heap if t.task_id != task_id]
        heapq.heapify(self._heap)
        self._cancelled += 1
        logger.info("task_cancelled", task_id=task_id)
        return True

    def cancel_all(self) -> int:
        """Cancel every queued task. Returns how many were removed."""
        queued = [t.task_id for t in self._heap]
        for task_id in queued:
            self.cancel(task_id)
        return len(queued)

    # --- workers ---

    async def _worker(self, index: int) -> None:
        while self._running:
            task = await self._next_task()
            if task is None:
                continue
            await self._execute(task, index)

    async def _next_task(self) -> Optional[ScheduledTask]:
        async with self._lock:
            while self._heap:
                task = heapq.heappop(self._heap)
                if task.state == TaskState.CANCELLED:
                    continue
                return task
            self._wakeup.clear()

        try:
            await asyncio.wait_for(self._wakeup.wait(), timeout=0.5)
        except asyncio.TimeoutError:
            pass
        return None

    async def _execute(self, task: ScheduledTask, worker_index: int) -> None:
        task.state = TaskState.RUNNING
        task.started_at = time.time()
        self._active += 1
        try:
            coro = task.factory()
            if task.timeout:
                result = await asyncio.wait_for(coro, timeout=task.timeout)
            else:
                result = await coro
            task.state = TaskState.DONE
            self._completed += 1
            if not task.future.done():
                task.future.set_result(result)
        except asyncio.CancelledError:
            task.state = TaskState.CANCELLED
            self._cancelled += 1
            if not task.future.done():
                task.future.cancel()
        except Exception as exc:  # noqa: BLE001 - surfaced through the future
            task.state = TaskState.FAILED
            self._failed += 1
            logger.warning("task_failed", task_id=task.task_id, name=task.name, error=str(exc))
            if not task.future.done():
                task.future.set_exception(exc)
        finally:
            task.finished_at = time.time()
            self._active -= 1

    # --- introspection ---

    def get_task(self, task_id: str) -> Optional[ScheduledTask]:
        return self._tasks.get(task_id)

    def pending(self) -> List[Dict[str, Any]]:
        return [t.describe() for t in sorted(self._heap)]

    def stats(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "running": self._running,
            "max_concurrency": self.max_concurrency,
            "queued": len(self._heap),
            "active": self._active,
            "completed": self._completed,
            "failed": self._failed,
            "cancelled": self._cancelled,
        }

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def queue_size(self) -> int:
        return len(self._heap)


__all__ = [
    "CoroFactory",
    "ScheduledTask",
    "Scheduler",
    "TaskPriority",
    "TaskState",
]
