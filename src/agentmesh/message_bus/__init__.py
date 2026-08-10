"""
AgentMesh Message Bus — Cross-session communication backbone.

Enables agents to discover peers, send messages, and receive responses
across sessions. Implements the Claude Code cross-session messaging pattern:
agents can hand off context, query each other, and coordinate work
without human intervention.

The implementation is split across four submodules; everything is re-exported
here so ``from agentmesh.message_bus import MessageBus`` keeps working:

- :mod:`agentmesh.message_bus.broker`      — MessageBus + topic MessageBroker
- :mod:`agentmesh.message_bus.router`      — rule-based MessageRouter
- :mod:`agentmesh.message_bus.persistence` — durable MessageStore backends
- :mod:`agentmesh.message_bus.protocol`    — wire envelopes, codecs, framing
"""

from __future__ import annotations

import structlog

from agentmesh.message_bus.broker import (
    MessageBroker,
    MessageBus,
    TopicHandler,
    TopicSubscription,
    get_message_broker,
    get_message_bus,
    init_message_bus,
)
from agentmesh.message_bus.persistence import (
    DEFAULT_SQLITE_PATH,
    InMemoryMessageStore,
    MessageStore,
    RedisMessageStore,
    SQLiteMessageStore,
    create_message_store,
)
from agentmesh.message_bus.protocol import (
    PROTOCOL_VERSION,
    Envelope,
    FrameDecoder,
    JSONCodec,
    MessageCodec,
    PayloadKind,
    deserialize_message,
    get_codec,
    pack_frame,
    serialize_message,
    set_codec,
    unpack_frame,
)
from agentmesh.message_bus.router import (
    BalanceStrategy,
    LoadBalancer,
    MessageRouter,
    RoutingRule,
    RuleKind,
    build_default_router,
)

logger = structlog.get_logger("agentmesh.message_bus")

__all__ = [
    # broker
    "MessageBroker",
    "MessageBus",
    "TopicHandler",
    "TopicSubscription",
    "get_message_broker",
    "get_message_bus",
    "init_message_bus",
    # router
    "BalanceStrategy",
    "LoadBalancer",
    "MessageRouter",
    "RoutingRule",
    "RuleKind",
    "build_default_router",
    # persistence
    "DEFAULT_SQLITE_PATH",
    "InMemoryMessageStore",
    "MessageStore",
    "RedisMessageStore",
    "SQLiteMessageStore",
    "create_message_store",
    # protocol
    "PROTOCOL_VERSION",
    "Envelope",
    "FrameDecoder",
    "JSONCodec",
    "MessageCodec",
    "PayloadKind",
    "deserialize_message",
    "get_codec",
    "pack_frame",
    "serialize_message",
    "set_codec",
    "unpack_frame",
]
