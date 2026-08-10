"""
Agent models and builder.

The :class:`Agent` model mirrors ``agentmesh.core.models.AgentConfig`` field for
field, so ``agent.to_payload()`` can be POSTed straight to ``/api/v1/agents``.
"""

from __future__ import annotations

import uuid
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field

from .exceptions import ValidationError

__all__ = [
    "AgentRole",
    "AgentStatus",
    "SandboxType",
    "ToolSpec",
    "Agent",
    "AgentSummary",
    "AgentBuilder",
]


class AgentRole(str, Enum):
    """Mirrors ``agentmesh.core.models.AgentRole``."""

    ORCHESTRATOR = "orchestrator"
    WORKER = "worker"
    REVIEWER = "reviewer"
    OBSERVER = "observer"


class AgentStatus(str, Enum):
    """Mirrors ``agentmesh.core.models.AgentStatus``."""

    IDLE = "idle"
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"
    TERMINATED = "terminated"


class SandboxType(str, Enum):
    """Mirrors ``agentmesh.core.models.SandboxType``."""

    DOCKER = "docker"
    PROCESS = "process"
    KUBERNETES = "kubernetes"
    REMOTE = "remote"


class ToolSpec(BaseModel):
    """Mirrors ``agentmesh.core.models.ToolDefinition``."""

    model_config = ConfigDict(extra="ignore")

    name: str
    description: str = ""
    parameters: Dict[str, Any] = Field(default_factory=dict)
    required_permissions: List[str] = Field(default_factory=list)
    timeout: int = 60
    max_retries: int = 1


def _new_agent_id() -> str:
    return f"agent-{uuid.uuid4().hex[:12]}"


class Agent(BaseModel):
    """
    An agent definition.

    Field names match the server's ``AgentConfig`` payload exactly:
    ``agent_id, name, role, system_prompt, model, provider, temperature,
    max_tokens, tools, memory_enabled, sandbox_type, permissions, metadata``.
    """

    model_config = ConfigDict(extra="ignore", use_enum_values=False)

    agent_id: str = Field(default_factory=_new_agent_id)
    name: str
    role: AgentRole = AgentRole.WORKER
    system_prompt: str = ""
    model: str = ""
    provider: str = "openai"
    temperature: float = 0.7
    max_tokens: int = 4096
    tools: List[ToolSpec] = Field(default_factory=list)
    memory_enabled: bool = True
    sandbox_type: SandboxType = SandboxType.DOCKER
    permissions: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def to_payload(self) -> Dict[str, Any]:
        """JSON body accepted by ``POST /api/v1/agents``."""
        return self.model_dump(mode="json")

    @classmethod
    def from_api(cls, data: Mapping[str, Any]) -> "Agent":
        """Parse ``GET /api/v1/agents/{agent_id}`` (a full AgentConfig dump)."""
        return cls.model_validate(dict(data))

    def with_tool(self, tool: ToolSpec) -> "Agent":
        """Return a copy with an extra tool attached."""
        return self.model_copy(update={"tools": [*self.tools, tool]})

    def __str__(self) -> str:
        return f"Agent({self.name}, id={self.agent_id}, role={self.role.value}, provider={self.provider})"


class AgentSummary(BaseModel):
    """One entry of the ``GET /api/v1/agents`` list response."""

    model_config = ConfigDict(extra="ignore")

    agent_id: str
    name: str
    role: str = AgentRole.WORKER.value
    #: The server returns ``model or provider`` here — never empty in practice.
    model: str = ""
    status: str = "registered"

    def __str__(self) -> str:
        return f"{self.agent_id}  {self.name:<20} role={self.role:<12} model={self.model}"


class AgentBuilder:
    """
    Fluent builder for :class:`Agent`.

    >>> agent = (
    ...     AgentBuilder("Researcher")
    ...     .role(AgentRole.WORKER)
    ...     .provider("openai", model="gpt-5.6-luna")
    ...     .prompt("You research topics and return structured findings.")
    ...     .sampling(temperature=0.3, max_tokens=2048)
    ...     .tool("web_fetch", "Fetch a URL")
    ...     .permission("tool:execute")
    ...     .build()
    ... )
    >>> agent.name
    'Researcher'
    """

    def __init__(self, name: str = "", agent_id: Optional[str] = None) -> None:
        self._name = name
        self._agent_id = agent_id or _new_agent_id()
        self._role: AgentRole = AgentRole.WORKER
        self._system_prompt = ""
        self._model = ""
        self._provider = "openai"
        self._temperature = 0.7
        self._max_tokens = 4096
        self._tools: List[ToolSpec] = []
        self._memory_enabled = True
        self._sandbox_type: SandboxType = SandboxType.DOCKER
        self._permissions: List[str] = []
        self._metadata: Dict[str, Any] = {}

    def name(self, name: str) -> "AgentBuilder":
        self._name = name
        return self

    def agent_id(self, agent_id: str) -> "AgentBuilder":
        self._agent_id = agent_id
        return self

    def role(self, role: AgentRole | str) -> "AgentBuilder":
        self._role = AgentRole(role) if not isinstance(role, AgentRole) else role
        return self

    def provider(self, provider: str, model: str = "") -> "AgentBuilder":
        self._provider = provider
        if model:
            self._model = model
        return self

    def model(self, model: str) -> "AgentBuilder":
        self._model = model
        return self

    def prompt(self, system_prompt: str) -> "AgentBuilder":
        self._system_prompt = system_prompt
        return self

    def sampling(self, temperature: Optional[float] = None, max_tokens: Optional[int] = None) -> "AgentBuilder":
        if temperature is not None:
            if not 0.0 <= temperature <= 2.0:
                raise ValidationError(f"temperature must be between 0.0 and 2.0, got {temperature}")
            self._temperature = temperature
        if max_tokens is not None:
            if max_tokens <= 0:
                raise ValidationError(f"max_tokens must be > 0, got {max_tokens}")
            self._max_tokens = max_tokens
        return self

    def tool(
        self,
        name: str,
        description: str = "",
        parameters: Optional[Dict[str, Any]] = None,
        *,
        timeout: int = 60,
        max_retries: int = 1,
        required_permissions: Optional[Sequence[str]] = None,
    ) -> "AgentBuilder":
        self._tools.append(
            ToolSpec(
                name=name,
                description=description,
                parameters=parameters or {},
                timeout=timeout,
                max_retries=max_retries,
                required_permissions=list(required_permissions or []),
            )
        )
        return self

    def tools(self, tools: Sequence[ToolSpec]) -> "AgentBuilder":
        self._tools.extend(tools)
        return self

    def memory(self, enabled: bool = True) -> "AgentBuilder":
        self._memory_enabled = enabled
        return self

    def sandbox(self, sandbox_type: SandboxType | str) -> "AgentBuilder":
        self._sandbox_type = (
            SandboxType(sandbox_type) if not isinstance(sandbox_type, SandboxType) else sandbox_type
        )
        return self

    def permission(self, *permissions: str) -> "AgentBuilder":
        self._permissions.extend(permissions)
        return self

    def meta(self, **metadata: Any) -> "AgentBuilder":
        self._metadata.update(metadata)
        return self

    def build(self) -> Agent:
        if not self._name:
            raise ValidationError("Agent name is required - call .name(...) first")
        return Agent(
            agent_id=self._agent_id,
            name=self._name,
            role=self._role,
            system_prompt=self._system_prompt,
            model=self._model,
            provider=self._provider,
            temperature=self._temperature,
            max_tokens=self._max_tokens,
            tools=list(self._tools),
            memory_enabled=self._memory_enabled,
            sandbox_type=self._sandbox_type,
            permissions=list(self._permissions),
            metadata=dict(self._metadata),
        )
