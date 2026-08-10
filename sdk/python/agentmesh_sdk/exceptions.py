"""
AgentMesh SDK exception hierarchy.

Mirrors the server-side error contract defined in
``agentmesh.core.exceptions`` / ``agentmesh.api``:

* ``AgentMeshError`` handler returns HTTP 400 with
  ``{"error": <code>, "message": <msg>, "details": {...}}``
* ``fastapi.HTTPException`` returns ``{"detail": <msg>}``
* ``RequestValidationError`` returns ``{"detail": [ {...}, ... ]}``
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

__all__ = [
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
    "raise_for_response",
]


class AgentMeshError(Exception):
    """Base exception for every error raised by the AgentMesh SDK."""

    default_code = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.message = message
        self.code = code or self.default_code
        self.details: Dict[str, Any] = dict(details or {})
        super().__init__(message)

    def __str__(self) -> str:
        if self.details:
            return f"[{self.code}] {self.message} | details={self.details}"
        return f"[{self.code}] {self.message}"

    def to_dict(self) -> Dict[str, Any]:
        return {"error": self.code, "message": self.message, "details": self.details}


class AgentMeshAPIError(AgentMeshError):
    """Raised when the API returns a non-2xx HTTP status."""

    default_code = "API_ERROR"

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        method: str = "",
        url: str = "",
        body: Any = None,
    ) -> None:
        super().__init__(message, code=code, details=details)
        self.status_code = status_code
        self.method = method
        self.url = url
        self.body = body

    def __str__(self) -> str:
        location = f" ({self.method} {self.url})" if self.url else ""
        return f"[{self.code}] HTTP {self.status_code}{location}: {self.message}"


class AuthenticationError(AgentMeshAPIError):
    """HTTP 401 — missing or invalid credentials."""

    default_code = "AUTHENTICATION_ERROR"


class AuthorizationError(AgentMeshAPIError):
    """HTTP 403 — the caller lacks the required permission."""

    default_code = "AUTHORIZATION_ERROR"


class NotFoundError(AgentMeshAPIError):
    """HTTP 404 — agent / execution / tool does not exist."""

    default_code = "NOT_FOUND"


class ValidationError(AgentMeshAPIError):
    """
    Invalid payload.

    Raised both for HTTP 400/422 responses and for client-side validation
    performed by the builders, in which case ``status_code`` stays ``0``.
    """

    default_code = "VALIDATION_ERROR"

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 0,
        code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        method: str = "",
        url: str = "",
        body: Any = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            code=code,
            details=details,
            method=method,
            url=url,
            body=body,
        )

    def __str__(self) -> str:
        if self.status_code == 0:
            return f"[{self.code}] {self.message}"
        return super().__str__()


class RateLimitError(AgentMeshAPIError):
    """HTTP 429 — rate limit exceeded."""

    default_code = "RATE_LIMIT_ERROR"

    @property
    def retry_after(self) -> int:
        value = self.details.get("retry_after", 60)
        try:
            return int(value)
        except (TypeError, ValueError):
            return 60


class ServerError(AgentMeshAPIError):
    """HTTP 5xx — the server failed to process the request."""

    default_code = "SERVER_ERROR"


class ServiceUnavailableError(ServerError):
    """HTTP 503 — orchestrator / message bus not initialised yet."""

    default_code = "SERVICE_UNAVAILABLE"


class ConnectionError(AgentMeshError):  # noqa: A001 - deliberate SDK-level shadow
    """The API server could not be reached."""

    default_code = "CONNECTION_ERROR"


class TimeoutError(AgentMeshError):  # noqa: A001 - deliberate SDK-level shadow
    """The request exceeded the configured timeout."""

    default_code = "TIMEOUT_ERROR"


class ConfigurationError(AgentMeshError):
    """The SDK was configured with invalid or missing values."""

    default_code = "CONFIGURATION_ERROR"


class WorkflowError(AgentMeshError):
    """A workflow execution finished in a failed state."""

    default_code = "WORKFLOW_ERROR"

    def __init__(
        self,
        message: str,
        *,
        workflow_id: str = "",
        execution_id: str = "",
        errors: Optional[list] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        merged: Dict[str, Any] = dict(details or {})
        merged.update(
            {"workflow_id": workflow_id, "execution_id": execution_id, "errors": errors or []}
        )
        super().__init__(message, details=merged)
        self.workflow_id = workflow_id
        self.execution_id = execution_id
        self.errors = errors or []


class ToolExecutionError(AgentMeshError):
    """A tool invocation failed on the server."""

    default_code = "TOOL_EXECUTION_ERROR"

    def __init__(self, message: str, *, tool_name: str = "", details: Optional[Dict[str, Any]] = None) -> None:
        merged: Dict[str, Any] = dict(details or {})
        merged["tool_name"] = tool_name
        super().__init__(message, details=merged)
        self.tool_name = tool_name


_STATUS_MAP = {
    400: ValidationError,
    401: AuthenticationError,
    403: AuthorizationError,
    404: NotFoundError,
    422: ValidationError,
    429: RateLimitError,
    503: ServiceUnavailableError,
}


def _decode_payload(payload: Any) -> tuple[str, Optional[str], Dict[str, Any]]:
    """Extract (message, code, details) from an API error payload."""
    if isinstance(payload, Mapping):
        # AgentMeshError handler shape: {"error", "message", "details"}
        if "message" in payload or "error" in payload:
            message = str(payload.get("message") or payload.get("error") or "Request failed")
            code = payload.get("error") if isinstance(payload.get("error"), str) else None
            details = payload.get("details")
            return message, code, dict(details) if isinstance(details, Mapping) else {}

        # HTTPException shape: {"detail": "..."} or {"detail": [ ... ]}
        detail = payload.get("detail")
        if isinstance(detail, str):
            return detail, None, {}
        if detail is not None:
            return "Request validation failed", None, {"detail": detail}

    if isinstance(payload, str) and payload.strip():
        return payload.strip()[:500], None, {}

    return "Request failed", None, {}


def raise_for_response(
    status_code: int,
    payload: Any,
    *,
    method: str = "",
    url: str = "",
) -> None:
    """Raise the most specific :class:`AgentMeshAPIError` for an HTTP response."""
    if 200 <= status_code < 300:
        return

    message, code, details = _decode_payload(payload)
    exc_cls = _STATUS_MAP.get(status_code)
    if exc_cls is None:
        exc_cls = ServerError if status_code >= 500 else AgentMeshAPIError

    raise exc_cls(
        message,
        status_code=status_code,
        code=code,
        details=details,
        method=method,
        url=url,
        body=payload,
    )
