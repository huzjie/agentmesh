"""
AgentMesh Python SDK — official async client for the AgentMesh API.

Quick start::

    import asyncio
    from agentmesh_sdk import AgentBuilder, AgentMeshClient, WorkflowBuilder

    async def main() -> None:
        async with AgentMeshClient("http://localhost:8000", api_key="dev-key") as client:
            planner = await client.create_agent(
                AgentBuilder("Planner")
                .provider("openai", model="gpt-5.6-luna")
                .prompt("Break the task into steps.")
                .build()
            )
            writer = await client.create_agent(
                AgentBuilder("Writer").provider("anthropic", model="claude-sonnet-5").build()
            )

            workflow = (
                WorkflowBuilder("Research pipeline")
                .describe("Summarise the state of multi-agent orchestration")
                .chain(planner, writer)
                .build()
            )

            run = await client.run_workflow(workflow)
            print(run.status, run.results)

    asyncio.run(main())

Every method maps 1:1 onto a route of ``agentmesh.api``; see
:mod:`agentmesh_sdk.client` for the endpoint table.
"""

from __future__ import annotations

from .agent import (
    Agent,
    AgentBuilder,
    AgentRole,
    AgentStatus,
    AgentSummary,
    SandboxType,
    ToolSpec,
)
from .client import AgentMeshClient, main
from .config import DEFAULT_BASE_URL, ClientConfig, load_config
from .exceptions import (
    AgentMeshAPIError,
    AgentMeshError,
    AuthenticationError,
    AuthorizationError,
    ConfigurationError,
    ConnectionError,
    NotFoundError,
    RateLimitError,
    ServerError,
    ServiceUnavailableError,
    TimeoutError,
    ToolExecutionError,
    ValidationError,
    WorkflowError,
)
from .message import (
    Message,
    MessagePriority,
    MessageThread,
    MessageType,
    StreamedMessage,
)
from .workflow import (
    ExecutionSummary,
    Workflow,
    WorkflowBuilder,
    WorkflowRunResult,
    WorkflowStatus,
    WorkflowTopology,
)

__version__ = "1.0.0"

#: Alias kept for symmetry with the TypeScript SDK's ``Client`` export.
Client = AgentMeshClient

__all__ = [
    "__version__",
    # client
    "AgentMeshClient",
    "Client",
    "main",
    # config
    "ClientConfig",
    "load_config",
    "DEFAULT_BASE_URL",
    # agent
    "Agent",
    "AgentBuilder",
    "AgentSummary",
    "AgentRole",
    "AgentStatus",
    "SandboxType",
    "ToolSpec",
    # workflow
    "Workflow",
    "WorkflowBuilder",
    "WorkflowRunResult",
    "WorkflowStatus",
    "WorkflowTopology",
    "ExecutionSummary",
    # message
    "Message",
    "MessageThread",
    "MessageType",
    "MessagePriority",
    "StreamedMessage",
    # exceptions
    "AgentMeshError",
    "AgentMeshAPIError",
    "AuthenticationError",
    "AuthorizationError",
    "NotFoundError",
    "ValidationError",
    "RateLimitError",
    "ServerError",
    "ServiceUnavailableError",
    "ConnectionError",
    "TimeoutError",
    "ConfigurationError",
    "WorkflowError",
    "ToolExecutionError",
]
