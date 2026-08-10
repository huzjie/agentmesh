# Docker deployment

The fastest way to run the full AgentMesh stack: API, dashboard, PostgreSQL with
pgvector, and Redis.

---

## The image

[`deploy/docker/Dockerfile`](../../deploy/docker/Dockerfile) is a two-stage
build.

### Stage 1 — builder

`python:3.12-slim`, installs `hatchling`, copies `pyproject.toml` and `src/`,
then runs `python -m hatchling build` to produce a wheel in `/app/dist/`.

### Stage 2 — runtime

Also `python:3.12-slim`. It installs the runtime dependency set explicitly with
pip, copies the wheel from the builder, installs and deletes it, then copies
`config/` into `/app/config/`.

```dockerfile
ENTRYPOINT ["python", "-m", "agentmesh.api.server"]
EXPOSE 8000
```

Key properties:

| Property | Value |
| --- | --- |
| Base | `python:3.12-slim` |
| Working directory | `/app` |
| User | `agentmesh` (non-root, created with `useradd --create-home`) |
| Home | `/home/agentmesh` |
| Data directories | `/home/agentmesh/data/logs`, `/home/agentmesh/data/projects` |
| Port | `8000` |
| Healthcheck | `urllib.request.urlopen('http://localhost:8000/health')` every 30s |
| Entrypoint | `python -m agentmesh.api.server` |

OCI labels are set for title, description, version `1.0.0`, and the Apache-2.0
licence.

### Building

From the **repository root** — the build context is the project root, not the
`deploy/docker` directory:

```bash
docker build -f deploy/docker/Dockerfile -t agentmesh/api:1.0.0 .
docker tag agentmesh/api:1.0.0 agentmesh/api:latest
```

[`.dockerignore`](../../.dockerignore) keeps the context small by excluding
`.git/`, `__pycache__/`, `.venv/`, `node_modules/`, `data/logs/`,
`data/projects/`, `.env`, and the test/type-check caches.

### Running the image alone

The API needs Redis for multi-process messaging and PostgreSQL for memory, but
it will start without either — the message bus falls back to an in-memory
backend:

```bash
docker run --rm -p 8000:8000 \
  -e AGENTMESH_JWT_SECRET="$(openssl rand -hex 32)" \
  agentmesh/api:1.0.0
```

```bash
curl http://localhost:8000/health
```

> [!NOTE]
> Because the entrypoint is `python -m agentmesh.api.server`, arguments passed
> to `docker run` after the image name are appended to that command. To get a
> shell instead, override the entrypoint:
> `docker run --rm -it --entrypoint bash agentmesh/api:1.0.0`

### Building the dashboard image

The dashboard has its own Dockerfile and nginx config at
`src/agentmesh/web/`:

```bash
docker build -t agentmesh/dashboard:1.0.0 src/agentmesh/web
```

---

## Docker Compose

[`deploy/docker/docker-compose.yml`](../../deploy/docker/docker-compose.yml)
defines four services on a bridge network `agentmesh-net`.

```mermaid
flowchart LR
    U["Browser"] -->|":3000"| D["dashboard<br/>nginx :80"]
    U -->|":8000"| A["api<br/>:8000"]
    D --> A
    A --> P["postgres<br/>pgvector/pgvector:pg16<br/>:5432"]
    A --> R["redis<br/>redis:7-alpine<br/>:6379"]

    subgraph vols["Named volumes"]
        PV["postgres_data"]
        RV["redis_data"]
    end
    P --- PV
    R --- RV
```

| Service | Image / build | Host port | Depends on |
| --- | --- | --- | --- |
| `postgres` | `pgvector/pgvector:pg16` | 5432 | — |
| `redis` | `redis:7-alpine` | 6379 | — |
| `api` | built from `deploy/docker/Dockerfile`, context `..` | 8000 | postgres + redis, both `service_healthy` |
| `dashboard` | built from `../src/agentmesh/web` | 3000 → 80 | api |

Postgres and Redis both declare healthchecks (`pg_isready -U agentmesh`,
`redis-cli ping`), and the API waits on `condition: service_healthy` for both,
so start-up ordering is correct without a wait script.

### Starting the stack

Run from the repository root so relative build contexts resolve:

```bash
docker compose -f deploy/docker/docker-compose.yml up -d
```

Watch it come up:

```bash
docker compose -f deploy/docker/docker-compose.yml ps
docker compose -f deploy/docker/docker-compose.yml logs -f api
```

Then:

| URL | What |
| --- | --- |
| http://localhost:8000/health | Liveness |
| http://localhost:8000/health/ready | Readiness — expect `message_bus: true` |
| http://localhost:8000/docs | Interactive OpenAPI |
| http://localhost:8000/metrics | Gauges (JSON) |
| http://localhost:3000 | Dashboard |

Stop, keeping data:

```bash
docker compose -f deploy/docker/docker-compose.yml down
```

Stop and wipe the volumes:

```bash
docker compose -f deploy/docker/docker-compose.yml down -v
```

> [!NOTE]
> The file begins with `version: "3.9"`. Compose V2 ignores this key and prints
> a deprecation warning; it is harmless and kept for compatibility with older
> `docker-compose` v1 installations.

---

## Configuration

### Environment variables set on the `api` service

```yaml
AGENTMESH_ENV: production
AGENTMESH_DATABASE__URL: postgresql+asyncpg://agentmesh:agentmesh@postgres:5432/agentmesh
AGENTMESH_REDIS__URL: redis://redis:6379/0
AGENTMESH_JWT_SECRET: change-me-in-production-use-a-strong-secret
OPENAI_API_KEY: "${OPENAI_API_KEY:-}"
ANTHROPIC_API_KEY: "${ANTHROPIC_API_KEY:-}"
DEEPSEEK_API_KEY: "${DEEPSEEK_API_KEY:-}"
```

Note the hostnames: `postgres` and `redis` are the Compose service names,
resolved on `agentmesh-net`. Do not use `localhost` inside a container.

The `${VAR:-}` syntax means provider keys are read from your shell or a `.env`
file and default to empty.

### Supplying provider keys

Create `.env` next to the compose file (it is gitignored via `.dockerignore` and
`.gitignore`):

```bash
# deploy/docker/.env
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
DEEPSEEK_API_KEY=...
```

Compose loads `.env` from the directory containing the compose file
automatically.

> [!WARNING]
> `AGENTMESH_JWT_SECRET` is hardcoded to a placeholder in the compose file. It
> is fine for local development and unacceptable anywhere else. Override it
> before exposing the stack — see the production overlay below.

### Overriding other settings

Any config key can be set with the `AGENTMESH_` prefix and `__` for nesting:

```yaml
environment:
  AGENTMESH_APP__LOG_LEVEL: DEBUG
  AGENTMESH_SERVER__WORKERS: "8"
  AGENTMESH_MESSAGE_BUS__BACKEND: redis
  AGENTMESH_SECURITY__RATE_LIMIT__REQUESTS_PER_MINUTE: "500"
```

See the [FAQ](../faq.md#how-do-i-override-a-nested-key) for the full mapping
table.

---

## Overlays

Compose merges multiple files left to right. Keep the base file untouched and
layer changes on top.

### Development — live reload and debug logs

```yaml
# deploy/docker/docker-compose.dev.yml
services:
  api:
    environment:
      AGENTMESH_ENV: development
      AGENTMESH_APP__DEBUG: "true"
      AGENTMESH_APP__LOG_LEVEL: DEBUG
    volumes:
      - ../../src:/app/src:ro
      - ../../config:/app/config:ro
    ports:
      - "8000:8000"
```

```bash
docker compose \
  -f deploy/docker/docker-compose.yml \
  -f deploy/docker/docker-compose.dev.yml \
  up
```

Mounting `src/` read-only lets you edit locally, though the entrypoint does not
auto-reload — restart the container to pick up changes:

```bash
docker compose -f deploy/docker/docker-compose.yml restart api
```

### Production — real secrets, no exposed databases

```yaml
# deploy/docker/docker-compose.prod.yml
services:
  postgres:
    ports: []                       # do not publish to the host
    environment:
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required}
    restart: always

  redis:
    ports: []
    command: ["redis-server", "--appendonly", "yes"]
    restart: always

  api:
    image: agentmesh/api:1.0.0      # pinned tag, no local build
    build: !reset null
    environment:
      AGENTMESH_JWT_SECRET: ${AGENTMESH_JWT_SECRET:?AGENTMESH_JWT_SECRET is required}
      AGENTMESH_DATABASE__URL: postgresql+asyncpg://agentmesh:${POSTGRES_PASSWORD}@postgres:5432/agentmesh
    restart: always
    deploy:
      resources:
        limits:
          cpus: "1.0"
          memory: 1G
        reservations:
          cpus: "0.25"
          memory: 512M

  dashboard:
    image: agentmesh/dashboard:1.0.0
    build: !reset null
    restart: always
```

The `${VAR:?message}` form makes Compose refuse to start when a required secret
is missing, which is far better than silently running with a placeholder.

```bash
export AGENTMESH_JWT_SECRET="$(openssl rand -hex 32)"
export POSTGRES_PASSWORD="$(openssl rand -hex 24)"

docker compose \
  -f deploy/docker/docker-compose.yml \
  -f deploy/docker/docker-compose.prod.yml \
  up -d
```

---

## Operations

### Scaling the API

```bash
docker compose -f deploy/docker/docker-compose.yml up -d --scale api=3
```

Remove the `container_name: agentmesh-api` line first — a fixed container name
conflicts with more than one replica. Also drop the `ports` mapping and put a
reverse proxy in front, since three containers cannot share host port 8000.

Scaling only works correctly because Redis is the message-bus backend. With the
in-memory fallback, replicas cannot route messages to each other.

### Logs

```bash
docker compose -f deploy/docker/docker-compose.yml logs -f api
docker compose -f deploy/docker/docker-compose.yml logs --tail=200 postgres
```

Logs are structured JSON from `structlog` on stdout. Pipe through `jq`:

```bash
docker compose -f deploy/docker/docker-compose.yml logs --no-log-prefix api \
  | jq -c 'select(.level == "error")'
```

### Database access

```bash
docker compose -f deploy/docker/docker-compose.yml exec postgres \
  psql -U agentmesh -d agentmesh
```

Confirm pgvector is available:

```sql
SELECT * FROM pg_available_extensions WHERE name = 'vector';
CREATE EXTENSION IF NOT EXISTS vector;
```

### Backups

```bash
# Dump
docker compose -f deploy/docker/docker-compose.yml exec -T postgres \
  pg_dump -U agentmesh agentmesh | gzip > agentmesh-$(date +%F).sql.gz

# Restore
gunzip -c agentmesh-2026-08-10.sql.gz | \
  docker compose -f deploy/docker/docker-compose.yml exec -T postgres \
  psql -U agentmesh -d agentmesh
```

### Upgrading

```bash
docker compose -f deploy/docker/docker-compose.yml build api dashboard
docker compose -f deploy/docker/docker-compose.yml up -d api dashboard
```

Named volumes survive `up -d` and `down`; only `down -v` destroys them.

---

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `failed to read dockerfile` | Built from the wrong directory | Build from the repo root with `-f deploy/docker/Dockerfile .` |
| API restarts in a loop | Postgres or Redis unreachable | `docker compose ps` — both must be `healthy`; check `AGENTMESH_DATABASE__URL` uses the service name, not `localhost` |
| `/health/ready` shows `message_bus: false` | Redis connection failed | `docker compose exec redis redis-cli ping` → expect `PONG` |
| Dashboard loads but API calls fail | CORS | Add your origin to `AGENTMESH_SERVER__CORS_ORIGINS`; defaults allow `:3000` and `:5173` |
| `port is already allocated` | 8000/3000/5432/6379 in use | Change the host side of the mapping, e.g. `"8001:8000"` |
| `container name is already in use` | Stale container, or scaling with `container_name` set | `docker compose down` first, or remove `container_name` |
| Provider calls fail with auth errors | Keys not passed through | `docker compose exec api env \| grep API_KEY` |
| Build is very slow | Large context | Verify `.dockerignore` is present at the repo root |
| Data disappeared after restart | Used `down -v` | Volumes were removed; restore from backup |

---

## Security notes

- Change `AGENTMESH_JWT_SECRET` before any non-local use.
- Do not publish 5432 and 6379 to the host in production — remove those `ports`
  entries, as the production overlay above does.
- The container runs as non-root `agentmesh`; keep it that way. Add
  `read_only: true` plus a `tmpfs` for `/tmp` if your workload allows it.
- `execute_shell` and `execute_python` tools run inside the API container. In a
  container they are contained, but they still hold whatever credentials the API
  has. Configure the sandbox or disable those tools — see
  [Security architecture](../architecture/security.md).

---

## Related

- [Kubernetes deployment](kubernetes.md) — raw manifests
- [Helm deployment](helm.md) — templated install
- [Terraform deployment](terraform.md) — infrastructure as code
- [Observability](../guides/observability.md) — local Prometheus/Grafana overlay
- [Deployment guide](guide.md) — choosing between these options
