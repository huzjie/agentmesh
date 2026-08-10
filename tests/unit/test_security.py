"""
Unit tests for agentmesh.security — JWT issuance/verification, RBAC,
API keys, rate limiting and the audit trail.
"""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timedelta

import jwt
import pytest

from agentmesh.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    RateLimitError,
)
from agentmesh.security import (
    AuditLogger,
    AuthManager,
    Permission,
    RateLimiter,
    Role,
    TokenPayload,
    get_audit_logger,
    get_auth_manager,
    get_rate_limiter,
)

pytestmark = pytest.mark.unit


def decode_claims(auth: AuthManager, token: str) -> dict:
    """
    Decode a token's claims without enforcing ``exp``.

    Used by the tests that assert on *claim content* so they stay independent
    of the expiry-clock behaviour exercised by
    ``TestAccessTokenLifetime.test_freshly_issued_token_verifies``.
    """
    jwt_cfg = auth._config.jwt
    return jwt.decode(
        token,
        jwt_cfg.secret_key,
        algorithms=[jwt_cfg.algorithm],
        options={"verify_exp": False},
    )


# ---------------------------------------------------------------------------
# Roles / permissions
# ---------------------------------------------------------------------------


class TestRolePermissions:
    def test_known_roles_expose_permission_sets(self):
        assert Role.get_permissions("admin") == Role.ADMIN_PERMISSIONS
        assert Role.get_permissions("operator") == Role.OPERATOR_PERMISSIONS
        assert Role.get_permissions("viewer") == Role.VIEWER_PERMISSIONS
        assert Role.get_permissions("agent") == Role.AGENT_PERMISSIONS

    def test_unknown_role_has_no_permissions(self):
        assert Role.get_permissions("intern") == set()

    def test_role_escalation_ordering(self):
        # viewer ⊂ operator ⊂ admin
        assert Role.VIEWER_PERMISSIONS < Role.OPERATOR_PERMISSIONS
        assert Role.OPERATOR_PERMISSIONS < Role.ADMIN_PERMISSIONS
        assert Permission.ADMIN in Role.ADMIN_PERMISSIONS
        assert Permission.ADMIN not in Role.OPERATOR_PERMISSIONS

    def test_viewer_is_read_only(self):
        assert Permission.AGENT_READ in Role.VIEWER_PERMISSIONS
        assert Permission.AGENT_CREATE not in Role.VIEWER_PERMISSIONS
        assert Permission.WORKFLOW_EXECUTE not in Role.VIEWER_PERMISSIONS
        assert Permission.TOOL_EXECUTE not in Role.VIEWER_PERMISSIONS


# ---------------------------------------------------------------------------
# JWT
# ---------------------------------------------------------------------------


class TestAuthManagerTokens:
    def test_issued_access_token_is_a_signed_jwt_with_expected_claims(self, default_config):
        auth = AuthManager()
        token = auth.create_access_token("user-42", role="operator")

        assert isinstance(token, str)
        assert token.count(".") == 2  # header.payload.signature

        claims = decode_claims(auth, token)
        assert claims["sub"] == "user-42"
        assert claims["role"] == "operator"
        assert set(claims["permissions"]) == Role.OPERATOR_PERMISSIONS
        assert claims["exp"] > claims["iat"]

    def test_access_token_lifetime_matches_config(self, config_factory):
        config_factory(lambda c: setattr(c.security.jwt, "access_token_expire_minutes", 15))
        auth = AuthManager()

        claims = decode_claims(auth, auth.create_access_token("user-1"))
        assert claims["exp"] - claims["iat"] == 15 * 60

    def test_explicit_permissions_override_role_defaults(self, default_config):
        auth = AuthManager()
        token = auth.create_access_token("svc-1", role="viewer", permissions=[Permission.TOOL_EXECUTE])

        claims = decode_claims(auth, token)
        assert claims["permissions"] == [Permission.TOOL_EXECUTE]
        assert claims["role"] == "viewer"

    def test_expired_token_is_rejected(self, config_factory):
        config_factory(lambda c: setattr(c.security.jwt, "access_token_expire_minutes", -1))
        auth = AuthManager()
        token = auth.create_access_token("user-1")

        with pytest.raises(AuthenticationError) as exc:
            auth.verify_token(token)
        assert "expired" in str(exc.value).lower()
        assert exc.value.code == "AUTHENTICATION_ERROR"

    def test_tampered_signature_is_rejected(self, default_config):
        auth = AuthManager()
        token = auth.create_access_token("user-1", role="viewer")
        header, body, signature = token.split(".")
        forged = f"{header}.{body}.{signature[:-2]}xx"

        with pytest.raises(AuthenticationError):
            auth.verify_token(forged)

    def test_token_signed_with_another_secret_is_rejected(self, default_config):
        auth = AuthManager()
        foreign = jwt.encode(
            {"sub": "attacker", "role": "admin", "permissions": [Permission.ADMIN]},
            "some-other-secret",
            algorithm="HS256",
        )

        with pytest.raises(AuthenticationError):
            auth.verify_token(foreign)

    def test_garbage_token_is_rejected(self, default_config):
        auth = AuthManager()
        with pytest.raises(AuthenticationError):
            auth.verify_token("not-a-jwt")

    def test_refresh_token_carries_refresh_type(self, config_factory):
        cfg = config_factory(lambda c: setattr(c.security.jwt, "refresh_token_expire_days", 3))
        auth = AuthManager()
        token = auth.create_refresh_token("user-9")

        decoded = jwt.decode(
            token,
            cfg.security.jwt.secret_key,
            algorithms=[cfg.security.jwt.algorithm],
            options={"verify_exp": False},
        )
        assert decoded["sub"] == "user-9"
        assert decoded["type"] == "refresh"
        assert decoded["exp"] - decoded["iat"] == 3 * 24 * 3600


class TestAccessTokenLifetime:
    """
    Round-trip of the issue -> verify contract.

    NOTE: this currently fails on any host whose local time is *ahead* of UTC.
    ``AuthManager.create_access_token`` builds the deadline from
    ``datetime.utcnow()`` (a naive datetime) and then calls ``.timestamp()``,
    which re-interprets that naive value as *local* time. On UTC+8 every token
    is stamped 8 hours in the past and is therefore born expired.
    Fix: use ``datetime.now(timezone.utc)`` (or ``calendar.timegm``).
    """

    def test_freshly_issued_token_verifies(self, default_config):
        auth = AuthManager()
        token = auth.create_access_token("user-42", role="operator")

        payload = auth.verify_token(token)
        assert isinstance(payload, TokenPayload)
        assert payload.sub == "user-42"
        assert payload.role == "operator"
        assert set(payload.permissions) == Role.OPERATOR_PERMISSIONS

    def test_token_deadline_is_in_the_future(self, default_config):
        auth = AuthManager()
        claims = decode_claims(auth, auth.create_access_token("user-42"))

        assert claims["exp"] > time.time()


# ---------------------------------------------------------------------------
# RBAC
# ---------------------------------------------------------------------------


class TestAuthManagerRBAC:
    @staticmethod
    def payload_for(auth: AuthManager, subject: str, role: str) -> TokenPayload:
        """Decode a freshly issued token into a payload (expiry not enforced)."""
        return TokenPayload(**decode_claims(auth, auth.create_access_token(subject, role=role)))

    def test_permission_allowed(self, default_config):
        auth = AuthManager()
        payload = self.payload_for(auth, "op", "operator")

        assert auth.check_permission(payload, Permission.WORKFLOW_EXECUTE) is True
        assert auth.check_permission(payload, Permission.AGENT_CREATE) is True
        auth.require_permission(payload, Permission.TOOL_EXECUTE)  # must not raise

    def test_permission_denied(self, default_config):
        auth = AuthManager()
        payload = self.payload_for(auth, "view", "viewer")

        assert auth.check_permission(payload, Permission.TOOL_EXECUTE) is False
        with pytest.raises(AuthorizationError) as exc:
            auth.require_permission(payload, Permission.TOOL_EXECUTE)
        assert Permission.TOOL_EXECUTE in str(exc.value)
        assert exc.value.code == "AUTHORIZATION_ERROR"

    def test_operator_cannot_delete_agents(self, default_config):
        auth = AuthManager()
        payload = self.payload_for(auth, "op", "operator")

        with pytest.raises(AuthorizationError):
            auth.require_permission(payload, Permission.AGENT_DELETE)

    def test_admin_wildcard_grants_everything(self, default_config):
        auth = AuthManager()
        payload = self.payload_for(auth, "root", "admin")

        assert auth.check_permission(payload, Permission.AGENT_DELETE) is True
        assert auth.check_permission(payload, "some:permission:never:defined") is True

    def test_empty_permission_set_denies(self, default_config):
        auth = AuthManager()
        payload = TokenPayload(sub="nobody", role="nobody", permissions=[])

        assert auth.check_permission(payload, Permission.MESSAGE_READ) is False


# ---------------------------------------------------------------------------
# API keys
# ---------------------------------------------------------------------------


class TestApiKeys:
    def test_register_and_verify_api_key(self, default_config):
        auth = AuthManager()
        raw_key = "sk-agentmesh-test-0001"
        auth.register_api_key("ci-runner", hashlib.sha256(raw_key.encode()).hexdigest(), role="operator")

        payload = auth.verify_api_key(raw_key)
        assert payload is not None
        assert payload.sub == "apikey:ci-runner"
        assert payload.role == "operator"
        assert set(payload.permissions) == Role.OPERATOR_PERMISSIONS

    def test_unknown_api_key_returns_none(self, default_config):
        auth = AuthManager()
        auth.register_api_key("ci-runner", hashlib.sha256(b"sk-good").hexdigest())

        assert auth.verify_api_key("sk-bad") is None

    def test_no_registered_keys_returns_none(self, default_config):
        assert AuthManager().verify_api_key("sk-anything") is None


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


class TestRateLimiter:
    def test_bucket_allows_up_to_the_configured_budget(self, config_factory):
        config_factory(lambda c: setattr(c.security.rate_limit, "requests_per_minute", 3))
        limiter = RateLimiter()

        for _ in range(3):
            limiter.check("tenant-a")  # must not raise

        with pytest.raises(RateLimitError) as exc:
            limiter.check("tenant-a")
        assert exc.value.code == "RATE_LIMIT_ERROR"
        assert exc.value.details["retry_after"] == 60
        assert "3 requests per minute" in str(exc.value)

    def test_buckets_are_isolated_per_key(self, config_factory):
        config_factory(lambda c: setattr(c.security.rate_limit, "requests_per_minute", 2))
        limiter = RateLimiter()

        limiter.check("tenant-a")
        limiter.check("tenant-a")
        limiter.check("tenant-b")  # separate bucket, still allowed

        with pytest.raises(RateLimitError):
            limiter.check("tenant-a")
        limiter.check("tenant-b")

    def test_sliding_window_drops_stale_hits(self, config_factory):
        config_factory(lambda c: setattr(c.security.rate_limit, "requests_per_minute", 2))
        limiter = RateLimiter()

        # Hits older than the 60s window must not count against the budget.
        limiter._windows["tenant-a"] = [time.time() - 61, time.time() - 90]
        limiter.check("tenant-a")
        limiter.check("tenant-a")

        assert len(limiter._windows["tenant-a"]) == 2
        with pytest.raises(RateLimitError):
            limiter.check("tenant-a")

    def test_disabled_limiter_never_raises(self, config_factory):
        config_factory(
            lambda c: (
                setattr(c.security.rate_limit, "enabled", False),
                setattr(c.security.rate_limit, "requests_per_minute", 1),
            )
        )
        limiter = RateLimiter()

        for _ in range(20):
            limiter.check("tenant-a")
        assert limiter._windows == {}


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------


class TestAuditLogger:
    def test_append_records_full_entry(self, default_config):
        audit = AuditLogger()
        audit.log("agent_created", "user-1", resource="agent-1", details={"name": "a"}, result="success")

        entries = audit.get_entries()
        assert len(entries) == 1
        entry = entries[0]
        assert entry["action"] == "agent_created"
        assert entry["subject"] == "user-1"
        assert entry["resource"] == "agent-1"
        assert entry["details"] == {"name": "a"}
        assert entry["result"] == "success"
        datetime.fromisoformat(entry["timestamp"])  # must be ISO-8601 parseable

    def test_entries_are_append_only_and_ordered(self, default_config):
        audit = AuditLogger()
        for i in range(5):
            audit.log(f"action-{i}", "user-1")

        entries = audit.get_entries()
        assert [e["action"] for e in entries] == [f"action-{i}" for i in range(5)]

        timestamps = [datetime.fromisoformat(e["timestamp"]) for e in entries]
        assert timestamps == sorted(timestamps)

    def test_get_entries_returns_a_detached_list(self, default_config):
        """Callers must not be able to truncate/extend the audit trail."""
        audit = AuditLogger()
        audit.log("a", "user-1")

        snapshot = audit.get_entries()
        snapshot.append({"action": "forged", "subject": "attacker"})
        snapshot.clear()

        assert len(audit.get_entries()) == 1
        assert audit.get_entries()[0]["action"] == "a"

    def test_get_entries_honours_limit(self, default_config):
        audit = AuditLogger()
        for i in range(10):
            audit.log(f"action-{i}", "user-1")

        recent = audit.get_entries(limit=3)
        assert len(recent) == 3
        assert [e["action"] for e in recent] == ["action-7", "action-8", "action-9"]

    def test_query_filters_by_subject_and_action(self, default_config):
        audit = AuditLogger()
        audit.log("login", "alice")
        audit.log("login", "bob")
        audit.log("tool_call", "alice")

        assert len(audit.query(subject="alice")) == 2
        assert len(audit.query(action="login")) == 2
        assert len(audit.query(subject="alice", action="login")) == 1
        assert audit.query(subject="carol") == []

    def test_query_filters_by_time(self, default_config):
        audit = AuditLogger()
        audit.log("old", "alice")
        audit._entries[0]["timestamp"] = (datetime.utcnow() - timedelta(hours=2)).isoformat()
        audit.log("new", "alice")

        recent = audit.query(since=datetime.utcnow() - timedelta(minutes=5))
        assert [e["action"] for e in recent] == ["new"]

    def test_tool_calls_are_recorded_when_enabled(self, default_config):
        audit = AuditLogger()
        audit.log_tool_call("agent-1", "read_file", {"path": "/etc/hosts"}, "success")

        entries = audit.query(action="tool_call")
        assert len(entries) == 1
        assert entries[0]["resource"] == "read_file"
        assert entries[0]["details"]["params"] == {"path": "/etc/hosts"}

    def test_tool_calls_can_be_switched_off(self, config_factory):
        config_factory(lambda c: setattr(c.security.audit, "log_all_tool_calls", False))
        audit = AuditLogger()
        audit.log_tool_call("agent-1", "read_file", {}, "success")

        assert audit.get_entries() == []

    def test_disabled_audit_records_nothing(self, config_factory):
        config_factory(lambda c: setattr(c.security.audit, "enabled", False))
        audit = AuditLogger()
        audit.log("agent_created", "user-1")

        assert audit.get_entries() == []


# ---------------------------------------------------------------------------
# Singletons
# ---------------------------------------------------------------------------


class TestSecuritySingletons:
    def test_singletons_are_stable(self):
        assert get_auth_manager() is get_auth_manager()
        assert get_rate_limiter() is get_rate_limiter()
        assert get_audit_logger() is get_audit_logger()

    def test_singleton_types(self):
        assert isinstance(get_auth_manager(), AuthManager)
        assert isinstance(get_rate_limiter(), RateLimiter)
        assert isinstance(get_audit_logger(), AuditLogger)
