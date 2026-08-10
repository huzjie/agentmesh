"""
AgentMesh Memory — Persistent memory system for agents.

Provides:
- Session memory: conversation history with auto-summarization
- Cross-session memory: shared context between agent sessions
- Vector memory: semantic search over past interactions (pgvector)
- Working memory: agent scratchpad for intermediate reasoning
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import structlog

from agentmesh.core.config import get_config
from agentmesh.memory.vector import VectorMemory

logger = structlog.get_logger("agentmesh.memory")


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


class SessionMemory:
    """
    Per-session conversation memory with auto-summarization.
    When the conversation exceeds the summary threshold, older messages
    are automatically summarized to conserve context window space.
    """

    def __init__(self, session_id: str):
        self.session_id = session_id
        self._entries: List[MemoryEntry] = []
        self._summary: str = ""
        self._config = get_config().memory.session

    def add(self, role: str, content: str, metadata: Optional[Dict] = None) -> MemoryEntry:
        """Add a message to session memory."""
        entry = MemoryEntry(content=content, role=role, metadata=metadata)
        self._entries.append(entry)
        return entry

    def get_messages(self, max_tokens: Optional[int] = None) -> List[Dict[str, str]]:
        """Get messages as a list of role/content dicts for LLM consumption."""
        max_tokens = max_tokens or self._config.max_history_tokens
        messages: List[Dict[str, str]] = []

        if self._summary:
            messages.append({"role": "system", "content": f"[Previous conversation summary]: {self._summary}"})

        # Rough token estimation: ~4 chars per token
        total_chars = sum(len(e.content) for e in self._entries)
        estimated_tokens = total_chars // 4

        if estimated_tokens > self._config.summarize_threshold:
            self._auto_summarize()

        for entry in self._entries[-50:]:  # Last 50 messages
            messages.append({"role": entry.role, "content": entry.content})

        return messages

    def _auto_summarize(self) -> None:
        """Summarize older messages to save context space."""
        if len(self._entries) < 10:
            return

        # Keep the last 10 messages, summarize the rest
        to_summarize = self._entries[:-10]
        recent = self._entries[-10:]

        # Simple extractive summary (in production, use an LLM call)
        summary_parts = []
        for entry in to_summarize[-20:]:  # Summarize last 20 of old messages
            summary_parts.append(f"[{entry.role}]: {entry.content[:100]}...")

        self._summary = " | ".join(summary_parts)
        self._entries = recent
        logger.debug("memory_summarized", session_id=self.session_id, old_count=len(to_summarize))

    def clear(self) -> None:
        """Clear all session memory."""
        self._entries.clear()
        self._summary = ""

    def __len__(self) -> int:
        return len(self._entries)


class CrossSessionMemory:
    """
    Cross-session memory that persists context between agent sessions.
    Agents can share key findings, context summaries, and decisions
    across session boundaries.
    """

    def __init__(self):
        self._shared_contexts: Dict[str, Dict[str, Any]] = {}
        self._config = get_config().memory.cross_session

    def share_context(self, from_session: str, to_session: str, context: str, key: str = "") -> None:
        """Share context from one session to another."""
        entry_key = key or f"{from_session}->{to_session}-{uuid.uuid4().hex[:8]}"
        self._shared_contexts[entry_key] = {
            "from": from_session,
            "to": to_session,
            "context": context[:self._config.max_shared_context_tokens * 4],
            "timestamp": datetime.utcnow().isoformat(),
        }
        logger.info("context_shared", from_session=from_session, to_session=to_session)

    def get_shared_contexts(self, session_id: str) -> List[Dict[str, Any]]:
        """Get all contexts shared to a session."""
        return [
            ctx for ctx in self._shared_contexts.values()
            if ctx["to"] == session_id
        ]

    def get_context_summary(self, session_id: str) -> str:
        """Get a summary of all shared contexts for a session."""
        contexts = self.get_shared_contexts(session_id)
        if not contexts:
            return ""
        parts = [f"[From {c['from']}]: {c['context'][:200]}" for c in contexts[-5:]]
        return " | ".join(parts)

    def clear_session(self, session_id: str) -> None:
        """Remove all shared contexts for a session."""
        keys_to_remove = [
            k for k, v in self._shared_contexts.items()
            if v["from"] == session_id or v["to"] == session_id
        ]
        for key in keys_to_remove:
            self._shared_contexts.pop(key, None)


class MemoryManager:
    """
    Central memory manager that coordinates all memory subsystems.
    """

    def __init__(self):
        self._session_memories: Dict[str, SessionMemory] = {}
        self._cross_session = CrossSessionMemory()
        self._vector = VectorMemory()
        logger.info("memory_manager_initialized")

    def get_session_memory(self, session_id: str) -> SessionMemory:
        """Get or create session memory for a session."""
        if session_id not in self._session_memories:
            self._session_memories[session_id] = SessionMemory(session_id)
        return self._session_memories[session_id]

    @property
    def cross_session(self) -> CrossSessionMemory:
        return self._cross_session

    @property
    def vector(self) -> VectorMemory:
        return self._vector

    def cleanup_session(self, session_id: str) -> None:
        """Clean up all memory for a session."""
        self._session_memories.pop(session_id, None)
        self._cross_session.clear_session(session_id)
        logger.info("session_memory_cleaned", session_id=session_id)
