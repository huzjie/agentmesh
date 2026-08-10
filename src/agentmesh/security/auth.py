"""
AgentMesh Authentication — JWT tokens, API keys and RBAC.

Hosts :class:`AuthManager` (JWT issue/verify, API-key auth), the
:class:`Permission` constants, :class:`Role` permission tables and the
:class:`TokenPayload` model.  ``Permission`` / ``Role`` / ``TokenPayload`` and
``AuthManager`` are re-exported from :mod:`agentmesh.security` so the public
API is unchanged.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

import jwt
import structlog
from pydantic import BaseModel

from agentmesh.core.config import get_config
from agentmesh.core.exceptions import AuthenticationError, AuthorizationError

logger = structlog.get_logger("agentmesh.security.auth")


class Permission(str):
    """Permission constants used for RBAC checks."""

    AGENT_CREATE = "agent:create"
    AGENT_READ = "agent:read"
    AGENT_UPDATE = "agent:update"
    AGENT_DELETE = "agent:delete"
    WORKFLOW_CREATE = "workflow:create"
    WORKFLOW_READ = "workflow:read"
    WORKFLOW_EXECUTE = "workflow:execute"
    WORKFLOW_DELETE = "workflow:delete"
    MESSAGE_SEND = "message:send"
    MESSAGE_READ = "message:read"
    TOOL_EXECUTE = "tool:execute"
    SANDBOX_CREATE = "sandbox:create"
    ADMIN = "admin:*"


class Role:
    """Predefined roles with their permission sets."""

    ADMIN_PERMISSIONS: Set[str] = {
        Permission.AGENT_CREATE, Permission.AGENT_READ, Permission.AGENT_UPDATE, Permission.AGENT_DELETE,
        Permission.WORKFLOW_CREATE, Permission.WORKFLOW_READ, Permission.WORKFLOW_EXECUTE, Permission.WORKFLOW_DELETE,
        Permission.MESSAGE_SEND, Permission.MESSAGE_READ,
        Permission.TOOL_EXECUTE, Permission.SANDBOX_CREATE,
        Permission.ADMIN,
    }

    OPERATOR_PERMISSIONS: Set[str] = {
        Permission.AGENT_CREATE, Permission.AGENT_READ, Permission.AGENT_UPDATE,
        Permission.WORKFLOW_CREATE, Permission.WORKFLOW_READ, Permission.WORKFLOW_EXECUTE,
        Permission.MESSAGE_SEND, Permission.MESSAGE_READ,
        Permission.TOOL_EXECUTE, Permission.SANDBOX_CREATE,
    }

    VIEWER_PERMISSIONS: Set[str] = {
        Permission.AGENT_READ,
        Permission.WORKFLOW_READ,
        Permission.MESSAGE_READ,
    }

    AGENT_PERMISSIONS: Set[str] = {
        Permission.MESSAGE_SEND, Permission.MESSAGE_READ,
        Permission.TOOL_EXECUTE,
    }

    @classmethod
    def get_permissions(cls, role: str) -> Set[str]:
        roles = {
            "admin": cls.ADMIN_PERMISSIONS,
            "operator": cls.OPERATOR_PERMISSIONS,
            "viewer": cls.VIEWER_PERMISSIONS,
            "agent": cls.AGENT_PERMISSIONS,
        }
        return roles.get(role, set())


class TokenPayload(BaseModel):
    """JWT token payload."""

    sub: str  # Subject (user/agent ID)
    role: str = "agent"
    permissions: List[str] = []
    exp: Optional[int] = None
    iat: Optional[int] = None
    session_id: Optional[str] = None


class AuthManager:
    """
    Authentication and authorization manager.

    Responsibilities:
    - Issue/verify JWT access + refresh tokens
    - Register/verify API keys (SHA-256 hashed)
    - RBAC permission checks against a :class:`TokenPayload`
    """

    def __init__(self) -> None:
        self._config = get_config().security
        self._api_keys: Dict[str, Dict[str, Any]] = {}
        logger.info("auth_manager_initialized")

    def create_access_token(
        self,
        subject: str,
        role: str = "agent",
        permissions: Optional[List[str]] = None,
    ) -> str:
        """Create a JWT access token."""
        now = datetime.now(timezone.utc)
        exp = now + timedelta(minutes=self._config.jwt.access_token_expire_minutes)

        payload = TokenPayload(
            sub=subject,
            role=role,
            permissions=permissions or list(Role.get_permissions(role)),
            exp=int(exp.timestamp()),
            iat=int(now.timestamp()),
        )

        token = jwt.encode(
            payload.model_dump(),
            self._config.jwt.secret_key,
            algorithm=self._config.jwt.algorithm,
        )
        return token

    def create_refresh_token(self, subject: str) -> str:
        """Create a JWT refresh token."""
        now = datetime.now(timezone.utc)
        exp = now + timedelta(days=self._config.jwt.refresh_token_expire_days)

        payload = {
            "sub": subject,
            "type": "refresh",
            "exp": int(exp.timestamp()),
            "iat": int(now.timestamp()),
        }
        return jwt.encode(payload, self._config.jwt.secret_key, algorithm=self._config.jwt.algorithm)

    def verify_token(self, token: str) -> TokenPayload:
        """Verify and decode a JWT token."""
        try:
            data = jwt.decode(
                token,
                self._config.jwt.secret_key,
                algorithms=[self._config.jwt.algorithm],
            )
            return TokenPayload(**data)
        except jwt.ExpiredSignatureError:
            raise AuthenticationError("Token has expired")
        except jwt.InvalidTokenError as e:
            raise AuthenticationError(f"Invalid token: {e}")

    def register_api_key(self, key_id: str, key_hash: str, role: str = "agent") -> None:
        """Register an API key by its SHA-256 hash."""
        self._api_keys[key_id] = {"hash": key_hash, "role": role, "created_at": datetime.utcnow()}

    def verify_api_key(self, api_key: str) -> Optional[TokenPayload]:
        """Verify an API key and return the matching token payload."""
        for key_id, key_data in self._api_keys.items():
            computed_hash = hashlib.sha256(api_key.encode()).hexdigest()
            if hmac.compare_digest(computed_hash, key_data["hash"]):
                return TokenPayload(
                    sub=f"apikey:{key_id}",
                    role=key_data["role"],
                    permissions=list(Role.get_permissions(key_data["role"])),
                )
        return None

    def check_permission(self, token_payload: TokenPayload, required_permission: str) -> bool:
        """Check if a token has the required permission."""
        if Permission.ADMIN in token_payload.permissions:
            return True
        return required_permission in token_payload.permissions

    def require_permission(self, token_payload: TokenPayload, required_permission: str) -> None:
        """Raise AuthorizationError if permission is missing."""
        if not self.check_permission(token_payload, required_permission):
            raise AuthorizationError(
                f"Missing required permission: {required_permission}"
            )


# Global singleton
_auth_manager: Optional[AuthManager] = None


def get_auth_manager() -> AuthManager:
    """Return the process-wide :class:`AuthManager`, creating it on first use."""
    global _auth_manager
    if _auth_manager is None:
        _auth_manager = AuthManager()
    return _auth_manager


def set_auth_manager(manager: Optional[AuthManager]) -> None:
    """Override (or reset with ``None``) the process-wide auth manager."""
    global _auth_manager
    _auth_manager = manager


__all__ = [
    "AuthManager",
    "Permission",
    "Role",
    "TokenPayload",
    "get_auth_manager",
    "set_auth_manager",
]
