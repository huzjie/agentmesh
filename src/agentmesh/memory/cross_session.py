"""
Cross-session memory.

Implements the "shared context" half of the Claude Code cross-session pattern:
an agent finishing one session can leave findings, decisions and artifacts for a
different session to pick up, without either side holding a direct reference to
the other.

Contents are budgeted against ``config.memory.cross_session.max_shared_context_tokens``
and expire after a configurable TTL so long-lived processes do not leak memory.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional

import structlog

from agentmesh.core.config import get_config
from agentmesh.memory.session import estimate_tokens

logger = structlog.get_logger("agentmesh.memory.cross_session")

#: Contexts older than this are dropped by :meth:`CrossSessionMemory.purge_expired`.
DEFAULT_TTL_SECONDS = 24 * 3600

#: Sentinel receiver meaning "any session may read this".
BROADCAST = "*"


class ContextKind(str, Enum):
    """Semantic category of a shared context, used for filtering."""

    FINDING = "finding"
    DECISION = "decision"
    ARTIFACT = "artifact"
    SUMMARY = "summary"
    HANDOFF = "handoff"
    NOTE = "note"


@dataclass
class SharedContext:
    """One piece of context handed from one session to another."""

    key: str
    from_session: str
    to_session: str
    context: str
    kind: ContextKind = ContextKind.NOTE
    created_at: datetime = field(default_factory=datetime.utcnow)
    read_count: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def token_estimate(self) -> int:
        """Approximate token cost of the payload."""
        return estimate_tokens(self.context)

    def is_expired(self, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> bool:
        """Whether this context is older than ``ttl_seconds``."""
        return datetime.utcnow() - self.created_at > timedelta(seconds=ttl_seconds)

    def readable_by(self, session_id: str) -> bool:
        """Whether ``session_id`` is an intended recipient."""
        return self.to_session in (session_id, BROADCAST)

    def to_dict(self) -> Dict[str, Any]:
        """Backwards-compatible mapping (``from``/``to``/``context``/``timestamp``)."""
        return {
            "key": self.key,
            "from": self.from_session,
            "to": self.to_session,
            "context": self.context,
            "kind": self.kind.value,
            "timestamp": self.created_at.isoformat(),
            "read_count": self.read_count,
            "metadata": self.metadata,
        }


class CrossSessionMemory:
    """
    Cross-session memory that persists context between agent sessions.
    Agents can share key findings, context summaries, and decisions
    across session boundaries.
    """

    def __init__(self, ttl_seconds: int = DEFAULT_TTL_SECONDS, max_entries: int = 10_000):
        self._shared_contexts: Dict[str, SharedContext] = {}
        self._config = get_config().memory.cross_session
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries

    # ------------------------------------------------------------------ #
    # writing
    # ------------------------------------------------------------------ #

    def share_context(
        self,
        from_session: str,
        to_session: str,
        context: str,
        key: str = "",
        kind: ContextKind | str = ContextKind.NOTE,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Share context from one session to another."""
        if not self._config.enabled:
            logger.debug("cross_session_disabled", from_session=from_session)
            return

        entry_key = key or f"{from_session}->{to_session}-{uuid.uuid4().hex[:8]}"
        self._shared_contexts[entry_key] = SharedContext(
            key=entry_key,
            from_session=from_session,
            to_session=to_session,
            context=context[: self._config.max_shared_context_tokens * 4],
            kind=ContextKind(kind),
            metadata=dict(metadata or {}),
        )
        self._enforce_capacity()
        logger.info("context_shared", from_session=from_session, to_session=to_session)

    def broadcast_context(
        self,
        from_session: str,
        context: str,
        key: str = "",
        kind: ContextKind | str = ContextKind.FINDING,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Publish context readable by every session."""
        self.share_context(from_session, BROADCAST, context, key=key, kind=kind, metadata=metadata)

    def handoff(self, from_session: str, to_session: str, summary: str, artifacts: Optional[Dict[str, Any]] = None) -> str:
        """
        Record a structured handoff and return its key.

        Convenience wrapper used by the orchestrator when one agent passes work
        to another mid-workflow.
        """
        key = f"handoff-{uuid.uuid4().hex[:10]}"
        self.share_context(
            from_session,
            to_session,
            summary,
            key=key,
            kind=ContextKind.HANDOFF,
            metadata={"artifacts": artifacts or {}},
        )
        return key

    # ------------------------------------------------------------------ #
    # reading
    # ------------------------------------------------------------------ #

    def get_shared_contexts(
        self, session_id: str, kind: Optional[ContextKind | str] = None, include_expired: bool = False
    ) -> List[Dict[str, Any]]:
        """Get all contexts shared to a session."""
        wanted = ContextKind(kind) if kind is not None else None
        results = []
        for ctx in self._shared_contexts.values():
            if not ctx.readable_by(session_id):
                continue
            if wanted is not None and ctx.kind is not wanted:
                continue
            if not include_expired and ctx.is_expired(self._ttl_seconds):
                continue
            ctx.read_count += 1
            results.append(ctx.to_dict())
        results.sort(key=lambda c: c["timestamp"])
        return results

    def get_context_summary(self, session_id: str, limit: int = 5, max_chars: int = 200) -> str:
        """Get a summary of all shared contexts for a session."""
        contexts = self.get_shared_contexts(session_id)
        if not contexts:
            return ""
        parts = [f"[From {c['from']}]: {c['context'][:max_chars]}" for c in contexts[-limit:]]
        return " | ".join(parts)

    def get(self, key: str) -> Optional[SharedContext]:
        """Fetch a single shared context by key."""
        ctx = self._shared_contexts.get(key)
        if ctx is not None:
            ctx.read_count += 1
        return ctx

    def search(self, query: str, session_id: str = "", limit: int = 10) -> List[SharedContext]:
        """Substring search across shared contexts, newest first."""
        needle = query.lower().strip()
        if not needle:
            return []
        matches = [
            ctx
            for ctx in self._shared_contexts.values()
            if needle in ctx.context.lower() and (not session_id or ctx.readable_by(session_id))
        ]
        matches.sort(key=lambda c: c.created_at, reverse=True)
        return matches[:limit]

    def sessions(self) -> List[str]:
        """Every session id that has produced or received context."""
        known = set()
        for ctx in self._shared_contexts.values():
            known.add(ctx.from_session)
            if ctx.to_session != BROADCAST:
                known.add(ctx.to_session)
        return sorted(known)

    # ------------------------------------------------------------------ #
    # maintenance
    # ------------------------------------------------------------------ #

    def clear_session(self, session_id: str) -> None:
        """Remove all shared contexts for a session."""
        keys_to_remove = [
            k for k, v in self._shared_contexts.items()
            if v.from_session == session_id or v.to_session == session_id
        ]
        for key in keys_to_remove:
            self._shared_contexts.pop(key, None)

    def purge_expired(self) -> int:
        """Drop contexts past their TTL. Returns the number removed."""
        expired = [k for k, v in self._shared_contexts.items() if v.is_expired(self._ttl_seconds)]
        for key in expired:
            self._shared_contexts.pop(key, None)
        if expired:
            logger.debug("cross_session_purged", removed=len(expired))
        return len(expired)

    def clear(self) -> int:
        """Remove every shared context. Returns the number removed."""
        count = len(self._shared_contexts)
        self._shared_contexts.clear()
        return count

    def _enforce_capacity(self) -> None:
        """Evict the oldest contexts once ``max_entries`` is exceeded."""
        overflow = len(self._shared_contexts) - self._max_entries
        if overflow <= 0:
            return
        oldest = sorted(self._shared_contexts.values(), key=lambda c: c.created_at)[:overflow]
        for ctx in oldest:
            self._shared_contexts.pop(ctx.key, None)

    # ------------------------------------------------------------------ #
    # persistence & introspection
    # ------------------------------------------------------------------ #

    def export(self) -> List[Dict[str, Any]]:
        """Serialize every shared context."""
        return [ctx.to_dict() for ctx in self._shared_contexts.values()]

    def load(self, records: Iterable[Dict[str, Any]]) -> int:
        """Restore contexts produced by :meth:`export`. Returns the count loaded."""
        loaded = 0
        for record in records:
            key = record.get("key") or f"loaded-{uuid.uuid4().hex[:8]}"
            try:
                created = datetime.fromisoformat(record.get("timestamp", ""))
            except (TypeError, ValueError):
                created = datetime.utcnow()
            self._shared_contexts[key] = SharedContext(
                key=key,
                from_session=record.get("from", "unknown"),
                to_session=record.get("to", BROADCAST),
                context=record.get("context", ""),
                kind=ContextKind(record.get("kind", ContextKind.NOTE.value)),
                created_at=created,
                read_count=int(record.get("read_count", 0)),
                metadata=record.get("metadata") or {},
            )
            loaded += 1
        return loaded

    def stats(self) -> Dict[str, Any]:
        """Counters for monitoring endpoints."""
        by_kind: Dict[str, int] = {}
        for ctx in self._shared_contexts.values():
            by_kind[ctx.kind.value] = by_kind.get(ctx.kind.value, 0) + 1
        return {
            "enabled": self._config.enabled,
            "entries": len(self._shared_contexts),
            "sessions": len(self.sessions()),
            "total_tokens": sum(c.token_estimate for c in self._shared_contexts.values()),
            "by_kind": by_kind,
            "ttl_seconds": self._ttl_seconds,
        }

    def __len__(self) -> int:
        return len(self._shared_contexts)


__all__ = [
    "BROADCAST",
    "DEFAULT_TTL_SECONDS",
    "ContextKind",
    "CrossSessionMemory",
    "SharedContext",
]
