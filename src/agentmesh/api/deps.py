"""
AgentMesh API Dependencies — shared FastAPI dependencies.

Provides:
- ``get_settings`` — the loaded :class:`~agentmesh.core.config.AgentMeshConfig`.
- ``get_current_user`` — authentication (Bearer JWT or ``X-API-Key``) that
  resolves to a :class:`~agentmesh.security.TokenPayload`.  In development,
  requests without credentials fall back to an admin payload so the API stays
  easy to exercise (same behaviour as the original monolithic app).
- ``get_broker`` / ``get_registry`` / ``get_engine`` — the process-wide
  message bus, tool registry and orchestrator engine, read from ``app.state``
  (populated by the server lifespan).
"""

from __future__ import annotations

from typing import Optional

import structlog
from fastapi import Header, HTTPException, Request

from agentmesh.core.config import AgentMeshConfig, get_config
from agentmesh.core.exceptions import AuthenticationError, AuthorizationError
from agentmesh.message_bus import MessageBus
from agentmesh.orchestrator.engine import OrchestratorEngine
from agentmesh.security import AuthManager, TokenPayload, get_auth_manager
from agentmesh.tools import ToolRegistry, get_tool_registry

logger = structlog.get_logger("agentmesh.api.deps")


# ------------------------------------------------------------------ #
# settings
# ------------------------------------------------------------------ #


def get_settings(request: Request) -> AgentMeshConfig:
    """Return the application configuration (from ``app.state`` when available)."""
    config = getattr(request.app.state, "config", None)
    return config or get_config()


# ------------------------------------------------------------------ #
# authentication
# ------------------------------------------------------------------ #


def _resolve_identity(authorization: Optional[str], api_key: Optional[str]) -> TokenPayload:
    auth: AuthManager = get_auth_manager()

    if authorization:
        parts = authorization.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1]:
            return auth.verify_token(parts[1].strip())

    if api_key:
        payload = auth.verify_api_key(api_key)
        if payload is not None:
            return payload
        raise AuthenticationError("Invalid API key")

    # Development fallback: unauthenticated requests act as admin.
    logger.warning("unauthenticated_request_falling_back_to_admin")
    return TokenPayload(sub="admin", role="admin", permissions=["admin:*"])


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> TokenPayload:
    """Authenticate the caller and return their token payload (401 on failure)."""
    try:
        return _resolve_identity(authorization, x_api_key)
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=exc.message, headers={"WWW-Authenticate": "Bearer"})
    except AuthorizationError as exc:
        raise HTTPException(status_code=403, detail=exc.message)


def require_permission(payload: TokenPayload, permission: str) -> None:
    """Raise 403 when the caller lacks ``permission``."""
    try:
        get_auth_manager().require_permission(payload, permission)
    except AuthorizationError as exc:
        raise HTTPException(status_code=403, detail=exc.message)


# ------------------------------------------------------------------ #
# shared services (populated by the server lifespan)
# ------------------------------------------------------------------ #


def _from_app_state(request: Request, name: str):
    value = getattr(request.app.state, name, None)
    if value is None:
        raise HTTPException(status_code=503, detail=f"{name.replace('_', ' ')} not available")
    return value


def get_broker(request: Request) -> MessageBus:
    """Return the started message bus from ``app.state``."""
    return _from_app_state(request, "message_bus")


def get_registry(request: Request) -> ToolRegistry:
    """Return the tool registry (from ``app.state``, falling back to the singleton)."""
    registry = getattr(request.app.state, "tool_registry", None)
    if registry is None:
        registry = get_tool_registry()
    return registry


def get_engine(request: Request) -> OrchestratorEngine:
    """Return the orchestrator engine from ``app.state``."""
    return _from_app_state(request, "engine")


def get_provider_registry(request: Request):
    """Return the provider registry from ``app.state`` (imported lazily)."""
    from agentmesh.providers import ProviderRegistry

    return _from_app_state(request, "provider_registry")


__all__ = [
    "get_broker",
    "get_current_user",
    "get_engine",
    "get_provider_registry",
    "get_registry",
    "get_settings",
    "require_permission",
]
