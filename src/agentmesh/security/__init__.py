"""
AgentMesh Security — Authentication, authorization, audit and secrets.

Provides:
- JWT token-based authentication
- API key authentication
- Role-based access control (RBAC)
- Rate limiting
- Audit logging for all tool calls and agent actions
- Secret loading and redaction

Implementation is split into focused submodules:

``auth``
    :class:`AuthManager`, :class:`Permission`, :class:`Role`,
    :class:`TokenPayload`.
``rate_limit``
    :class:`RateLimiter` (per-key sliding-window budget).
``audit``
    :class:`AuditLogger` (append-only, tamper-evident hash chain).
``secrets``
    :class:`SecretManager` (env / KEYS-file loader + redaction).

Everything is re-exported here so ``from agentmesh.security import
AuthManager`` keeps working unchanged.
"""

from __future__ import annotations

from agentmesh.security.audit import AuditLogger, get_audit_logger, set_audit_logger
from agentmesh.security.auth import (
    AuthManager,
    Permission,
    Role,
    TokenPayload,
    get_auth_manager,
    set_auth_manager,
)
from agentmesh.security.rate_limit import RateLimiter, get_rate_limiter, set_rate_limiter
from agentmesh.security.secrets import SecretManager, get_secret_manager, set_secret_manager

__all__ = [
    # auth
    "AuthManager",
    "Permission",
    "Role",
    "TokenPayload",
    "get_auth_manager",
    "set_auth_manager",
    # rate limiting
    "RateLimiter",
    "get_rate_limiter",
    "set_rate_limiter",
    # audit
    "AuditLogger",
    "get_audit_logger",
    "set_audit_logger",
    # secrets
    "SecretManager",
    "get_secret_manager",
    "set_secret_manager",
]
