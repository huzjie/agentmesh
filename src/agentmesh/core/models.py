"""
Agent Model — Core domain entities for the AgentMesh platform.

Defines the fundamental data structures for agents, sessions, messages,
workflows, and sandboxes.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class AgentStatus(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"
    TERMINATED = "terminated"


class AgentRole(str, Enum):
    ORCHESTRATOR = "orchestrator"
    WORKER = "worker"
    REVIEWER = "reviewer"
    OBSERVER = "observer"


class MessageType(str, Enum):
    TASK = "task"
    RESULT = "result"
    QUERY = "query"
    RESPONSE = "response"
    NOTIFICATION = "notification"
    HEARTBEAT = "heartbeat"
    HANDOFF = "handoff"
    ERROR = "error"


class MessagePriority(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class WorkflowTopology(str, Enum):
    SEQUENTIAL = "sequential"
    PARALLEL = "parallel"
    DAG = "dag"
    ROUTER = "router"
    SWARM = "swarm"


class WorkflowStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PARTIAL = "partial"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SandboxType(str, Enum):
    DOCKER = "docker"
    PROCESS = "process"
    KUBERNETES = "kubernetes"
    REMOTE = "remote"


class ToolDefinition(BaseModel):
    """Definition of a tool available to agents."""
    name: str
    description: str
    parameters: Dict[str, Any] = Field(default_factory=dict)
    required_permissions: List[str] = Field(default_factory=list)
    timeout: int = 60
    max_retries: int = 1


class AgentConfig(BaseModel):
    """Configuration for an individual agent instance."""
    agent_id: str = Field(default_factory=lambda: f"agent-{uuid.uuid4().hex[:12]}")
    name: str
    role: AgentRole = AgentRole.WORKER
    system_prompt: str = ""
    model: str = ""
    provider: str = "openai"
    temperature: float = 0.7
    max_tokens: int = 4096
    tools: List[ToolDefinition] = Field(default_factory=list)
    memory_enabled: bool = True
    sandbox_type: SandboxType = SandboxType.DOCKER
    permissions: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AgentState(BaseModel):
    """Runtime state of an agent."""
    agent_id: str
    status: AgentStatus = AgentStatus.IDLE
    current_task: Optional[str] = None
    session_id: Optional[str] = None
    started_at: Optional[datetime] = None
    last_heartbeat: Optional[datetime] = None
    tokens_used: int = 0
    tool_calls_count: int = 0
    errors_count: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AgentMessage(BaseModel):
    """A message passed between agents via the message bus."""
    message_id: str = Field(default_factory=lambda: f"msg-{uuid.uuid4().hex[:16]}")
    message_type: MessageType
    priority: MessagePriority = MessagePriority.NORMAL
    sender_id: str
    receiver_id: Optional[str] = None  # None = broadcast
    session_id: Optional[str] = None
    workflow_id: Optional[str] = None
    content: Any
    context_summary: Optional[str] = None
    reply_to: Optional[str] = None
    correlation_id: Optional[str] = None
    ttl: int = 3600
    created_at: datetime = Field(default_factory=datetime.utcnow)
    expires_at: Optional[datetime] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class WorkflowDefinition(BaseModel):
    """Definition of a multi-agent workflow."""
    workflow_id: str = Field(default_factory=lambda: f"wf-{uuid.uuid4().hex[:12]}")
    name: str
    description: str = ""
    topology: WorkflowTopology = WorkflowTopology.SEQUENTIAL
    agents: List[AgentConfig] = Field(default_factory=list)
    edges: List[Dict[str, str]] = Field(default_factory=list)
    conditions: Dict[str, str] = Field(default_factory=dict)
    timeout: int = 3600
    auto_retry: bool = True
    max_retries: int = 3
    metadata: Dict[str, Any] = Field(default_factory=dict)


class WorkflowExecution(BaseModel):
    """Runtime state of a workflow execution."""
    execution_id: str = Field(default_factory=lambda: f"exec-{uuid.uuid4().hex[:12]}")
    workflow_id: str
    status: WorkflowStatus = WorkflowStatus.PENDING
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    current_step: int = 0
    total_steps: int = 0
    results: Dict[str, Any] = Field(default_factory=dict)
    errors: List[str] = Field(default_factory=list)
    agent_states: Dict[str, AgentState] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class SessionInfo(BaseModel):
    """Information about an agent session."""
    session_id: str = Field(default_factory=lambda: f"sess-{uuid.uuid4().hex[:12]}")
    agent_id: str
    workflow_execution_id: Optional[str] = None
    sandbox_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_active: datetime = Field(default_factory=datetime.utcnow)
    message_count: int = 0
    status: AgentStatus = AgentStatus.IDLE
    peers: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)
