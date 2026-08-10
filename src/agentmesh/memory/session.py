"""
Per-session conversation memory.

Hosts :class:`MemoryEntry` (the shared record type used by every memory
subsystem) and :class:`SessionMemory`, which keeps a rolling conversation
window and summarizes older turns once the estimated token count crosses
``config.memory.session.summarize_threshold``.

Summarization is pluggable: by default a deterministic extractive summarizer is
used so the module works offline; supplying a :class:`Summarizer` (for example
:class:`LLMSummarizer`) upgrades it to model-generated summaries.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence

import structlog

from agentmesh.core.config import get_config

logger = structlog.get_logger("agentmesh.memory.session")

#: Rough heuristic used across the memory package: ~4 characters per token.
CHARS_PER_TOKEN = 4

#: Number of most recent turns always kept verbatim when summarizing.
RECENT_WINDOW = 10


def estimate_tokens(text: str) -> int:
    """Approximate the token count of ``text`` without a tokenizer dependency."""
    return max(1, len(text) // CHARS_PER_TOKEN) if text else 0


class MemoryEntry:
    """A single memory entry."""

    def __init__(
        self,
        content: str,
        role: str = "user",
        memory_type: str = "conversation",
        metadata: Optional[Dict[str, Any]] = None,
        embedding: Optional[List[float]] = None,
    ):
        self.id = f"mem-{uuid.uuid4().hex[:16]}"
        self.content = content
        self.role = role
        self.memory_type = memory_type
        self.created_at = datetime.utcnow()
        self.metadata = metadata or {}
        self.embedding = embedding
        self.access_count = 0
        self.last_accessed: Optional[datetime] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "content": self.content,
            "role": self.role,
            "memory_type": self.memory_type,
            "created_at": self.created_at.isoformat(),
            "metadata": self.metadata,
            "access_count": self.access_count,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MemoryEntry":
        """Rebuild an entry from :meth:`to_dict` output (id and timestamps kept)."""
        entry = cls(
            content=data.get("content", ""),
            role=data.get("role", "user"),
            memory_type=data.get("memory_type", "conversation"),
            metadata=data.get("metadata") or {},
            embedding=data.get("embedding"),
        )
        if data.get("id"):
            entry.id = data["id"]
        created = data.get("created_at")
        if created:
            try:
                entry.created_at = datetime.fromisoformat(created)
            except (TypeError, ValueError):
                pass
        entry.access_count = int(data.get("access_count", 0))
        return entry

    def touch(self) -> "MemoryEntry":
        """Record an access — used by retrieval ranking and eviction."""
        self.access_count += 1
        self.last_accessed = datetime.utcnow()
        return self

    @property
    def token_estimate(self) -> int:
        """Approximate token cost of this entry."""
        return estimate_tokens(self.content)

    def __repr__(self) -> str:
        preview = self.content[:40].replace("\n", " ")
        return f"<MemoryEntry {self.role} {self.memory_type} '{preview}'>"


class Summarizer(ABC):
    """Strategy that condenses a batch of entries into a single string."""

    @abstractmethod
    async def summarize(self, entries: Sequence[MemoryEntry], previous: str = "") -> str:
        """Return a condensed representation of ``entries``."""
        ...


class ExtractiveSummarizer(Summarizer):
    """
    Deterministic, dependency-free summarizer.

    Keeps the leading sentence of each turn, truncated to ``max_chars_per_turn``,
    which is enough to preserve topical continuity without an LLM round trip.
    """

    def __init__(self, max_turns: int = 20, max_chars_per_turn: int = 100):
        self.max_turns = max_turns
        self.max_chars_per_turn = max_chars_per_turn

    async def summarize(self, entries: Sequence[MemoryEntry], previous: str = "") -> str:
        parts = []
        if previous:
            parts.append(previous)
        for entry in list(entries)[-self.max_turns :]:
            snippet = entry.content[: self.max_chars_per_turn]
            suffix = "..." if len(entry.content) > self.max_chars_per_turn else ""
            parts.append(f"[{entry.role}]: {snippet}{suffix}")
        return " | ".join(parts)


class LLMSummarizer(Summarizer):
    """
    Summarizer backed by the configured provider registry.

    Falls back to :class:`ExtractiveSummarizer` if the registry is unavailable or
    the call fails, so memory handling never breaks the agent loop.
    """

    PROMPT = (
        "Condense the following conversation into a factual summary. "
        "Preserve decisions, names, numbers and open questions. "
        "Answer with the summary only, under 200 words.\n\n"
    )

    def __init__(self, provider_registry: Any = None, provider: str = "", model: str = ""):
        self._registry = provider_registry
        self._provider = provider
        self._model = model
        self._fallback = ExtractiveSummarizer()

    async def summarize(self, entries: Sequence[MemoryEntry], previous: str = "") -> str:
        transcript = "\n".join(f"{e.role}: {e.content}" for e in entries)
        if previous:
            transcript = f"Earlier summary: {previous}\n\n{transcript}"

        registry = self._registry
        if registry is None:
            try:
                from agentmesh.providers import ProviderRegistry

                registry = ProviderRegistry()
            except Exception:
                registry = None

        if registry is not None:
            try:
                response = await registry.chat(
                    messages=[{"role": "user", "content": self.PROMPT + transcript}],
                    provider=self._provider or None,
                    model=self._model or None,
                )
                text = getattr(response, "content", "") or ""
                if text.strip():
                    return text.strip()
            except Exception as e:
                logger.warning("llm_summarize_failed", error=str(e))

        return await self._fallback.summarize(entries, previous)


class SessionMemory:
    """
    Per-session conversation memory with auto-summarization.
    When the conversation exceeds the summary threshold, older messages
    are automatically summarized to conserve context window space.
    """

    def __init__(self, session_id: str, summarizer: Optional[Summarizer] = None):
        self.session_id = session_id
        self._entries: List[MemoryEntry] = []
        self._summary: str = ""
        self._config = get_config().memory.session
        self._summarizer = summarizer or ExtractiveSummarizer()
        self._summarized_count = 0

    def add(self, role: str, content: str, metadata: Optional[Dict] = None) -> MemoryEntry:
        """Add a message to session memory."""
        entry = MemoryEntry(content=content, role=role, metadata=metadata)
        self._entries.append(entry)
        return entry

    def extend(self, messages: Iterable[Dict[str, Any]]) -> List[MemoryEntry]:
        """Bulk-append ``{"role": ..., "content": ...}`` dicts."""
        return [
            self.add(m.get("role", "user"), m.get("content", ""), m.get("metadata"))
            for m in messages
        ]

    def get_messages(self, max_tokens: Optional[int] = None) -> List[Dict[str, str]]:
        """Get messages as a list of role/content dicts for LLM consumption."""
        max_tokens = max_tokens or self._config.max_history_tokens
        messages: List[Dict[str, str]] = []

        if self.estimated_tokens > self._config.summarize_threshold:
            self._auto_summarize()

        if self._summary:
            messages.append({"role": "system", "content": f"[Previous conversation summary]: {self._summary}"})

        budget = max_tokens - estimate_tokens(self._summary)
        window: List[Dict[str, str]] = []
        for entry in reversed(self._entries[-50:]):  # Last 50 messages
            cost = entry.token_estimate
            if budget - cost < 0 and window:
                break
            budget -= cost
            window.append({"role": entry.role, "content": entry.content})

        messages.extend(reversed(window))
        return messages

    def _auto_summarize(self) -> None:
        """Summarize older messages to save context space."""
        if len(self._entries) < RECENT_WINDOW:
            return

        # Keep the most recent turns, summarize the rest
        to_summarize = self._entries[:-RECENT_WINDOW]
        recent = self._entries[-RECENT_WINDOW:]
        if not to_summarize:
            return

        parts = []
        if self._summary:
            parts.append(self._summary)
        for entry in to_summarize[-20:]:  # Summarize last 20 of old messages
            parts.append(f"[{entry.role}]: {entry.content[:100]}...")

        self._summary = " | ".join(parts)
        self._entries = recent
        self._summarized_count += len(to_summarize)
        logger.debug("memory_summarized", session_id=self.session_id, old_count=len(to_summarize))

    async def summarize_now(self, keep_recent: int = RECENT_WINDOW) -> str:
        """
        Force a summarization pass using the configured :class:`Summarizer`.

        Returns the new summary. Unlike :meth:`_auto_summarize` this can call an
        LLM, so it must be awaited.
        """
        if len(self._entries) <= keep_recent:
            return self._summary

        to_summarize = self._entries[:-keep_recent] if keep_recent else list(self._entries)
        recent = self._entries[-keep_recent:] if keep_recent else []

        self._summary = await self._summarizer.summarize(to_summarize, self._summary)
        self._entries = recent
        self._summarized_count += len(to_summarize)
        logger.info(
            "memory_summarized_explicit",
            session_id=self.session_id,
            summarized=len(to_summarize),
            summary_tokens=estimate_tokens(self._summary),
        )
        return self._summary

    def search(self, query: str, limit: int = 5) -> List[MemoryEntry]:
        """Case-insensitive substring search over retained turns, newest first."""
        needle = query.lower().strip()
        if not needle:
            return []
        hits = [e for e in reversed(self._entries) if needle in e.content.lower()]
        return [e.touch() for e in hits[:limit]]

    def last(self, n: int = 1, role: str = "") -> List[MemoryEntry]:
        """Return the ``n`` most recent entries, optionally filtered by role."""
        pool = [e for e in self._entries if not role or e.role == role]
        return pool[-n:]

    @property
    def summary(self) -> str:
        """The rolling summary of turns that have been compacted away."""
        return self._summary

    @summary.setter
    def summary(self, value: str) -> None:
        self._summary = value

    @property
    def entries(self) -> List[MemoryEntry]:
        """The retained (non-summarized) entries."""
        return list(self._entries)

    @property
    def estimated_tokens(self) -> int:
        """Approximate token footprint of the retained conversation."""
        return sum(e.token_estimate for e in self._entries) + estimate_tokens(self._summary)

    def stats(self) -> Dict[str, Any]:
        """Counters for the ``/sessions/{id}/memory`` endpoint."""
        return {
            "session_id": self.session_id,
            "entries": len(self._entries),
            "summarized_entries": self._summarized_count,
            "estimated_tokens": self.estimated_tokens,
            "has_summary": bool(self._summary),
            "max_history_tokens": self._config.max_history_tokens,
            "summarize_threshold": self._config.summarize_threshold,
        }

    def to_dict(self) -> Dict[str, Any]:
        """Serializable snapshot used for persistence and handoffs."""
        return {
            "session_id": self.session_id,
            "summary": self._summary,
            "entries": [e.to_dict() for e in self._entries],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SessionMemory":
        """Restore a session from :meth:`to_dict` output."""
        memory = cls(data.get("session_id", "restored"))
        memory._summary = data.get("summary", "")
        memory._entries = [MemoryEntry.from_dict(e) for e in data.get("entries", [])]
        return memory

    def clear(self) -> None:
        """Clear all session memory."""
        self._entries.clear()
        self._summary = ""
        self._summarized_count = 0

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self):
        return iter(self._entries)

    def __repr__(self) -> str:
        return f"<SessionMemory {self.session_id} entries={len(self._entries)}>"


__all__ = [
    "CHARS_PER_TOKEN",
    "RECENT_WINDOW",
    "ExtractiveSummarizer",
    "LLMSummarizer",
    "MemoryEntry",
    "SessionMemory",
    "Summarizer",
    "estimate_tokens",
]
