# Security Architecture

Implementation: `src/agentmesh/security/__init__.py`, configuration: `security:` block in `config/default.yaml`.

AgentMesh ships four security subsystems: **authentication** (JWT + API key), **authorization** (RBAC), **rate limiting**, and **audit logging**. All four are process-local singletons obtained through accessor functions.

```python
from agentmesh.security import get_auth_manager, get_rate_limiter, get_audit_logger
```

> **Deployment warning.** The FastAPI dependency `get_token_payload` in `src/agentmesh/api/__init__.py` currently returns a hard-coded `TokenPayload(sub="admin", role="admin", permissions=["admin:*"])` for every request. The `AuthManager` below is fully functional but is **not yet wired into the request path**. Do not expose an AgentMesh API server to an untrusted network until you replace that dependency — see [Hardening checklist](#hardening-checklist).

## Threat model

| Asset | Threat | Control |
|-------|--------|---------|
| LLM provider API keys | Exfiltration via logs or agent tool calls | Env-var injection, Kubernetes `Secret`, never written to the audit trail |
| Workflow execution | Unauthorized triggering of expensive agent fleets | `workflow:execute` permission + rate limit |
| Tool execution | Arbitrary shell/Python execution via `execute_shell` / `execute_python` | `tool:execute` permission, sandbox isolation, mandatory audit entry |
| Message bus | Cross-tenant message reading | `message:read` permission, per-session queues |
| Audit trail | Tampering | Append-only in-memory list; export to an external sink for durability |

## 1. Authentication

### JWT

```mermaid
sequenceDiagram
    participant C as Client
    participant AM as AuthManager
    participant API as FastAPI route

    C->>AM: create_access_token(subject, role)
    Note over AM: permissions = Role.get_permissions(role)<br/>exp = now + access_token_expire_minutes<br/>iat = now
    AM-->>C: HS256 JWT
    C->>API: Authorization: Bearer <jwt>
    API->>AM: verify_token(jwt)
    alt valid
        AM-->>API: TokenPayload
    else expired
        AM-->>API: AuthenticationError("Token has expired")
    else malformed / bad signature
        AM-->>API: AuthenticationError("Invalid token: ...")
    end
```

**Token payload** (`TokenPayload`):

| Claim | Type | Meaning |
|-------|------|---------|
| `sub` | `str` | User or agent identity |
| `role` | `str` | One of `admin`, `operator`, `viewer`, `agent` (default `agent`) |
| `permissions` | `list[str]` | Expanded permission set; explicit list overrides the role default |
| `exp` | `int` | Unix expiry |
| `iat` | `int` | Unix issued-at |
| `session_id` | `str \| None` | Binds a token to one bus session |

**Creating tokens:**

```python
from agentmesh.security import get_auth_manager

auth = get_auth_manager()

# Role-derived permissions
access = auth.create_access_token("alice@example.com", role="operator")

# Explicit least-privilege set
scoped = auth.create_access_token(
    "agent-7f3a19c02b41",
    role="agent",
    permissions=["message:send", "message:read"],
)

# Long-lived refresh token (separate payload: sub/type/exp/iat)
refresh = auth.create_refresh_token("alice@example.com")
```

`create_refresh_token` emits `{"sub", "type": "refresh", "exp", "iat"}`. Because `verify_token` parses into `TokenPayload`, a refresh token verifies with `role="agent"` and an empty permission list — always check `type == "refresh"` yourself before exchanging it, and never accept a refresh token on a resource endpoint.

**Algorithm and expiry** come from `security.jwt`:

```yaml
security:
  jwt:
    secret_key: "${AGENTMESH_JWT_SECRET}"
    algorithm: "HS256"
    access_token_expire_minutes: 60
    refresh_token_expire_days: 7
```

HS256 is symmetric: every service that verifies a token can also mint one. For multi-tenant or zero-trust deployments switch `algorithm` to `RS256` and supply a key pair.

### API keys

Enabled by `security.api_key.enabled` (default `true`), transported in the header named by `security.api_key.header_name` (default `X-API-Key`). The Python SDK sets this header automatically when constructed with `api_key=`.

Keys are stored as SHA-256 digests, never in plaintext:

```python
import hashlib, secrets
from agentmesh.security import get_auth_manager

raw = secrets.token_urlsafe(32)                       # give this to the caller once
digest = hashlib.sha256(raw.encode()).hexdigest()     # store this

get_auth_manager().register_api_key("ci-pipeline", digest, role="operator")
```

Verification (`verify_api_key`) hashes the presented key and compares with `hmac.compare_digest` — constant time, so key length and prefix are not leaked by timing. On success it returns a `TokenPayload` with `sub = "apikey:<key_id>"`, which is what appears in the audit trail.

The registry is in-memory: keys must be re-registered on every process start (bootstrap them from your secret store at startup), and they never expire on their own — rotate by re-registering and dropping the old `key_id`.

## 2. Authorization (RBAC)

### Permissions

Defined as constants on `Permission`:

```
agent:create   agent:read   agent:update   agent:delete
workflow:create workflow:read workflow:execute workflow:delete
message:send   message:read
tool:execute   sandbox:create
admin:*
```

### Roles

| Permission | admin | operator | viewer | agent |
|------------|:-----:|:--------:|:------:|:-----:|
| `agent:create` | ✅ | ✅ | | |
| `agent:read` | ✅ | ✅ | ✅ | |
| `agent:update` | ✅ | ✅ | | |
| `agent:delete` | ✅ | | | |
| `workflow:create` | ✅ | ✅ | | |
| `workflow:read` | ✅ | ✅ | ✅ | |
| `workflow:execute` | ✅ | ✅ | | |
| `workflow:delete` | ✅ | | | |
| `message:send` | ✅ | ✅ | | ✅ |
| `message:read` | ✅ | ✅ | ✅ | ✅ |
| `tool:execute` | ✅ | ✅ | | ✅ |
| `sandbox:create` | ✅ | ✅ | | |
| `admin:*` | ✅ | | | |

`Role.get_permissions(role)` returns an empty set for an unknown role — an unrecognised role is denied everything rather than defaulting open.

### Enforcement

```mermaid
flowchart TD
    A[TokenPayload] --> B{admin:* in permissions?}
    B -->|yes| C[allow]
    B -->|no| D{required in permissions?}
    D -->|yes| C
    D -->|no| E[raise AuthorizationError<br/>code=AUTHORIZATION_ERROR]
```

Two entry points:

```python
auth.check_permission(payload, Permission.WORKFLOW_EXECUTE)    # -> bool
auth.require_permission(payload, Permission.WORKFLOW_EXECUTE)  # -> None or raises
```

`AuthorizationError` derives from `AgentMeshError`, so the global exception handler renders it as HTTP 400 with body `{"error": "AUTHORIZATION_ERROR", "message": ..., "details": {}}`. If you prefer a 403, add a dedicated handler.

### Recommended permission per endpoint

| Endpoint | Permission |
|----------|-----------|
| `POST /api/v1/agents` | `agent:create` |
| `GET /api/v1/agents`, `GET /api/v1/agents/{id}` | `agent:read` |
| `DELETE /api/v1/agents/{id}` | `agent:delete` |
| `GET /api/v1/sessions`, `/sessions/{id}/peers` | `agent:read` |
| `POST /api/v1/workflows` | `workflow:create` |
| `POST /api/v1/workflows/{id}/execute` | `workflow:execute` |
| `GET /api/v1/workflows/executions*` | `workflow:read` |
| `POST /api/v1/workflows/executions/{id}/cancel` | `workflow:execute` |
| `POST /api/v1/messages`, `/messages/handoff` | `message:send` |
| `GET /api/v1/providers`, `POST /providers/{n}/chat` | `tool:execute` |
| `GET /api/v1/tools` | `agent:read` |
| `POST /api/v1/tools/{name}/execute` | `tool:execute` |
| `GET /api/v1/audit` | `admin:*` |

`/health`, `/health/ready` and `/metrics` are intentionally unauthenticated so probes and scrapers work; restrict `/metrics` at the ingress instead (see [observability](../guides/observability.md)).

## 3. Rate limiting

`RateLimiter` maintains a 60-second sliding window of request timestamps per key.

```yaml
security:
  rate_limit:
    enabled: true
    requests_per_minute: 100
```

```python
from agentmesh.security import get_rate_limiter
from agentmesh.core.exceptions import RateLimitError

try:
    get_rate_limiter().check(f"user:{payload.sub}")
except RateLimitError as e:
    # e.details["retry_after"] == 60
    ...
```

Behaviour:

* `check(key)` returns immediately when `enabled` is false.
* Timestamps older than `now - 60` are pruned on each call.
* At or above `requests_per_minute` it raises `RateLimitError` with `details.retry_after = 60`; the request is **not** recorded, so the window drains normally.
* Choose the key deliberately: `payload.sub` for per-principal limits, the client IP for anonymous traffic, `f"{sub}:{tool_name}"` to protect expensive tools individually.

State is per-process and in-memory. With `replicaCount: 3` the effective cluster limit is 3 × `requests_per_minute`. For a global limit, enforce it at the ingress (`nginx.ingress.kubernetes.io/limit-rpm`) or back the limiter with Redis.

## 4. Audit logging

`AuditLogger` records security-relevant events to an append-only list and simultaneously emits a structlog `audit` event, so entries reach stdout and any log pipeline.

```yaml
security:
  audit:
    enabled: true
    log_all_tool_calls: true
```

**Entry shape:**

```json
{
  "timestamp": "2026-08-10T09:14:22.481203",
  "action": "workflow_executed",
  "subject": "alice@example.com",
  "resource": "wf-8c21ab04f7d3",
  "details": {"execution_id": "exec-11c9e0a4bb52"},
  "result": "success"
}
```

**Events emitted by the API today:**

| Action | Subject | Resource | Emitted from |
|--------|---------|----------|--------------|
| `agent_created` | token `sub` | `agent_id` | `POST /api/v1/agents` |
| `agent_deleted` | token `sub` | `agent_id` | `DELETE /api/v1/agents/{id}` |
| `workflow_created` | token `sub` | `workflow_id` | `POST /api/v1/workflows` |
| `workflow_executed` | token `sub` | `workflow_id` | `POST /api/v1/workflows/{id}/execute` |
| `handoff` | token `sub` | `from->to` | `POST /api/v1/messages/handoff` |
| `tool_call` | token `sub` | tool name | `POST /api/v1/tools/{name}/execute` |

`log_tool_call()` is a no-op unless `log_all_tool_calls` is true — it records the full `params` dict, so never pass credentials as tool parameters.

**Querying:**

```python
audit = get_audit_logger()
audit.get_entries(limit=100)                       # most recent N
audit.query(subject="alice@example.com")           # by principal
audit.query(action="tool_call", since=cutoff)      # by action and time
```

Over HTTP: `GET /api/v1/audit?subject=&action=&limit=100` (`limit` capped at 1000).

Retention is process-lifetime only. For compliance, ship the structlog `audit` events to a durable sink (Loki, Elasticsearch, CloudWatch) and treat the in-process list as a debugging convenience.

## 5. Secrets management

Nothing sensitive belongs in `config/default.yaml`. The config loader interpolates `${VAR}` from the environment at load time, so the committed file references variables only:

```yaml
security:
  jwt:
    secret_key: "${AGENTMESH_JWT_SECRET}"
providers:
  openai:
    api_key: "${OPENAI_API_KEY}"
```

If a variable is unset, the literal `${VAR}` string is preserved — a missing `AGENTMESH_JWT_SECRET` therefore produces a JWT secret of `"${AGENTMESH_JWT_SECRET}"`, which verifies consistently and looks like it works. Always assert the variable is present at startup.

| Environment | Mechanism |
|-------------|-----------|
| Local dev | `.env.example` → `.env`, sourced into the shell |
| Docker Compose | `environment:` block in `deploy/docker/docker-compose.yml` |
| Kubernetes | `Secret/agentmesh-secrets`, projected via `secretKeyRef` |
| Helm | `--set config.jwtSecret=...`, `--set providers.openai.apiKey=...` → `templates/secret.yaml` |
| Terraform | `var.jwt_secret` / `var.provider_api_keys`, both marked `sensitive = true` |

Rotation:

1. Generate a new value — `openssl rand -base64 48`.
2. Update the secret store (`kubectl create secret ... --dry-run=client -o yaml \| kubectl apply -f -`).
3. Restart pods — `kubectl rollout restart deployment/agentmesh-api -n agentmesh`.
4. Existing JWTs signed with the old secret become invalid immediately; issue new ones. Plan rotation for a window shorter than `access_token_expire_minutes` to bound disruption.

**Never** commit a real secret. `.gitignore` excludes `.env`; `.env.example` holds placeholders only.

## Transport and network

* Terminate TLS at the ingress. The container serves plain HTTP on 8000.
* `server.cors_origins` defaults to `http://localhost:3000` and `http://localhost:5173`. Replace with your dashboard origin in production — the CORS middleware is configured with `allow_credentials=True`, so a wildcard origin is rejected by browsers and must not be used.
* The container runs as the non-root user `agentmesh` (see `deploy/docker/Dockerfile`).
* WebSocket `/ws/{session_id}` performs **no** authentication and auto-registers a session named `ws-{session_id}`. Put it behind an authenticating proxy or add a token check before exposing it.

## Hardening checklist

- [ ] Replace `get_token_payload` with a real dependency that reads `Authorization: Bearer` / `X-API-Key` and calls `verify_token` / `verify_api_key`.
- [ ] Add `require_permission` to every route per the table above.
- [ ] Call `get_rate_limiter().check(...)` in middleware, keyed on the authenticated principal.
- [ ] Set `AGENTMESH_JWT_SECRET` to a random 32+ byte value and verify it is not the default `change-me-in-production`.
- [ ] Narrow `server.cors_origins` to real dashboard origins.
- [ ] Authenticate the WebSocket endpoint.
- [ ] Restrict `/metrics` and `/api/v1/audit` at the ingress.
- [ ] Ship audit events to durable storage.
- [ ] Review `execute_shell` / `execute_python` exposure — both run in-process today, not in a sandbox.
- [ ] Enable TLS end to end and set `imagePullPolicy: Always` with digest-pinned images.

## Related

- [Architecture Overview](overview.md)
- [Data Model](data-model.md)
- [SECURITY.md](../../SECURITY.md) — vulnerability reporting
- [Observability](../guides/observability.md)
