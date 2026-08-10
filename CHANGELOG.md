# Changelog

All notable changes to AgentMesh are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Terraform deployment (`deploy/terraform/`) — AWS ECS Fargate example with
  ALB, security groups, SSM secrets and S3 remote-state template.
- TypeScript SDK (`sdk/typescript/`) — `@agentmesh/sdk` client mirroring the
  Python SDK (axios + ws).
- Project governance docs: `CONTRIBUTING.md`, `SECURITY.md`,
  `CODE_OF_CONDUCT.md`, `.pre-commit-config.yaml`, `Makefile`.

## [0.1.0] - 2026-08-10

### Added

**Multi-agent orchestration**
- `WorkflowOrchestrator` engine with **five topologies**:
  `sequential`, `parallel`, `dag`, `router`, `swarm`.
- `OrchestratorEngine` on top: bounded scheduler, submission (`run`/`submit`),
  cancellation, execution history and event-bus/metrics telemetry.
- Workflow definitions + executions (`WorkflowDefinition`,
  `WorkflowExecution`) with retries, timeouts and per-agent state.

**Cross-session messaging**
- `MessageBus` (Redis-backed, in-memory fallback) with point-to-point and
  broadcast delivery, priority queues, TTL/expiry and message persistence.
- `MessageBroker` topic pub/sub layer on top of the bus.
- Handoff protocol (`MessageBus.handoff`) and request/response
  `query_agent` — the cross-session collaboration primitives.
- WebSocket endpoint `ws://host/ws/{session_id}` for real-time streaming.

**Sandbox**
- `DockerSandbox` — throwaway containers with seccomp allow-list profiles,
  `cap_drop: ALL`, `no-new-privileges`, read-only rootfs, CPU/memory caps.
- `ProcessSandbox` — subprocess isolation with POSIX `setrlimit` caps and
  wall-clock timeouts.
- `SandboxFactory` + `sandbox_session` helper with automatic Docker→Process
  fallback when no daemon is reachable.

**Provider adapters**
- Unified `BaseProvider`/`ProviderRegistry` covering 10+ providers:
  OpenAI, Anthropic, DeepSeek, Gemini, Qwen, Zhipu, Kimi, MiniMax, Ollama and
  local/custom endpoints, with streaming support.

**Memory**
- Three-layer memory: per-session conversation history with auto-summarization,
  cross-session shared context, and pgvector-powered semantic search.

**Security**
- JWT authentication (access + refresh tokens), API-key authentication with
  SHA-256 hashed keys, and RBAC with 4 roles (admin/operator/viewer/agent).
- Rate limiting (429 + `Retry-After`) and a tamper-evident append-only audit
  log.

**REST API**
- FastAPI server (`agentmesh.api`) with routes for agents, workflows,
  messages, sessions/peers, tools, providers, audit, health and metrics.
- Prometheus metrics (`/metrics`) plus a JSON snapshot mode.

**CLI**
- `agentmesh` Typer CLI: `serve`, `agent create|list`, `workflow run|status`,
  `message send`, `peers list`, `config show`, `init`.

**SDKs**
- Python SDK (`agentmesh-sdk`, async httpx + websockets): typed client with
  builders for agents and workflows, namespaced facades and a CLI.

**Deployment**
- Docker image + `docker-compose.yml` full stack (API + dashboard +
  PostgreSQL/pgvector + Redis).
- Kubernetes manifests and a Helm chart (`deploy/helm/`).
- CI/CD pipeline (lint, mypy, tests on 3.11/3.12/3.13, Docker build & push).

**Dashboard**
- React + Tailwind + Recharts dashboard with live WebSocket streaming, agent
  status monitoring, workflow tracking and system metrics.

[Unreleased]: https://github.com/huzjie/agentmesh/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/huzjie/agentmesh/releases/tag/v0.1.0
