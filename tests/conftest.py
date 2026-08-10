"""
AgentMesh Conftest — Shared fixtures for tests.
"""

from __future__ import annotations

import hashlib
import sqlite3
import sys
import types
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

import pytest

from agentmesh.core.config import AgentMeshConfig, get_config, set_config
from agentmesh.core.models import (
    AgentConfig,
    AgentMessage,
    MessageType,
    SessionInfo,
)
from agentmesh.message_bus import MessageBus
from agentmesh.orchestrator import WorkflowOrchestrator
from agentmesh.providers import BaseProvider, LLMResponse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"


@pytest.fixture
def anyio_backend():
    return "asyncio"


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------


@pytest.fixture
def config_factory():
    """
    Build an ``AgentMeshConfig`` from defaults, install it as the global
    singleton and restore the previous one on teardown.

    Most AgentMesh components read ``get_config()`` in ``__init__``, so the
    config must be installed *before* the component is constructed.

    Usage::

        def test_x(config_factory):
            cfg = config_factory(lambda c: c.security.rate_limit.__setattr__("requests_per_minute", 2))
    """
    previous = get_config()

    def _build(mutate=None) -> AgentMeshConfig:
        cfg = AgentMeshConfig()
        if mutate is not None:
            mutate(cfg)
        set_config(cfg)
        return cfg

    yield _build
    set_config(previous)


@pytest.fixture
def default_config(config_factory) -> AgentMeshConfig:
    """A pristine, file-independent config installed as the global singleton."""
    return config_factory()


# --------------------------------------------------------------------------
# Message bus / orchestrator
# --------------------------------------------------------------------------


@pytest.fixture
async def memory_bus() -> AsyncIterator[MessageBus]:
    """A started in-memory message bus, stopped on teardown."""
    bus = MessageBus(backend="memory")
    await bus.start()
    try:
        yield bus
    finally:
        await bus.stop()


@pytest.fixture
async def orchestrator(memory_bus, default_config) -> WorkflowOrchestrator:
    """A ``WorkflowOrchestrator`` bound to the in-memory bus."""
    return WorkflowOrchestrator(memory_bus)


@pytest.fixture
def stub_agent_inbox():
    """
    Register a bus session that a workflow agent can be reached on and
    pre-load its inbox with canned result messages.

    Why the session id equals the agent id: ``WorkflowOrchestrator`` addresses
    workers by ``agent_id`` (``MessageBus.send(receiver_id=agent_id)`` /
    ``MessageBus.receive(agent_id)``) while ``MessageBus`` keys its queues by
    ``session_id``. Registering the session under the agent id is what makes
    orchestrator traffic actually reach a queue. See the notes in
    ``tests/unit/test_orchestrator.py``.

    Canned results are queued *before* the orchestrator dispatches its task,
    so the orchestrator's ``receive()`` picks them up in FIFO order.
    """

    async def _register(bus: MessageBus, agent: AgentConfig, *results: Any) -> SessionInfo:
        session = SessionInfo(session_id=agent.agent_id, agent_id=agent.agent_id)
        await bus.register_session(session)
        for result in results:
            await bus.send(
                AgentMessage(
                    message_type=MessageType.RESULT,
                    sender_id=agent.agent_id,
                    receiver_id=agent.agent_id,
                    content=result,
                )
            )
        return session

    return _register


@pytest.fixture
def send_spy():
    """Record every ``AgentMessage`` passed to ``MessageBus.send``."""

    def _install(bus: MessageBus) -> List[AgentMessage]:
        recorded: List[AgentMessage] = []
        original = bus.send

        async def _spy(message: AgentMessage) -> str:
            recorded.append(message)
            return await original(message)

        bus.send = _spy  # type: ignore[method-assign]
        return recorded

    return _install


# --------------------------------------------------------------------------
# Providers
# --------------------------------------------------------------------------


class MockProvider(BaseProvider):
    """
    Offline provider returning canned completions.

    Records every ``chat``/``chat_stream`` invocation so tests can assert on
    the arguments the registry forwarded.
    """

    def __init__(
        self,
        name: str = "mock",
        canned: str = "canned completion",
        default_model: str = "mock-model-1",
    ):
        super().__init__(name=name, api_base="http://mock.invalid/v1", api_key="mock-key", default_model=default_model)
        self.canned = canned
        self.calls: List[Dict[str, Any]] = []

    async def chat(
        self,
        messages: List[Dict[str, str]],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        tools: Optional[List[Dict]] = None,
        **kwargs: Any,
    ) -> LLMResponse:
        self.calls.append(
            {
                "messages": messages,
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "tools": tools,
            }
        )
        return LLMResponse(
            content=self.canned,
            model=model or self.default_model,
            provider=self.name,
            usage={"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            finish_reason="stop",
            raw={"mock": True},
        )

    async def chat_stream(
        self,
        messages: List[Dict[str, str]],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        self.calls.append({"messages": messages, "model": model, "stream": True})
        for chunk in self.canned.split(" "):
            yield chunk + " "


@pytest.fixture
def mock_provider() -> MockProvider:
    return MockProvider()


# --------------------------------------------------------------------------
# Memory helpers
# --------------------------------------------------------------------------


@pytest.fixture
def fake_embedder():
    """
    Deterministic, dependency-free embedder.

    Produces a small bag-of-characters vector so that texts sharing tokens end
    up close together under cosine similarity.
    """
    dim = 16

    def _embed(text: str) -> List[float]:
        vector = [0.0] * dim
        for token in text.lower().split():
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            vector[digest[0] % dim] += 1.0
        if not any(vector):
            vector[0] = 1.0
        return vector

    return _embed


# --------------------------------------------------------------------------
# Persistence
# --------------------------------------------------------------------------


@pytest.fixture
def temp_sqlite(tmp_path) -> sqlite3.Connection:
    """A throwaway sqlite database with an ``agent_messages`` table."""
    db_path = tmp_path / "agentmesh-test.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE agent_messages (
            message_id TEXT PRIMARY KEY,
            session_id TEXT,
            payload    TEXT NOT NULL
        )
        """
    )
    conn.commit()
    try:
        yield conn
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Fake third-party modules
# --------------------------------------------------------------------------


@pytest.fixture
def fake_module():
    """
    Install a synthetic module (and its parents) into ``sys.modules`` for the
    duration of a test, restoring whatever was there before.
    """
    installed: List[str] = []
    saved: Dict[str, Any] = {}

    def _install(name: str, module: types.ModuleType) -> types.ModuleType:
        saved[name] = sys.modules.get(name)
        installed.append(name)
        sys.modules[name] = module
        return module

    yield _install

    for name in reversed(installed):
        original = saved[name]
        if original is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = original


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------


@pytest.fixture
def api_client():
    """A ``TestClient`` with the FastAPI lifespan executed (bus + orchestrator up)."""
    from fastapi.testclient import TestClient

    from agentmesh.api import app

    with TestClient(app) as client:
        yield client


# --------------------------------------------------------------------------
# Auth helpers
# --------------------------------------------------------------------------


@pytest.fixture
def registered_api_key():
    """
    Register an API key with the process-wide ``AuthManager`` and return it.

    The returned key can be sent as the ``X-API-Key`` header to exercise the
    real authentication + RBAC paths in the API tests::

        def test_403(client, registered_api_key):
            viewer_key = registered_api_key("viewer")
            client.post("/api/v1/agents", json=..., headers={"X-API-Key": viewer_key})
    """

    def _register(role: str = "viewer", key_id: str = "") -> str:
        import hashlib
        import uuid

        from agentmesh.security import get_auth_manager

        key = f"{role}-key-{uuid.uuid4().hex[:12]}"
        key_id = key_id or f"k-{uuid.uuid4().hex[:8]}"
        get_auth_manager().register_api_key(
            key_id,
            hashlib.sha256(key.encode("utf-8")).hexdigest(),
            role=role,
        )
        return key

    return _register


# --------------------------------------------------------------------------
# Fake Docker SDK
# --------------------------------------------------------------------------


@pytest.fixture
def fake_docker(fake_module):
    """
    Install a fake ``docker`` SDK module and yield a configurable fake client.

    ``DockerSandbox`` imports ``docker`` and calls ``docker.from_env()`` at
    runtime, so this lets the tests drive the *real* ``DockerSandbox`` code
    paths (start / execute / write_file / resource limits / stop) without a
    Docker daemon. Each test can mutate ``fake_docker.containers`` to control
    the container behaviour (e.g. simulate an OOM-killed exec result).
    """
    import types

    class FakeExecResult:
        def __init__(self, exit_code: int = 0, output=None):
            self.exit_code = exit_code
            self.output = output if output is not None else (b"fake stdout\n", b"")

    class FakeContainer:
        def __init__(self, container_id: str = "fake-container-id-1234", exec_result=None):
            self.id = container_id
            self.exec_result = exec_result or FakeExecResult()
            self.run_kwargs: Dict[str, Any] = {}
            self.stopped = False

        def exec_run(self, command, **kwargs):  # noqa: ARG002 - signature mirrors docker SDK
            return self.exec_result

        def stop(self, timeout: Optional[int] = None):  # noqa: ARG002
            self.stopped = True

        def logs(self, tail: int = 200):  # noqa: ARG002
            return b"fake container log line\n"

        def stats(self, stream: bool = False):  # noqa: ARG002
            return {
                "memory_stats": {"usage": 2097152, "limit": 536870912},
                "cpu_stats": {"cpu_usage": {"total_usage": 1000}, "online_cpus": 2},
            }

        def put_archive(self, dest: str, data: bytes):  # noqa: ARG002
            return True

    class FakeContainers:
        def __init__(self):
            self._by_id: Dict[str, FakeContainer] = {}
            self.run_calls: List[tuple] = []

        def run(self, image: str, **kwargs):
            container = FakeContainer()
            container.run_kwargs = kwargs
            self._by_id[container.id] = container
            self.run_calls.append((image, kwargs))
            return container

        def get(self, container_id: str):
            return self._by_id.get(container_id)

    class FakeClient:
        def __init__(self):
            self.containers = FakeContainers()
            self.ping_calls = 0

        def ping(self) -> None:
            self.ping_calls += 1

    client = FakeClient()
    module = types.ModuleType("docker")
    module.from_env = lambda: client
    fake_module("docker", module)
    return client
