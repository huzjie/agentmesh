"""
AgentMesh Message Persistence — Durable storage for bus traffic.

Three interchangeable backends implement the :class:`MessageStore` interface:

- :class:`InMemoryMessageStore` — bounded ring buffer, used in tests
- :class:`SQLiteMessageStore`  — zero-dependency durable store (stdlib sqlite3
  executed off the event loop via ``asyncio.to_thread``)
- :class:`RedisMessageStore`   — shared store for horizontally scaled brokers

All backends store the full :class:`AgentMessage` payload so a restarted agent
can replay everything it missed.
"""

from __future__ import annotations

import asyncio
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import structlog

from agentmesh.core.config import get_config
from agentmesh.core.exceptions import MessageBusError
from agentmesh.core.models import AgentMessage, MessageType
from agentmesh.core.serialization import dumps, loads

logger = structlog.get_logger("agentmesh.message_bus.persistence")

DEFAULT_SQLITE_PATH = "data/agentmesh-messages.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    message_id     TEXT PRIMARY KEY,
    message_type   TEXT NOT NULL,
    priority       TEXT NOT NULL,
    sender_id      TEXT NOT NULL,
    receiver_id    TEXT,
    session_id     TEXT,
    workflow_id    TEXT,
    correlation_id TEXT,
    topic          TEXT DEFAULT '',
    created_at     TEXT NOT NULL,
    expires_at     TEXT,
    payload        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_receiver ON messages(receiver_id);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id);
CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at);
CREATE INDEX IF NOT EXISTS idx_messages_correlation ON messages(correlation_id);
"""


class MessageStore(ABC):
    """Abstract durable store for bus messages."""

    @abstractmethod
    async def connect(self) -> None:
        """Open the backing resource."""

    @abstractmethod
    async def close(self) -> None:
        """Release the backing resource."""

    @abstractmethod
    async def append(self, message: AgentMessage, topic: str = "") -> str:
        """Persist a message and return its id."""

    @abstractmethod
    async def get(self, message_id: str) -> Optional[AgentMessage]:
        """Load a single message."""

    @abstractmethod
    async def query(
        self,
        receiver_id: Optional[str] = None,
        session_id: Optional[str] = None,
        message_type: Optional[MessageType] = None,
        since: Optional[datetime] = None,
        limit: int = 100,
    ) -> List[AgentMessage]:
        """Search stored messages."""

    @abstractmethod
    async def delete(self, message_id: str) -> bool:
        """Remove a message. Returns True when a row was deleted."""

    @abstractmethod
    async def purge_expired(self, now: Optional[datetime] = None) -> int:
        """Delete messages past their ``expires_at``. Returns the row count."""

    @abstractmethod
    async def count(self) -> int:
        """Total stored messages."""

    async def replay(self, receiver_id: str, since: Optional[datetime] = None, limit: int = 500) -> List[AgentMessage]:
        """Return everything addressed to an agent since a point in time."""
        return await self.query(receiver_id=receiver_id, since=since, limit=limit)


class InMemoryMessageStore(MessageStore):
    """Bounded in-process store; the default when no backend is configured."""

    def __init__(self, max_messages: int = 10000):
        self.max_messages = max_messages
        self._messages: Dict[str, AgentMessage] = {}
        self._topics: Dict[str, str] = {}
        self._order: List[str] = []
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        logger.debug("in_memory_message_store_ready", capacity=self.max_messages)

    async def close(self) -> None:
        self._messages.clear()
        self._order.clear()
        self._topics.clear()

    async def append(self, message: AgentMessage, topic: str = "") -> str:
        async with self._lock:
            self._messages[message.message_id] = message
            self._topics[message.message_id] = topic
            self._order.append(message.message_id)
            while len(self._order) > self.max_messages:
                oldest = self._order.pop(0)
                self._messages.pop(oldest, None)
                self._topics.pop(oldest, None)
        return message.message_id

    async def get(self, message_id: str) -> Optional[AgentMessage]:
        return self._messages.get(message_id)

    async def query(
        self,
        receiver_id: Optional[str] = None,
        session_id: Optional[str] = None,
        message_type: Optional[MessageType] = None,
        since: Optional[datetime] = None,
        limit: int = 100,
    ) -> List[AgentMessage]:
        results: List[AgentMessage] = []
        for message_id in self._order:
            message = self._messages.get(message_id)
            if message is None:
                continue
            if receiver_id and message.receiver_id != receiver_id:
                continue
            if session_id and message.session_id != session_id:
                continue
            if message_type and message.message_type != message_type:
                continue
            if since and message.created_at < since:
                continue
            results.append(message)
        return results[-limit:]

    async def delete(self, message_id: str) -> bool:
        async with self._lock:
            if message_id not in self._messages:
                return False
            self._messages.pop(message_id, None)
            self._topics.pop(message_id, None)
            self._order = [m for m in self._order if m != message_id]
            return True

    async def purge_expired(self, now: Optional[datetime] = None) -> int:
        moment = now or datetime.utcnow()
        expired = [
            mid for mid, msg in self._messages.items()
            if msg.expires_at is not None and msg.expires_at <= moment
        ]
        for message_id in expired:
            await self.delete(message_id)
        return len(expired)

    async def count(self) -> int:
        return len(self._messages)


class SQLiteMessageStore(MessageStore):
    """
    Durable store backed by stdlib ``sqlite3``.

    All blocking calls run in a worker thread so the event loop is never
    stalled. The connection uses WAL mode for concurrent readers.
    """

    def __init__(self, path: str = DEFAULT_SQLITE_PATH):
        self.path = path
        self._conn: Optional[sqlite3.Connection] = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        if self._conn is not None:
            return

        def _open() -> sqlite3.Connection:
            db_path = Path(self.path)
            if db_path.parent and str(db_path.parent) not in ("", "."):
                db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(db_path), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(_SCHEMA)
            conn.commit()
            return conn

        self._conn = await asyncio.to_thread(_open)
        logger.info("sqlite_message_store_connected", path=self.path)

    async def close(self) -> None:
        if self._conn is None:
            return
        conn, self._conn = self._conn, None
        await asyncio.to_thread(conn.close)
        logger.info("sqlite_message_store_closed")

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise MessageBusError("SQLiteMessageStore is not connected; call connect() first")
        return self._conn

    async def append(self, message: AgentMessage, topic: str = "") -> str:
        conn = self._require_conn()
        row = (
            message.message_id,
            message.message_type.value,
            message.priority.value,
            message.sender_id,
            message.receiver_id,
            message.session_id,
            message.workflow_id,
            message.correlation_id,
            topic,
            message.created_at.isoformat(),
            message.expires_at.isoformat() if message.expires_at else None,
            message.model_dump_json(),
        )

        def _insert() -> None:
            # sqlite3 connections act as transaction context managers.
            with conn:
                conn.execute(
                    "INSERT OR REPLACE INTO messages "
                    "(message_id, message_type, priority, sender_id, receiver_id, session_id, "
                    " workflow_id, correlation_id, topic, created_at, expires_at, payload) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    row,
                )

        async with self._lock:
            await asyncio.to_thread(_insert)
        return message.message_id

    async def get(self, message_id: str) -> Optional[AgentMessage]:
        conn = self._require_conn()

        def _select() -> Optional[sqlite3.Row]:
            cur = conn.execute("SELECT payload FROM messages WHERE message_id = ?", (message_id,))
            return cur.fetchone()

        row = await asyncio.to_thread(_select)
        if row is None:
            return None
        return AgentMessage(**loads(row["payload"]))

    async def query(
        self,
        receiver_id: Optional[str] = None,
        session_id: Optional[str] = None,
        message_type: Optional[MessageType] = None,
        since: Optional[datetime] = None,
        limit: int = 100,
    ) -> List[AgentMessage]:
        conn = self._require_conn()
        clauses: List[str] = []
        params: List[Any] = []
        if receiver_id:
            clauses.append("receiver_id = ?")
            params.append(receiver_id)
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        if message_type:
            clauses.append("message_type = ?")
            params.append(message_type.value)
        if since:
            clauses.append("created_at >= ?")
            params.append(since.isoformat())
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT payload FROM messages{where} ORDER BY created_at ASC LIMIT ?"
        params.append(int(limit))

        def _select() -> List[sqlite3.Row]:
            return conn.execute(sql, params).fetchall()

        rows = await asyncio.to_thread(_select)
        return [AgentMessage(**loads(row["payload"])) for row in rows]

    async def delete(self, message_id: str) -> bool:
        conn = self._require_conn()

        def _delete() -> int:
            cur = conn.execute("DELETE FROM messages WHERE message_id = ?", (message_id,))
            conn.commit()
            return cur.rowcount

        async with self._lock:
            deleted = await asyncio.to_thread(_delete)
        return deleted > 0

    async def purge_expired(self, now: Optional[datetime] = None) -> int:
        conn = self._require_conn()
        moment = (now or datetime.utcnow()).isoformat()

        def _purge() -> int:
            cur = conn.execute("DELETE FROM messages WHERE expires_at IS NOT NULL AND expires_at <= ?", (moment,))
            conn.commit()
            return cur.rowcount

        async with self._lock:
            purged = await asyncio.to_thread(_purge)
        if purged:
            logger.info("expired_messages_purged", count=purged)
        return purged

    async def count(self) -> int:
        conn = self._require_conn()

        def _count() -> int:
            return int(conn.execute("SELECT COUNT(*) AS c FROM messages").fetchone()["c"])

        return await asyncio.to_thread(_count)


class RedisMessageStore(MessageStore):
    """
    Redis-backed store using a hash for payloads plus per-receiver sorted sets.

    Requires the optional ``redis`` package; construction fails fast with a
    :class:`MessageBusError` when it is unavailable.
    """

    def __init__(self, url: Optional[str] = None, prefix: Optional[str] = None, ttl: int = 86400):
        config = get_config()
        self.url = url or config.redis.url
        self.prefix = prefix or f"{config.redis.channel_prefix}:store"
        self.ttl = ttl
        self._redis: Any = None

    async def connect(self) -> None:
        try:
            import redis.asyncio as aioredis
        except ImportError as exc:  # pragma: no cover - depends on env
            raise MessageBusError("redis package is required for RedisMessageStore") from exc

        self._redis = aioredis.from_url(self.url, decode_responses=True)
        await self._redis.ping()
        logger.info("redis_message_store_connected", url=self.url)

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.close()
            self._redis = None

    def _require(self) -> Any:
        if self._redis is None:
            raise MessageBusError("RedisMessageStore is not connected; call connect() first")
        return self._redis

    def _index_key(self, receiver_id: str) -> str:
        return f"{self.prefix}:idx:{receiver_id}"

    async def append(self, message: AgentMessage, topic: str = "") -> str:
        redis = self._require()
        key = f"{self.prefix}:msg:{message.message_id}"
        await redis.set(key, dumps({"topic": topic, "message": message.model_dump(mode="json")}), ex=self.ttl)
        score = message.created_at.timestamp()
        await redis.zadd(self._index_key(message.receiver_id or "broadcast"), {message.message_id: score})
        if message.session_id:
            await redis.zadd(self._index_key(f"session:{message.session_id}"), {message.message_id: score})
        return message.message_id

    async def get(self, message_id: str) -> Optional[AgentMessage]:
        redis = self._require()
        raw = await redis.get(f"{self.prefix}:msg:{message_id}")
        if not raw:
            return None
        return AgentMessage(**loads(raw)["message"])

    async def query(
        self,
        receiver_id: Optional[str] = None,
        session_id: Optional[str] = None,
        message_type: Optional[MessageType] = None,
        since: Optional[datetime] = None,
        limit: int = 100,
    ) -> List[AgentMessage]:
        redis = self._require()
        if session_id:
            index = self._index_key(f"session:{session_id}")
        else:
            index = self._index_key(receiver_id or "broadcast")
        minimum = since.timestamp() if since else "-inf"
        ids = await redis.zrangebyscore(index, minimum, "+inf", start=0, num=limit)

        messages: List[AgentMessage] = []
        for message_id in ids:
            message = await self.get(message_id)
            if message is None:
                continue
            if message_type and message.message_type != message_type:
                continue
            messages.append(message)
        return messages

    async def delete(self, message_id: str) -> bool:
        redis = self._require()
        removed = await redis.delete(f"{self.prefix}:msg:{message_id}")
        return bool(removed)

    async def purge_expired(self, now: Optional[datetime] = None) -> int:
        # Redis expires payload keys automatically; here we prune stale index
        # entries older than the configured TTL.
        redis = self._require()
        cutoff = ((now or datetime.utcnow()) - timedelta(seconds=self.ttl)).timestamp()
        purged = 0
        async for key in redis.scan_iter(match=f"{self.prefix}:idx:*"):
            purged += await redis.zremrangebyscore(key, "-inf", cutoff)
        return purged

    async def count(self) -> int:
        redis = self._require()
        total = 0
        async for _ in redis.scan_iter(match=f"{self.prefix}:msg:*"):
            total += 1
        return total


async def create_message_store(backend: str = "auto", **kwargs: Any) -> MessageStore:
    """
    Build and connect a store.

    ``backend`` accepts ``memory``, ``sqlite``, ``redis`` or ``auto``. In auto
    mode the configured message-bus backend is used, falling back to sqlite and
    finally to memory when a dependency is unavailable.
    """
    config = get_config()
    choice = backend if backend != "auto" else config.message_bus.backend

    if choice == "redis":
        store: MessageStore = RedisMessageStore(**kwargs)
        try:
            await store.connect()
            return store
        except MessageBusError as exc:
            logger.warning("redis_store_unavailable_falling_back", error=str(exc))
            choice = "sqlite"

    if choice == "sqlite":
        store = SQLiteMessageStore(kwargs.get("path", DEFAULT_SQLITE_PATH))
        await store.connect()
        return store

    store = InMemoryMessageStore(kwargs.get("max_messages", 10000))
    await store.connect()
    return store


__all__ = [
    "DEFAULT_SQLITE_PATH",
    "InMemoryMessageStore",
    "MessageStore",
    "RedisMessageStore",
    "SQLiteMessageStore",
    "create_message_store",
]
