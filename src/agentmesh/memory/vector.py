"""
AgentMesh Vector Memory — semantic search over past interactions.

:class:`VectorMemory` stores :class:`~agentmesh.memory.session.MemoryEntry`
records with their embeddings and answers similarity queries using cosine
similarity.  The embedder backend is pluggable: supply any object with an
``embed(text)`` method (sync or async) or a plain callable, and
:meth:`VectorMemory.add_text` will produce embeddings automatically.  Callers
that already have embeddings can keep using :meth:`VectorMemory.add` directly.

Re-exported from :mod:`agentmesh.memory` so ``from agentmesh.memory import
VectorMemory`` keeps working unchanged.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Union

import structlog

from agentmesh.core.config import get_config
from agentmesh.memory.session import MemoryEntry

logger = structlog.get_logger("agentmesh.memory.vector")

#: Any object accepted as an embedder backend.
Embedder = Union[Callable[[str], Any], Any]


class VectorMemory:
    """
    Vector-based semantic memory with a pluggable embedder backend.

    Usage::

        memory = VectorMemory(embedder=my_embedder)
        await memory.add_text("kubernetes deployment guide", metadata={"doc": 1})
        results = await memory.search(await memory.embed("kubernetes"), top_k=5)

    Without an embedder, :meth:`add` still works when callers pass embeddings
    explicitly, and :meth:`search` falls back to pure cosine similarity.
    """

    def __init__(self, embedder: Optional[Embedder] = None) -> None:
        self._entries: List[MemoryEntry] = []
        self._config = get_config().memory.vector_store
        self._embedder: Optional[Any] = embedder
        logger.debug("vector_memory_initialized", embedder=type(embedder).__name__ if embedder else None)

    # ------------------------------------------------------------------ #
    # embedding
    # ------------------------------------------------------------------ #

    async def embed(self, text: str) -> List[float]:
        """
        Embed ``text`` with the configured backend.

        Raises :class:`ValueError` when no embedder is configured.
        """
        if self._embedder is None:
            raise ValueError("No embedder configured for VectorMemory")
        backend = self._embedder
        if callable(backend):
            result = backend(text)
        elif hasattr(backend, "embed"):
            result = backend.embed(text)
        else:
            raise TypeError(f"Unsupported embedder: {type(backend).__name__}")
        if asyncio.iscoroutine(result):
            result = await result
        return list(result)

    # ------------------------------------------------------------------ #
    # storage
    # ------------------------------------------------------------------ #

    async def add(
        self,
        content: str,
        embedding: List[float],
        metadata: Optional[Dict] = None,
    ) -> MemoryEntry:
        """Add a vector memory entry with a precomputed embedding."""
        entry = MemoryEntry(
            content=content,
            memory_type="vector",
            metadata=metadata,
            embedding=embedding,
        )
        self._entries.append(entry)
        return entry

    async def add_text(self, content: str, metadata: Optional[Dict] = None) -> MemoryEntry:
        """Embed ``content`` via the configured backend and store it."""
        embedding = await self.embed(content)
        return await self.add(content, embedding, metadata)

    # ------------------------------------------------------------------ #
    # querying
    # ------------------------------------------------------------------ #

    async def search(self, query_embedding: List[float], top_k: int = 5) -> List[MemoryEntry]:
        """Return the ``top_k`` most similar entries by cosine similarity."""
        if not self._entries:
            return []

        ranked = []
        for entry in self._entries:
            if entry.embedding:
                similarity = self._cosine_similarity(query_embedding, entry.embedding)
                ranked.append((entry, similarity))

        ranked.sort(key=lambda pair: pair[1], reverse=True)
        results = [entry for entry, _ in ranked[:top_k]]
        for entry in results:
            entry.access_count += 1
            entry.last_accessed = datetime.utcnow()
        return results

    @staticmethod
    def _cosine_similarity(a: List[float], b: List[float]) -> float:
        """Compute the cosine similarity between two vectors."""
        if len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = sum(x * x for x in a) ** 0.5
        norm_b = sum(x * x for x in b) ** 0.5
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)

    # ------------------------------------------------------------------ #
    # introspection
    # ------------------------------------------------------------------ #

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self):
        return iter(self._entries)

    @property
    def embedder(self) -> Optional[Any]:
        """The configured embedder backend."""
        return self._embedder

    def clear(self) -> None:
        """Drop every stored entry."""
        self._entries.clear()


__all__ = ["VectorMemory"]
