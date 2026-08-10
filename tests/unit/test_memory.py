"""
Unit tests for agentmesh.memory — session history + auto-summarisation,
cross-session hand-off context and the vector store.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from agentmesh.memory import (
    CrossSessionMemory,
    MemoryEntry,
    MemoryManager,
    SessionMemory,
    VectorMemory,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# MemoryEntry
# ---------------------------------------------------------------------------


class TestMemoryEntry:
    def test_defaults(self):
        entry = MemoryEntry(content="hello")

        assert entry.id.startswith("mem-")
        assert entry.content == "hello"
        assert entry.role == "user"
        assert entry.memory_type == "conversation"
        assert entry.metadata == {}
        assert entry.embedding is None
        assert entry.access_count == 0
        assert entry.last_accessed is None
        assert isinstance(entry.created_at, datetime)

    def test_ids_are_unique(self):
        assert MemoryEntry(content="a").id != MemoryEntry(content="a").id

    def test_to_dict_is_json_friendly(self):
        entry = MemoryEntry(content="hi", role="assistant", metadata={"turn": 3})
        data = entry.to_dict()

        assert data["content"] == "hi"
        assert data["role"] == "assistant"
        assert data["metadata"] == {"turn": 3}
        assert data["access_count"] == 0
        datetime.fromisoformat(data["created_at"])
        assert "embedding" not in data


# ---------------------------------------------------------------------------
# SessionMemory
# ---------------------------------------------------------------------------


class TestSessionMemory:
    def test_add_and_length(self, default_config):
        memory = SessionMemory("sess-1")
        assert len(memory) == 0

        entry = memory.add("user", "what is agentmesh?")
        assert isinstance(entry, MemoryEntry)
        assert entry.role == "user"
        assert len(memory) == 1

    def test_get_messages_returns_llm_shaped_history(self, default_config):
        memory = SessionMemory("sess-1")
        memory.add("user", "ping")
        memory.add("assistant", "pong")

        assert memory.get_messages() == [
            {"role": "user", "content": "ping"},
            {"role": "assistant", "content": "pong"},
        ]

    def test_get_messages_caps_at_last_50(self, default_config):
        memory = SessionMemory("sess-1")
        for i in range(60):
            memory.add("user", f"m{i}")

        messages = memory.get_messages()
        assert len(messages) == 50
        assert messages[0]["content"] == "m10"
        assert messages[-1]["content"] == "m59"

    def test_metadata_is_preserved(self, default_config):
        memory = SessionMemory("sess-1")
        entry = memory.add("user", "hi", metadata={"tool": "read_file"})

        assert entry.metadata == {"tool": "read_file"}

    def test_clear_resets_history_and_summary(self, default_config):
        memory = SessionMemory("sess-1")
        memory.add("user", "hi")
        memory._summary = "old summary"

        memory.clear()
        assert len(memory) == 0
        assert memory.get_messages() == []

    def test_auto_summarise_compacts_history_past_threshold(self, config_factory):
        # threshold is measured in estimated tokens (~4 chars per token)
        config_factory(lambda c: setattr(c.memory.session, "summarize_threshold", 10))
        memory = SessionMemory("sess-1")
        for i in range(15):
            memory.add("user", f"message number {i} with some filler text")

        memory.get_messages()  # triggers _auto_summarize

        assert len(memory) == 10, "older entries should have been folded into the summary"
        assert memory._summary != ""
        assert "message number 0" in memory._summary

    def test_summary_is_prepended_on_subsequent_calls(self, config_factory):
        config_factory(lambda c: setattr(c.memory.session, "summarize_threshold", 10))
        memory = SessionMemory("sess-1")
        for i in range(15):
            memory.add("user", f"message number {i} with some filler text")

        memory.get_messages()
        messages = memory.get_messages()

        assert messages[0]["role"] == "system"
        assert messages[0]["content"].startswith("[Previous conversation summary]:")
        assert len(messages) == 11  # summary + the 10 retained entries

    def test_no_summarisation_below_ten_entries(self, config_factory):
        config_factory(lambda c: setattr(c.memory.session, "summarize_threshold", 1))
        memory = SessionMemory("sess-1")
        for i in range(5):
            memory.add("user", f"a fairly long message number {i}")

        memory.get_messages()
        assert len(memory) == 5
        assert memory._summary == ""


# ---------------------------------------------------------------------------
# CrossSessionMemory
# ---------------------------------------------------------------------------


class TestCrossSessionMemory:
    def test_handoff_context_is_visible_to_the_receiver_only(self, default_config):
        memory = CrossSessionMemory()
        memory.share_context("sess-a", "sess-b", "the API schema is v3")

        received = memory.get_shared_contexts("sess-b")
        assert len(received) == 1
        assert received[0]["from"] == "sess-a"
        assert received[0]["to"] == "sess-b"
        assert received[0]["context"] == "the API schema is v3"
        datetime.fromisoformat(received[0]["timestamp"])

        assert memory.get_shared_contexts("sess-a") == []

    def test_multiple_handoffs_accumulate(self, default_config):
        memory = CrossSessionMemory()
        memory.share_context("sess-a", "sess-c", "finding 1")
        memory.share_context("sess-b", "sess-c", "finding 2")

        contexts = memory.get_shared_contexts("sess-c")
        assert len(contexts) == 2
        assert {c["from"] for c in contexts} == {"sess-a", "sess-b"}

    def test_explicit_key_overwrites_previous_value(self, default_config):
        memory = CrossSessionMemory()
        memory.share_context("sess-a", "sess-b", "v1", key="plan")
        memory.share_context("sess-a", "sess-b", "v2", key="plan")

        contexts = memory.get_shared_contexts("sess-b")
        assert len(contexts) == 1
        assert contexts[0]["context"] == "v2"

    def test_context_is_truncated_to_the_configured_budget(self, config_factory):
        config_factory(lambda c: setattr(c.memory.cross_session, "max_shared_context_tokens", 2))
        memory = CrossSessionMemory()
        memory.share_context("sess-a", "sess-b", "x" * 100)

        # budget is expressed in tokens, stored as ~4 chars per token
        assert memory.get_shared_contexts("sess-b")[0]["context"] == "x" * 8

    def test_context_summary_lists_sources(self, default_config):
        memory = CrossSessionMemory()
        memory.share_context("sess-a", "sess-c", "alpha finding")
        memory.share_context("sess-b", "sess-c", "beta finding")

        summary = memory.get_context_summary("sess-c")
        assert "[From sess-a]: alpha finding" in summary
        assert "[From sess-b]: beta finding" in summary
        assert " | " in summary

    def test_context_summary_keeps_last_five(self, default_config):
        memory = CrossSessionMemory()
        for i in range(8):
            memory.share_context(f"sess-{i}", "sess-x", f"finding {i}")

        summary = memory.get_context_summary("sess-x")
        assert summary.count(" | ") == 4  # 5 fragments
        assert "finding 7" in summary
        assert "finding 0" not in summary

    def test_empty_summary_when_nothing_shared(self, default_config):
        assert CrossSessionMemory().get_context_summary("sess-unknown") == ""

    def test_clear_session_drops_both_directions(self, default_config):
        memory = CrossSessionMemory()
        memory.share_context("sess-a", "sess-b", "outgoing")
        memory.share_context("sess-c", "sess-a", "incoming")
        memory.share_context("sess-c", "sess-b", "unrelated")

        memory.clear_session("sess-a")

        assert memory.get_shared_contexts("sess-a") == []
        assert [c["context"] for c in memory.get_shared_contexts("sess-b")] == ["unrelated"]


# ---------------------------------------------------------------------------
# VectorMemory
# ---------------------------------------------------------------------------


class TestVectorMemory:
    async def test_add_returns_stored_entry(self, default_config, fake_embedder):
        memory = VectorMemory()
        entry = await memory.add("kubernetes deployment guide", fake_embedder("kubernetes deployment guide"), {"doc": 1})

        assert entry.memory_type == "vector"
        assert entry.metadata == {"doc": 1}
        assert entry.embedding == fake_embedder("kubernetes deployment guide")

    async def test_search_on_empty_store(self, default_config, fake_embedder):
        assert await VectorMemory().search(fake_embedder("anything")) == []

    async def test_search_ranks_by_cosine_similarity(self, default_config, fake_embedder):
        memory = VectorMemory()
        documents = [
            "kubernetes pod scheduling and autoscaling",
            "sourdough bread baking temperature",
            "postgres index tuning for analytics",
        ]
        for doc in documents:
            await memory.add(doc, fake_embedder(doc))

        results = await memory.search(fake_embedder("kubernetes pod scheduling"), top_k=3)

        assert len(results) == 3
        assert results[0].content == "kubernetes pod scheduling and autoscaling"

    async def test_search_respects_top_k(self, default_config, fake_embedder):
        memory = VectorMemory()
        for i in range(6):
            await memory.add(f"document {i}", fake_embedder(f"document {i}"))

        assert len(await memory.search(fake_embedder("document 3"), top_k=2)) == 2

    async def test_entries_without_embeddings_are_skipped(self, default_config, fake_embedder):
        memory = VectorMemory()
        await memory.add("with vector", fake_embedder("with vector"))
        memory._entries.append(MemoryEntry(content="no vector", memory_type="vector"))

        results = await memory.search(fake_embedder("with vector"), top_k=10)
        assert [entry.content for entry in results] == ["with vector"]

    def test_cosine_similarity_identical_vectors(self):
        assert VectorMemory._cosine_similarity([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]) == pytest.approx(1.0)

    def test_cosine_similarity_orthogonal_vectors(self):
        assert VectorMemory._cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)

    def test_cosine_similarity_mismatched_dimensions(self):
        assert VectorMemory._cosine_similarity([1.0, 0.0], [1.0]) == 0.0

    def test_cosine_similarity_zero_vector(self):
        assert VectorMemory._cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0


# ---------------------------------------------------------------------------
# MemoryManager
# ---------------------------------------------------------------------------


class TestMemoryManager:
    def test_session_memories_are_created_once_per_session(self, default_config):
        manager = MemoryManager()
        first = manager.get_session_memory("sess-1")
        second = manager.get_session_memory("sess-1")

        assert first is second
        assert manager.get_session_memory("sess-2") is not first

    def test_subsystems_are_exposed(self, default_config):
        manager = MemoryManager()
        assert isinstance(manager.cross_session, CrossSessionMemory)
        assert isinstance(manager.vector, VectorMemory)

    def test_cleanup_session_clears_both_layers(self, default_config):
        manager = MemoryManager()
        manager.get_session_memory("sess-1").add("user", "hi")
        manager.cross_session.share_context("sess-1", "sess-2", "handoff")

        manager.cleanup_session("sess-1")

        assert len(manager.get_session_memory("sess-1")) == 0  # freshly recreated
        assert manager.cross_session.get_shared_contexts("sess-2") == []
