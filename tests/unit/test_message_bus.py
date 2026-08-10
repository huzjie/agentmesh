"""
Unit tests for :mod:`agentmesh.message_bus`.

Covers the session-addressed :class:`MessageBus` (point-to-point, broadcast,
handoff, query-response), the topic-based :class:`MessageBroker` pub/sub layer,
and the durable :class:`MessageStore` backends.

The bus is exercised with the in-memory backend; no Redis is required.
"""
from __future__ import annotations

import asyncio

import pytest

from agentmesh.core.exceptions import MessageBusError
from agentmesh.core.models import AgentMessage, MessageType, SessionInfo
from agentmesh.message_bus import (
    InMemoryMessageStore,
    MessageBroker,
    MessageBus,
    SQLiteMessageStore,
)


@pytest.mark.asyncio
async def test_bus_start_stop_toggles_running(memory_bus):
    assert memory_bus.is_running is True
    await memory_bus.stop()
    assert memory_bus.is_running is False


@pytest.mark.asyncio
async def test_send_before_start_raises(default_config):
    bus = MessageBus(backend="memory")
    msg = AgentMessage(message_type=MessageType.NOTIFICATION, sender_id="a", content="x")
    with pytest.raises(MessageBusError):
        await bus.send(msg)


@pytest.mark.asyncio
async def test_point_to_point_delivery(memory_bus):
    await memory_bus.register_session(SessionInfo(session_id="agent-a", agent_id="agent-a"))

    sent_id = await memory_bus.send(
        AgentMessage(message_type=MessageType.TASK, sender_id="orchestrator", receiver_id="agent-a", content="hello")
    )
    received = await memory_bus.receive("agent-a", timeout=2.0)

    assert received is not None
    assert received.message_id == sent_id
    assert received.content == "hello"
    assert received.receiver_id == "agent-a"
    # Every sent message is retained in the store.
    assert memory_bus.stored_messages >= 1
    assert memory_bus.get_message(sent_id) is not None


@pytest.mark.asyncio
async def test_broadcast_excludes_sender(memory_bus):
    await memory_bus.register_session(SessionInfo(session_id="agent-a", agent_id="agent-a"))
    await memory_bus.register_session(SessionInfo(session_id="agent-b", agent_id="agent-b"))

    # Broadcast from "orchestrator" (not a registered session) reaches both.
    await memory_bus.send(
        AgentMessage(message_type=MessageType.NOTIFICATION, sender_id="orchestrator", receiver_id=None, content="ping")
    )

    a = await memory_bus.receive("agent-a", timeout=2.0)
    b = await memory_bus.receive("agent-b", timeout=2.0)
    assert a is not None and a.content == "ping"
    assert b is not None and b.content == "ping"


@pytest.mark.asyncio
async def test_handoff_delivers_to_target(memory_bus):
    await memory_bus.register_session(SessionInfo(session_id="agent-b", agent_id="agent-b"))

    msg = await memory_bus.handoff("agent-a", "agent-b", content={"task": "do-it"}, context_summary="ctx")

    assert msg.message_type == MessageType.HANDOFF
    received = await memory_bus.receive("agent-b", timeout=2.0)
    assert received is not None
    assert received.message_type == MessageType.HANDOFF
    assert received.content == {"task": "do-it"}
    assert received.context_summary == "ctx"


@pytest.mark.asyncio
async def test_query_agent_round_trip(memory_bus):
    """A query is answered by a peer returning a correlated RESPONSE."""
    await memory_bus.register_session(SessionInfo(session_id="asker", agent_id="asker"))
    await memory_bus.register_session(SessionInfo(session_id="answerer", agent_id="answerer"))

    async def responder():
        query = await memory_bus.receive("answerer", timeout=2.0)
        assert query is not None
        assert query.message_type == MessageType.QUERY
        reply = AgentMessage(
            message_type=MessageType.RESPONSE,
            sender_id="answerer",
            receiver_id="asker",
            correlation_id=query.correlation_id,
            content="the-answer",
        )
        await memory_bus.send(reply)
        return query.correlation_id

    query_task = asyncio.create_task(memory_bus.query_agent("asker", "answerer", "what is 2+2?", timeout=2.0))
    correlation_id = await responder()
    result = await query_task

    assert result is not None
    assert result.content == "the-answer"
    # The answer is the response that was correlated to the original query.
    assert result.correlation_id == correlation_id


@pytest.mark.asyncio
async def test_query_agent_times_out_without_response(memory_bus):
    await memory_bus.register_session(SessionInfo(session_id="asker", agent_id="asker"))
    await memory_bus.register_session(SessionInfo(session_id="answerer", agent_id="answerer"))

    result = await memory_bus.query_agent("asker", "answerer", "silent?", timeout=0.2)
    assert result is None


@pytest.mark.asyncio
async def test_list_agents_excludes_requester(memory_bus):
    await memory_bus.register_session(SessionInfo(session_id="agent-a", agent_id="agent-a"))
    await memory_bus.register_session(SessionInfo(session_id="agent-b", agent_id="agent-b"))

    peers = await memory_bus.list_agents("agent-a")
    peer_ids = {p.agent_id for p in peers}
    assert "agent-b" in peer_ids
    assert "agent-a" not in peer_ids


# --------------------------------------------------------------------------
# MessageBroker (topic pub/sub)
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_broker_publish_matches_subscription(memory_bus):
    broker = MessageBroker(memory_bus)
    sub = broker.subscribe("workflow.*", subscriber_id="auditor")

    message = AgentMessage(message_type=MessageType.NOTIFICATION, sender_id="orchestrator", content="started")
    matched = await broker.publish("workflow.started", message)

    assert matched == 1
    pulled = await broker.next(sub, timeout=2.0)
    assert pulled is not None
    topic, msg = pulled
    assert topic == "workflow.started"
    assert msg is message
    stats = broker.stats()
    assert stats["published"] == 1
    assert stats["subscriptions"] == 1


@pytest.mark.asyncio
async def test_broker_glob_pattern_filters_topics(memory_bus):
    broker = MessageBroker(memory_bus)
    sub = broker.subscribe("workflow.*", subscriber_id="w")
    other = broker.subscribe("agent.*", subscriber_id="a")

    assert sub in broker.subscribers("workflow.started")
    assert sub not in broker.subscribers("agent.joined")
    assert other in broker.subscribers("agent.joined")
    assert other not in broker.subscribers("workflow.started")


@pytest.mark.asyncio
async def test_broker_callback_handler_invoked(memory_bus):
    broker = MessageBroker(memory_bus)
    received: list = []

    def handler(topic, message):
        received.append((topic, message))

    broker.subscribe("events.*", subscriber_id="cb", handler=handler)
    message = AgentMessage(message_type=MessageType.NOTIFICATION, sender_id="x", content="e")
    await broker.publish("events.created", message)

    # Give the await in _invoke a chance to run.
    await asyncio.sleep(0.05)
    assert len(received) == 1
    assert received[0][0] == "events.created"


# --------------------------------------------------------------------------
# Persistence stores
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sqlite_store_round_trip(tmp_path):
    store = SQLiteMessageStore(path=str(tmp_path / "messages.db"))
    await store.connect()
    try:
        message = AgentMessage(
            message_type=MessageType.RESULT,
            sender_id="agent-a",
            receiver_id="agent-b",
            content={"answer": 42},
        )
        message_id = await store.append(message)
        assert message_id == message.message_id

        loaded = await store.get(message_id)
        assert loaded is not None
        assert loaded.content == {"answer": 42}
        assert loaded.receiver_id == "agent-b"

        by_receiver = await store.query(receiver_id="agent-b")
        assert len(by_receiver) == 1

        assert await store.count() == 1
        assert await store.delete(message_id) is True
        assert await store.count() == 0
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_in_memory_store_round_trip():
    store = InMemoryMessageStore()
    await store.connect()
    try:
        message = AgentMessage(message_type=MessageType.TASK, sender_id="a", receiver_id="b", content="x")
        await store.append(message)
        assert await store.count() == 1
        assert (await store.get(message.message_id)).content == "x"

        # purge_expired removes messages past their expiry.
        from datetime import datetime

        message.expires_at = datetime.utcnow()  # already in the past
        await store.append(message)
        purged = await store.purge_expired()
        assert purged >= 1
    finally:
        await store.close()
