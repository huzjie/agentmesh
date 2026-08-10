"""
AgentMesh Core Events — In-process event bus.

Provides a lightweight, asyncio-native publish/subscribe bus used by the
orchestrator, message bus, sandbox and API layers to emit lifecycle events
without creating hard dependencies between subsystems.

Features:
- Typed ``Event`` records with correlation and source metadata
- Exact-name and glob-pattern subscriptions
- Sync and async handlers (sync handlers run in the default executor)
- Bounded, replayable event history
- ``wait_for`` primitive for coordinating on a future event
"""

from __future__ import annotations

import asyncio
import fnmatch
import inspect
import uuid
from collections import deque
from datetime import datetime
from enum import Enum
from typing import Any, Awaitable, Callable, Deque, Dict, List, Optional, Union

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger("agentmesh.core.events")

EventHandler = Callable[["Event"], Union[None, Awaitable[None]]]


class EventSeverity(str, Enum):
    """Severity of an emitted event."""

    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class EventNames:
    """Canonical event names emitted by the platform."""

    AGENT_REGISTERED = "agent.registered"
    AGENT_UNREGISTERED = "agent.unregistered"
    AGENT_STARTED = "agent.started"
    AGENT_COMPLETED = "agent.completed"
    AGENT_FAILED = "agent.failed"

    WORKFLOW_STARTED = "workflow.started"
    WORKFLOW_STEP_COMPLETED = "workflow.step.completed"
    WORKFLOW_COMPLETED = "workflow.completed"
    WORKFLOW_FAILED = "workflow.failed"
    WORKFLOW_CANCELLED = "workflow.cancelled"

    MESSAGE_SENT = "message.sent"
    MESSAGE_DELIVERED = "message.delivered"
    MESSAGE_DROPPED = "message.dropped"

    SANDBOX_STARTED = "sandbox.started"
    SANDBOX_STOPPED = "sandbox.stopped"

    TOOL_INVOKED = "tool.invoked"
    TOOL_SUCCEEDED = "tool.succeeded"
    TOOL_FAILED = "tool.failed"

    SECURITY_DENIED = "security.denied"
    SECURITY_RATE_LIMITED = "security.rate_limited"


class Event(BaseModel):
    """A single event published on the :class:`EventBus`."""

    event_id: str = Field(default_factory=lambda: f"evt-{uuid.uuid4().hex[:16]}")
    name: str
    source: str = "agentmesh"
    severity: EventSeverity = EventSeverity.INFO
    payload: Dict[str, Any] = Field(default_factory=dict)
    correlation_id: Optional[str] = None
    session_id: Optional[str] = None
    workflow_id: Optional[str] = None
    agent_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

    def matches(self, pattern: str) -> bool:
        """Return True when the event name matches a glob pattern."""
        return fnmatch.fnmatchcase(self.name, pattern)

    def to_dict(self) -> Dict[str, Any]:
        data = self.model_dump()
        data["created_at"] = self.created_at.isoformat()
        data["severity"] = self.severity.value
        return data


class Subscription:
    """Handle returned by :meth:`EventBus.subscribe`."""

    __slots__ = ("subscription_id", "pattern", "handler", "once", "_bus")

    def __init__(self, bus: "EventBus", pattern: str, handler: EventHandler, once: bool = False):
        self.subscription_id = f"sub-{uuid.uuid4().hex[:12]}"
        self.pattern = pattern
        self.handler = handler
        self.once = once
        self._bus = bus

    def unsubscribe(self) -> None:
        """Detach this subscription from its bus."""
        self._bus.unsubscribe(self)

    def __repr__(self) -> str:
        return f"Subscription(id={self.subscription_id}, pattern={self.pattern!r})"


class EventBus:
    """
    Asyncio in-process event bus.

    Handlers may be coroutine functions or plain callables. Exceptions raised
    by handlers are logged and never propagate to the publisher, so a broken
    subscriber cannot take down a workflow.
    """

    def __init__(self, history_size: int = 1000):
        self._subscriptions: List[Subscription] = []
        self._history: Deque[Event] = deque(maxlen=history_size)
        self._waiters: List[tuple[str, asyncio.Future]] = []
        self._lock = asyncio.Lock()
        self._published = 0
        self._failed_handlers = 0

    # --- subscription management ---

    def subscribe(self, pattern: str, handler: EventHandler, once: bool = False) -> Subscription:
        """Subscribe to events whose name matches ``pattern`` (glob syntax)."""
        subscription = Subscription(self, pattern, handler, once=once)
        self._subscriptions.append(subscription)
        logger.debug("event_subscribed", pattern=pattern, subscription_id=subscription.subscription_id)
        return subscription

    def subscribe_once(self, pattern: str, handler: EventHandler) -> Subscription:
        """Subscribe to the next matching event only."""
        return self.subscribe(pattern, handler, once=True)

    def unsubscribe(self, subscription: Subscription) -> bool:
        """Remove a subscription. Returns True when it was present."""
        try:
            self._subscriptions.remove(subscription)
        except ValueError:
            return False
        logger.debug("event_unsubscribed", subscription_id=subscription.subscription_id)
        return True

    def clear_subscriptions(self) -> None:
        """Remove every subscription (used by tests and shutdown paths)."""
        self._subscriptions.clear()

    # --- publishing ---

    async def publish(self, event: Event) -> int:
        """
        Publish an event and dispatch it to all matching handlers.

        Returns the number of handlers that were invoked.
        """
        self._history.append(event)
        self._published += 1

        matched = [s for s in self._subscriptions if event.matches(s.pattern)]
        for subscription in matched:
            await self._invoke(subscription, event)
            if subscription.once:
                self.unsubscribe(subscription)

        self._resolve_waiters(event)
        return len(matched)

    async def emit(
        self,
        name: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        source: str = "agentmesh",
        severity: EventSeverity = EventSeverity.INFO,
        **fields: Any,
    ) -> Event:
        """Build and publish an event in one call."""
        event = Event(
            name=name,
            source=source,
            severity=severity,
            payload=payload or {},
            **fields,
        )
        await self.publish(event)
        return event

    def emit_nowait(
        self,
        name: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        source: str = "agentmesh",
        severity: EventSeverity = EventSeverity.INFO,
        **fields: Any,
    ) -> Event:
        """
        Emit an event from synchronous code.

        When a running loop is available the dispatch is scheduled on it;
        otherwise the event is only recorded in history.
        """
        event = Event(name=name, source=source, severity=severity, payload=payload or {}, **fields)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self._history.append(event)
            self._published += 1
            return event
        loop.create_task(self.publish(event))
        return event

    async def _invoke(self, subscription: Subscription, event: Event) -> None:
        try:
            result = subscription.handler(event)
            if inspect.isawaitable(result):
                await result
        except Exception as exc:  # noqa: BLE001 - subscriber isolation is intentional
            self._failed_handlers += 1
            logger.warning(
                "event_handler_failed",
                event=event.name,
                subscription_id=subscription.subscription_id,
                error=str(exc),
            )

    # --- coordination ---

    def _resolve_waiters(self, event: Event) -> None:
        if not self._waiters:
            return
        still_waiting: List[tuple[str, asyncio.Future]] = []
        for pattern, future in self._waiters:
            if not future.done() and event.matches(pattern):
                future.set_result(event)
            elif not future.done():
                still_waiting.append((pattern, future))
        self._waiters = still_waiting

    async def wait_for(self, pattern: str, timeout: float = 30.0) -> Optional[Event]:
        """Wait until an event matching ``pattern`` is published."""
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        self._waiters.append((pattern, future))
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except asyncio.TimeoutError:
            self._waiters = [(p, f) for p, f in self._waiters if f is not future]
            return None

    # --- introspection ---

    def history(self, pattern: str = "*", limit: int = 100) -> List[Event]:
        """Return recent events matching a pattern, newest last."""
        events = [e for e in self._history if e.matches(pattern)]
        return events[-limit:]

    def replay(self, handler: EventHandler, pattern: str = "*") -> int:
        """Feed historical events to a handler. Returns the number replayed."""
        count = 0
        for event in self.history(pattern, limit=len(self._history)):
            try:
                result = handler(event)
                if inspect.isawaitable(result):
                    asyncio.get_event_loop().run_until_complete(result)
            except Exception as exc:  # noqa: BLE001
                logger.warning("event_replay_failed", event=event.name, error=str(exc))
                continue
            count += 1
        return count

    def stats(self) -> Dict[str, int]:
        """Bus counters, useful for the /metrics endpoint."""
        return {
            "subscriptions": len(self._subscriptions),
            "published": self._published,
            "history_size": len(self._history),
            "failed_handlers": self._failed_handlers,
            "waiters": len(self._waiters),
        }

    @property
    def subscription_count(self) -> int:
        return len(self._subscriptions)


_event_bus: Optional[EventBus] = None


def get_event_bus() -> EventBus:
    """Get the global event bus singleton."""
    global _event_bus
    if _event_bus is None:
        _event_bus = EventBus()
    return _event_bus


def set_event_bus(bus: EventBus) -> None:
    """Replace the global event bus (used in tests)."""
    global _event_bus
    _event_bus = bus


__all__ = [
    "Event",
    "EventBus",
    "EventHandler",
    "EventNames",
    "EventSeverity",
    "Subscription",
    "get_event_bus",
    "set_event_bus",
]
