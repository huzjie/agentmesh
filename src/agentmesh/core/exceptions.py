"""
Agent Exceptions — Custom exception hierarchy for AgentMesh.
"""

from __future__ import annotations

from typing import Any, Dict, Optional


class AgentMeshError(Exception):
    """Base exception for all AgentMesh errors."""
    def __init__(self, message: str, *, code: str = "INTERNAL_ERROR", details: Optional[Dict[str, Any]] = None):
        self.message = message
        self.code = code
        self.details = details or {}
        super().__init__(message)


class ConfigurationError(AgentMeshError):
    """Configuration-related errors."""
    def __init__(self, message: str, **kwargs: Any):
        super().__init__(message, code="CONFIGURATION_ERROR", **kwargs)


class AgentNotFoundError(AgentMeshError):
    """Agent not found."""
    def __init__(self, agent_id: str, **kwargs: Any):
        super().__init__(f"Agent not found: {agent_id}", code="AGENT_NOT_FOUND", **kwargs)


class AgentTimeoutError(AgentMeshError):
    """Agent execution timeout."""
    def __init__(self, agent_id: str, timeout: int, **kwargs: Any):
        super().__init__(
            f"Agent {agent_id} timed out after {timeout}s",
            code="AGENT_TIMEOUT",
            **kwargs
        )


class WorkflowError(AgentMeshError):
    """Workflow execution error."""
    def __init__(self, message: str, workflow_id: str = "", **kwargs: Any):
        details = kwargs.pop("details", {})
        details["workflow_id"] = workflow_id
        super().__init__(message, code="WORKFLOW_ERROR", details=details, **kwargs)


class SandboxError(AgentMeshError):
    """Sandbox execution error."""
    def __init__(self, message: str, sandbox_id: str = "", **kwargs: Any):
        details = kwargs.pop("details", {})
        details["sandbox_id"] = sandbox_id
        super().__init__(message, code="SANDBOX_ERROR", details=details, **kwargs)


class MessageBusError(AgentMeshError):
    """Message bus error."""
    def __init__(self, message: str, **kwargs: Any):
        super().__init__(message, code="MESSAGE_BUS_ERROR", **kwargs)


class ProviderError(AgentMeshError):
    """LLM provider error."""
    def __init__(self, message: str, provider: str = "", **kwargs: Any):
        details = kwargs.pop("details", {})
        details["provider"] = provider
        super().__init__(message, code="PROVIDER_ERROR", details=details, **kwargs)


class AuthenticationError(AgentMeshError):
    """Authentication error."""
    def __init__(self, message: str = "Authentication failed", **kwargs: Any):
        super().__init__(message, code="AUTHENTICATION_ERROR", **kwargs)


class AuthorizationError(AgentMeshError):
    """Authorization error."""
    def __init__(self, message: str = "Permission denied", **kwargs: Any):
        super().__init__(message, code="AUTHORIZATION_ERROR", **kwargs)


class RateLimitError(AgentMeshError):
    """Rate limit exceeded."""
    def __init__(self, message: str = "Rate limit exceeded", retry_after: int = 60, **kwargs: Any):
        details = kwargs.pop("details", {})
        details["retry_after"] = retry_after
        super().__init__(message, code="RATE_LIMIT_ERROR", details=details, **kwargs)


class ValidationError(AgentMeshError):
    """Validation error."""
    def __init__(self, message: str, **kwargs: Any):
        super().__init__(message, code="VALIDATION_ERROR", **kwargs)


class ToolExecutionError(AgentMeshError):
    """Tool execution error."""
    def __init__(self, message: str, tool_name: str = "", **kwargs: Any):
        details = kwargs.pop("details", {})
        details["tool_name"] = tool_name
        super().__init__(message, code="TOOL_EXECUTION_ERROR", details=details, **kwargs)
