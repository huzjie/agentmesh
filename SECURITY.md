# Security Policy

AgentMesh is an enterprise multi-agent orchestration platform; security is
treated as a first-class concern. This document describes how to report
vulnerabilities, which versions receive fixes, and how the platform's
security model is designed.

## Reporting a vulnerability

**Please do not open a public GitHub issue for security problems.**

Instead, report privately to the maintainers:

- Email: `huzjie@yonyou.com`
- Subject prefix: `[AgentMesh Security]`

What to include:

1. The affected version(s).
2. A description of the vulnerability and the attack vector.
3. Steps to reproduce (minimal code / request examples are ideal).
4. Impact assessment and, if you have one, a suggested fix.

You will receive an acknowledgement within **48 hours**, and a detailed
response (including a mitigation plan and expected fix date) within
**5 business days**. We ask that you keep the report private until a fix is
released. Reporters who follow this policy and act in good faith will not be
pursued.

## Supported versions

Security fixes are backported to the most recent minor of the current major
line. We maintain the following support window:

| Version  | Status             | Security fixes    |
|----------|--------------------|-------------------|
| 1.0.x    | Active development | ✅ Yes            |
| < 1.0    | End of life        | ❌ No             |

When a new major version ships, the previous major receives security
fixes for a further 6 months. If you rely on an older version and need an
exception, get in touch.

## Security model

AgentMesh applies defense in depth across every layer:

### Authentication
- **JWT access tokens** (HS256) issued by the AuthManager for users and
  agents; refresh tokens are short-lived and rotate on use.
- **API keys** are supported as a first-class alternative and stored only as
  SHA-256 hashes (`hmac.compare_digest` is used for constant-time checks).
- The development fallback that treats unauthenticated requests as admin is
  **disabled in production** (`AGENTMESH_ENV=production`).

### Authorization (RBAC)
- Four roles — `admin`, `operator`, `viewer`, `agent` — map to explicit
  permission sets (`agent:create`, `workflow:execute`, ...).
- Every protected route calls `require_permission(...)`; a missing permission
  is a 403, never a silent fallback.

### Sandboxing
- Agents run in isolated sandboxes: Docker containers (seccomp allow-list,
  `cap_drop: ALL`, `no-new-privileges`, read-only rootfs, CPU/memory caps)
  or OS subprocesses with `setrlimit` caps and wall-clock timeouts.
- Filesystem writes are confined to a per-sandbox workspace; path traversal
  outside the workspace is rejected.

### Data protection
- Secrets (API keys, JWTs) never appear in logs; the SDK redacts them too.
- Audit log is append-only with a tamper-evident hash chain.
- TLS is expected in front of the API in production (ALB listener / ingress
  terminate TLS).

### Rate limiting & abuse
- Per-key sliding-window rate limiting (429 + `Retry-After` on overflow).

## Reporting a false positive

If you believe you have found a vulnerability but it turns out to be
expected behaviour (e.g. the dev admin fallback in a dev environment),
tell us anyway — it helps us harden the documentation and defaults.

## Security-related configuration

Production checklist — see `deploy/docker/docker-compose.yml`,
`deploy/helm/values.yaml`, and `deploy/terraform/variables.tf`:

- `AGENTMESH_JWT_SECRET` — use a strong, random value.
- `AGENTMESH_API_KEY` — use a strong, random value and rotate periodically.
- Restrict `ingress_cidr_blocks` / ingress hosts to your network.
- Keep provider API keys in secrets management (SSM Parameter Store / K8s
  Secrets), never in version control.
