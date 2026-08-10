"""
AgentMesh Message Broker — Session bus and topic-based pub/sub.

This module owns two complementary primitives:

- :class:`MessageBus` — the session-addressed backbone used by the
  orchestrator. Each registered session owns a queue; messages are delivered
  point-to-point or broadcast, with Redis fan-out when available.
- :class:`MessageBroker` — a topic-oriented pub/sub layer built on top of the
  bus for components that think in subjects (``workflow.*``, ``agent.*``)
  rather than session ids.
"""

from __future__ import annotations

import asyncio
import fnmatch
import uuid
from datetime import datetime, timedelta
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List, Optional, Set

import structlog

from agentmesh.core.config import get_config
from agentmesh.core.exceptions import MessageBusError
from agentmesh.core.models import (
    AgentMessage,
    AgentStatus,
    MessagePriority,
    MessageType,
    SessionInfo,
)

logger = structlog.get_logger("agentmesh.message_bus")

TopicHandler = Callable[[str, AgentMessage], Awaitable[None] | None]


class MessageBus:
    """
    Central message bus for agent-to-agent communication.

    Features:
    - Point-to-point and broadcast messaging
    - Message routing with priority queues
    - Session peer discovery (ListAgents pattern)
    - Handoff protocol for task delegation
    - Message persistence and replay
    - Real-time streaming via async generators
    """

    def __init__(self, backend: str = "redis"):
        self._backend = backend
        self._sessions: Dict[str, SessionInfo] = {}
        self._message_queues: Dict[str, asyncio.Queue] = {}
        self._subscribers: Dict[str, Set[Callable]] = {}
        self._message_store: Dict[str, AgentMessage] = {}
        self._lock = asyncio.Lock()
        self._running = False
        self._redis = None
        logger.info("message_bus_initialized", backend=backend)

    async def start(self) -> None:
        """Start the message bus."""
        if self._running:
            return
        self._running = True
        config = get_config()

        if self._backend == "redis":
            try:
                import redis.asyncio as aioredis
                self._redis = aioredis.from_url(config.redis.url)
                await self._redis.ping()
                logger.info("message_bus_redis_connected")
            except ImportError:
                logger.warning("redis_not_available_falling_back_to_in_memory")
                self._backend = "memory"
            except Exception as e:
                logger.warning("redis_connection_failed", error=str(e))
                self._backend = "memory"

        logger.info("message_bus_started", backend=self._backend)

    async def stop(self) -> None:
        """Stop the message bus."""
        self._running = False
        if self._redis:
            await self._redis.close()
        logger.info("message_bus_stopped")

    async def register_session(self, session: SessionInfo) -> None:
        """Register an agent session on the bus."""
        async with self._lock:
            self._sessions[session.session_id] = session
            self._message_queues[session.session_id] = asyncio.Queue(maxsize=1000)
            logger.info("session_registered", session_id=session.session_id, agent_id=session.agent_id)

    async def unregister_session(self, session_id: str) -> None:
        """Remove an agent session from the bus."""
        async with self._lock:
            self._sessions.pop(session_id, None)
            self._message_queues.pop(session_id, None)
            logger.info("session_unregistered", session_id=session_id)

    async def list_agents(self, session_id: str) -> List[SessionInfo]:
        """
        List all reachable peer agents (ListAgents pattern).
        Returns active sessions excluding the requester.
        """
        peers = []
        for sid, sess in self._sessions.items():
            if sid != session_id and sess.status in (AgentStatus.IDLE, AgentStatus.RUNNING, AgentStatus.WAITING):
                peers.append(sess)
        return peers

    async def send(self, message: AgentMessage) -> str:
        """
        Send a message to one or more agents.

        If receiver_id is set, delivers to that specific agent.
        If receiver_id is None, broadcasts to all registered agents.
        """
        if not self._running:
            raise MessageBusError("Message bus is not running")

        message.created_at = datetime.utcnow()
        config = get_config()
        message.ttl = message.ttl or config.message_bus.default_ttl
        message.expires_at = message.created_at + timedelta(seconds=message.ttl)

        # Store message
        self._message_store[message.message_id] = message

        if message.receiver_id:
            # Point-to-point delivery
            await self._deliver_to_session(message.receiver_id, message)
        else:
            # Broadcast
            for sid in self._sessions:
                if sid != message.sender_id:
                    await self._deliver_to_session(sid, message)

        # Also publish to Redis if available
        if self._redis:
            try:
                channel = f"{get_config().redis.channel_prefix}:messages"
                await self._redis.publish(channel, message.model_dump_json())
            except Exception as e:
                logger.warning("redis_publish_failed", error=str(e))

        logger.debug("message_sent", message_id=message.message_id, type=message.message_type.value)
        return message.message_id

    async def _deliver_to_session(self, session_id: str, message: AgentMessage) -> None:
        """Deliver a message to a specific session's queue."""
        queue = self._message_queues.get(session_id)
        if queue is not None:
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                logger.warning("message_queue_full", session_id=session_id)

    async def receive(self, session_id: str, timeout: float = 30.0) -> Optional[AgentMessage]:
        """Receive a message for a session (blocking with timeout)."""
        queue = self._message_queues.get(session_id)
        if queue is None:
            return None

        try:
            return await asyncio.wait_for(queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    async def receive_stream(self, session_id: str) -> AsyncIterator[AgentMessage]:
        """Stream messages for a session as they arrive."""
        queue = self._message_queues.get(session_id)
        if queue is None:
            return

        while self._running:
            try:
                message = await asyncio.wait_for(queue.get(), timeout=1.0)
                yield message
            except asyncio.TimeoutError:
                continue

    async def handoff(
        self,
        from_session_id: str,
        to_session_id: str,
        content: Any,
        context_summary: str = "",
    ) -> AgentMessage:
        """
        Handoff a task from one agent to another.
        This is the core cross-session collaboration primitive.
        """
        message = AgentMessage(
            message_type=MessageType.HANDOFF,
            priority=MessagePriority.HIGH,
            sender_id=from_session_id,
            receiver_id=to_session_id,
            content=content,
            context_summary=context_summary,
            correlation_id=str(uuid.uuid4()),
        )
        await self.send(message)
        logger.info("handoff_sent", from_session=from_session_id, to_session=to_session_id)
        return message

    async def query_agent(
        self,
        from_session_id: str,
        to_session_id: str,
        query: str,
        timeout: float = 60.0,
    ) -> Optional[AgentMessage]:
        """
        Send a query to another agent and wait for a response.
        Implements request-response pattern for cross-session queries.
        """
        correlation_id = str(uuid.uuid4())
        query_msg = AgentMessage(
            message_type=MessageType.QUERY,
            priority=MessagePriority.NORMAL,
            sender_id=from_session_id,
            receiver_id=to_session_id,
            content=query,
            correlation_id=correlation_id,
        )
        await self.send(query_msg)

        # Wait for response
        deadline = datetime.utcnow() + timedelta(seconds=timeout)
        while datetime.utcnow() < deadline:
            response = await self.receive(from_session_id, timeout=1.0)
            if response and response.correlation_id == correlation_id and response.message_type == MessageType.RESPONSE:
                return response

        return None

    def get_message(self, message_id: str) -> Optional[AgentMessage]:
        """Retrieve a stored message by ID."""
        return self._message_store.get(message_id)

    @property
    def active_sessions(self) -> int:
        """Number of active sessions on the bus."""
        return len(self._sessions)

    @property
    def stored_messages(self) -> int:
        """Number of stored messages."""
        return len(self._message_store)

    @property
    def is_running(self) -> bool:
        """Whether :meth:`start` has been called and :meth:`stop` has not."""
        return self._running

    @property
    def backend(self) -> str:
        """Effective backend after start-up negotiation."""
        return self._backend

    def sessions(self) -> List[SessionInfo]:
        """Snapshot of every registered session."""
        return list(self._sessions.values())

    def get_session(self, session_id: str) -> Optional[SessionInfo]:
        """Look up a registered session."""
        return self._sessions.get(session_id)


class TopicSubscription:
    """Handle for a :class:`MessageBroker` subscription."""

    __slots__ = ("subscription_id", "pattern", "handler", "queue", "subscriber_id")

    def __init__(self, pattern: str, subscriber_id: str, handler: Optional[TopicHandler] = None, maxsize: int = 500):
        self.subscription_id = f"tsub-{uuid.uuid4().hex[:12]}"
        self.pattern = pattern
        self.subscriber_id = subscriber_id
        self.handler = handler
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)

    def matches(self, topic: str) -> bool:
        return fnmatch.fnmatchcase(topic, self.pattern)

    def __repr__(self) -> str:
        return f"TopicSubscription(id={self.subscription_id}, pattern={self.pattern!r})"


class MessageBroker:
    """
    Topic-based publish/subscribe facade over :class:`MessageBus`.

    Subscribers register glob patterns (``workflow.*``, ``agent.reviewer.#``)
    and either supply a callback or pull from the subscription queue::

        broker = MessageBroker(bus)
        sub = broker.subscribe("workflow.*", "auditor")
        await broker.publish("workflow.started", message)
        topic, msg = await broker.next(sub)
    """

    def __init__(self, bus: Optional[MessageBus] = None, deliver_to_bus: bool = True):
        self._bus = bus or get_message_bus()
        self._subscriptions: List[TopicSubscription] = []
        self._topics: Set[str] = set()
        self._deliver_to_bus = deliver_to_bus
        self._published = 0
        self._dropped = 0
        self._lock = asyncio.Lock()

    # --- topics ---

    def create_topic(self, topic: str) -> str:
        """Declare a topic ahead of time (useful for discovery endpoints)."""
        self._topics.add(topic)
        return topic

    def list_topics(self) -> List[str]:
        """All known topics, declared or published."""
        return sorted(self._topics)

    # --- subscriptions ---

    def subscribe(
        self,
        pattern: str,
        subscriber_id: str = "",
        handler: Optional[TopicHandler] = None,
        maxsize: int = 500,
    ) -> TopicSubscription:
        """Subscribe to a topic pattern; returns a handle used for pulling."""
        subscription = TopicSubscription(
            pattern=pattern,
            subscriber_id=subscriber_id or f"sub-{uuid.uuid4().hex[:8]}",
            handler=handler,
            maxsize=maxsize,
        )
        self._subscriptions.append(subscription)
        self._topics.add(pattern)
        logger.info("topic_subscribed", pattern=pattern, subscriber=subscription.subscriber_id)
        return subscription

    def unsubscribe(self, subscription: TopicSubscription) -> bool:
        """Cancel a subscription."""
        try:
            self._subscriptions.remove(subscription)
        except ValueError:
            return False
        logger.info("topic_unsubscribed", subscription_id=subscription.subscription_id)
        return True

    def subscribers(self, topic: str) -> List[TopicSubscription]:
        """Subscriptions whose pattern matches a topic."""
        return [s for s in self._subscriptions if s.matches(topic)]

    # --- publishing ---

    async def publish(self, topic: str, message: AgentMessage) -> int:
        """
        Publish a message on a topic.

        Returns the number of subscriptions the message reached. When the
        broker was created with ``deliver_to_bus`` the message is additionally
        routed through the underlying :class:`MessageBus`.
        """
        self._topics.add(topic)
        self._published += 1
        message.metadata.setdefault("topic", topic)

        matched = self.subscribers(topic)
        for subscription in matched:
            if subscription.handler is not None:
                await self._invoke(subscription, topic, message)
            else:
                try:
                    subscription.queue.put_nowait((topic, message))
                except asyncio.QueueFull:
                    self._dropped += 1
                    logger.warning(
                        "topic_queue_full",
                        topic=topic,
                        subscriber=subscription.subscriber_id,
                    )

        if self._deliver_to_bus and self._bus.is_running:
            await self._bus.send(message)

        logger.debug("topic_published", topic=topic, subscribers=len(matched))
        return len(matched)

    async def _invoke(self, subscription: TopicSubscription, topic: str, message: AgentMessage) -> None:
        try:
            result = subscription.handler(topic, message)  # type: ignore[misc]
            if asyncio.iscoroutine(result):
                await result
        except Exception as exc:  # noqa: BLE001 - subscriber isolation
            logger.warning(
                "topic_handler_failed",
                topic=topic,
                subscriber=subscription.subscriber_id,
                error=str(exc),
            )

    async def broadcast(self, topic: str, sender_id: str, content: Any) -> int:
        """Convenience helper that builds a notification message and publishes it."""
        message = AgentMessage(
            message_type=MessageType.NOTIFICATION,
            sender_id=sender_id,
            content=content,
            metadata={"topic": topic},
        )
        return await self.publish(topic, message)

    async def next(
        self,
        subscription: TopicSubscription,
        timeout: float = 30.0,
    ) -> Optional[tuple[str, AgentMessage]]:
        """Pull the next ``(topic, message)`` pair for a queue subscription."""
        try:
            return await asyncio.wait_for(subscription.queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    async def stream(self, subscription: TopicSubscription) -> AsyncIterator[tuple[str, AgentMessage]]:
        """Async iterator over a subscription's queue."""
        while True:
            item = await self.next(subscription, timeout=1.0)
            if item is not None:
                yield item

    def stats(self) -> Dict[str, int]:
        """Broker counters for the metrics endpoint."""
        return {
            "topics": len(self._topics),
            "subscriptions": len(self._subscriptions),
            "published": self._published,
            "dropped": self._dropped,
        }

    @property
    def bus(self) -> MessageBus:
        return self._bus


# Global message bus singleton
_bus: Optional[MessageBus] = None
_broker: Optional[MessageBroker] = None


def get_message_bus() -> MessageBus:
    """Get the global message bus singleton."""
    global _bus
    if _bus is None:
        _bus = MessageBus()
    return _bus


async def init_message_bus() -> MessageBus:
    """Initialize and start the global message bus."""
    bus = get_message_bus()
    await bus.start()
    return bus


def get_message_broker() -> MessageBroker:
    """Get the global topic broker singleton."""
    global _broker
    if _broker is None:
        _broker = MessageBroker(get_message_bus())
    return _broker


__all__ = [
    "MessageBroker",
    "MessageBus",
    "TopicHandler",
    "TopicSubscription",
    "get_message_broker",
    "get_message_bus",
    "init_message_bus",
]
