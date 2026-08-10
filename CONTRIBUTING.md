# Contributing to AgentMesh

Thanks for your interest in AgentMesh! This guide covers how to set up a
development environment, the code style we enforce, how to run the test
suite, and how to get a change merged.

## Table of contents

- [Development setup](#development-setup)
- [Project layout](#project-layout)
- [Code style](#code-style)
- [Testing](#testing)
- [TypeScript SDK](#typescript-sdk)
- [Commit conventions](#commit-conventions)
- [Pull request process](#pull-request-process)
- [Release process](#release-process)

## Development setup

Prerequisites:

- Python 3.11+
- Node.js 18+ and npm (only needed for the TypeScript SDK)
- Docker (optional, for the sandbox / full-stack `docker compose`)
- Redis + PostgreSQL (optional; the platform falls back to in-memory stores)

### Backend

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 2. Install the package in editable mode with dev dependencies
pip install -e ".[dev]"

# 3. Install the Python SDK the same way (editable)
pip install -e sdk/python

# 4. Install pre-commit hooks (ruff, black, isort, prettier, ...)
pre-commit install

# 5. Smoke test
python -m agentmesh.cli --help
agentmesh serve                  # API on http://localhost:8000
```

If you do not want a virtual environment, the project also ships a
`Makefile` — `make install` wraps the commands above.

### TypeScript SDK

```bash
cd sdk/typescript
npm ci
npm run build                     # tsc -> dist/
npm test                          # type-checks + runs any local tests
```

## Project layout

```
src/agentmesh/
├── api/            # FastAPI REST + WebSocket routes
├── cli/            # Typer CLI (agentmesh)
├── core/           # Config, models, exceptions, metrics, events
├── message_bus/    # Cross-session message bus + pub/sub broker
├── memory/         # Session / cross-session / vector memory
├── orchestrator/   # 5-topology workflow engine
├── providers/      # LLM provider adapters (OpenAI, Gemini, Qwen, ...)
├── sandbox/        # Docker / process isolation
├── security/       # JWT, API keys, RBAC, rate limiting, audit
├── tools/          # Built-in agent tools
└── web/            # React dashboard
sdk/
├── python/         # Python SDK (agentmesh_sdk)
└── typescript/     # TypeScript SDK (@agentmesh/sdk)
deploy/             # Docker, Helm, Kubernetes, Terraform
tests/              # unit / integration / e2e
```

## Code style

AgentMesh uses a lint+format pipeline that runs in CI and via pre-commit:

| Tool       | What it does                              | Config                        |
|------------|-------------------------------------------|-------------------------------|
| `ruff`     | Linting (E/F/I/N/W/UP/B/C4/SIM)           | `pyproject.toml`              |
| `black`    | Formatting (line length 120)              | `pyproject.toml`              |
| `isort`    | Import sorting (black profile)            | `pyproject.toml`              |
| `mypy`     | Static type checking                      | `pyproject.toml`              |
| `prettier` | Formatting for YAML/JSON/Markdown/TS      | `.prettierrc` (defaults)      |

Run everything before pushing:

```bash
make lint
make format
make test
```

Guidelines:

- Python targets **3.11+**; use `from __future__ import annotations`.
- Type hints are mandatory on public APIs (`mypy` runs in CI).
- Keep `ruff check .` and `mypy src/` clean — no `# type: ignore` without a
  comment explaining why.
- Docstrings: module-level docstring explaining *what* the module does; add
  class/function docstrings where behaviour is not obvious.
- Match the existing `structlog` logging style: `logger.info("event_name", key=value)`.

## Testing

```bash
make test           # full suite (unit + integration + e2e)
make test-unit      # tests/unit only
make test-integration  # tests/integration only
```

- Framework: `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`).
- New features must ship with tests. Integration tests run against the real
  FastAPI app (`tests/integration/test_api.py`) and the real orchestrator.
- Tests that need a live Docker daemon **skip automatically** when the daemon
  is unavailable — they never fail a CI run that lacks Docker.
- The e2e tests drive the shipped entry points (`python -m agentmesh.cli`)
  as subprocesses.

## TypeScript SDK

- The TS SDK mirrors the Python SDK 1:1; keep the endpoint tables in both
  READMEs in sync when adding methods.
- `sdk/typescript/tsconfig.json` is `strict`; `npm run build` must pass.
- Match the JSON field names exactly (`agent_id`, `workflow_id`, ...) — the
  server uses snake_case.

## Commit conventions

Use [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <subject>

<optional body>
```

Allowed types:

- `feat` — new feature (e.g. `feat(providers): add zhipu adapter`)
- `fix` — bug fix
- `docs` — documentation only
- `style` — formatting, no code change
- `refactor` — behaviour-preserving restructuring
- `test` — adding/updating tests
- `chore` — tooling, CI, dependencies
- `perf` — performance improvement

Examples:

```
feat(orchestrator): add router topology retry on timeout
fix(api): return 403 when a viewer runs a workflow
docs(sdk): document the TypeScript client in the README
```

Breaking changes get a `!` after the type (`feat!:`); we use a
[semantic release](https://semver.org/) style versioning scheme.

## Pull request process

1. Create a feature branch from `main`:
   ```bash
   git checkout -b feat/your-feature
   ```
2. Make your change, add tests, run `make lint format test`.
3. Push and open a PR against `main` with a title following the commit
   conventions (e.g. `feat(api): add workflow cancellation endpoint`).
4. The CI pipeline (`lint` → `test` on Python 3.11/3.12/3.13) must pass.
5. Request a review from a maintainer. Reviewers check correctness,
   test coverage, and consistency with the existing code style.
6. After approval, the PR is squash-merged. If it contains breaking
   changes, mention them in the PR body so the release notes are accurate.

Small PRs (a focused bug fix + test) get the fastest reviews. If a PR grows
beyond ~500 lines, consider splitting it.

## Release process

Releases are cut from `main`. The `release` workflow tags the repository and
publishes the Docker images to the container registry. After tagging:

- `CHANGELOG.md` is updated with the new version section.
- Python SDK and TypeScript SDK versions are bumped to match.

---

Thanks again — every contribution makes AgentMesh a little more
production-ready.
