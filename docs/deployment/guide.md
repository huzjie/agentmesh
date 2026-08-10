# AgentMesh Deployment Guide

## Deployment Options

AgentMesh supports multiple deployment strategies:

### 1. Single Machine (Development)

```bash
pip install agentmesh
agentmesh serve
```

### 2. Docker Compose (Staging/Production)

```bash
cd deploy/docker
docker-compose up -d
```

### 3. Kubernetes (Production)

```bash
kubectl apply -f deploy/kubernetes/infrastructure.yaml
kubectl apply -f deploy/kubernetes/deployment.yaml
```

### 4. Helm (Production)

```bash
helm install agentmesh deploy/helm/agentmesh \
  --set providers.openai.apiKey=$OPENAI_API_KEY \
  --set providers.anthropic.apiKey=$ANTHROPIC_API_KEY
```

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `AGENTMESH_ENV` | Environment name | `production` |
| `AGENTMESH_HOST` | Bind host | `0.0.0.0` |
| `AGENTMESH_PORT` | Bind port | `8000` |
| `AGENTMESH_DATABASE__URL` | PostgreSQL URL | `postgresql+asyncpg://...` |
| `AGENTMESH_REDIS__URL` | Redis URL | `redis://localhost:6379/0` |
| `AGENTMESH_JWT_SECRET` | JWT signing secret | (required) |
| `OPENAI_API_KEY` | OpenAI API key | - |
| `ANTHROPIC_API_KEY` | Anthropic API key | - |
| `DEEPSEEK_API_KEY` | DeepSeek API key | - |

## Scaling

### Horizontal Scaling

The API server is stateless — scale horizontally:

```bash
kubectl scale deployment agentmesh-api --replicas=5
```

### Redis for Distributed Message Bus

For multi-instance deployments, use Redis as the message bus backend:

```yaml
redis:
  url: "redis://redis-cluster:6379/0"
```

### PostgreSQL for Persistent Memory

For production, use PostgreSQL with pgvector extension:

```yaml
database:
  url: "postgresql+asyncpg://user:pass@postgres:5432/agentmesh"
```

## Monitoring

### Prometheus Metrics

Available at `/metrics`:
- `agentmesh_sessions_active`
- `agentmesh_agents_registered`
- `agentmesh_workflows_active`
- `agentmesh_messages_stored`

### Health Checks

- `/health` — Liveness probe
- `/health/ready` — Readiness probe

## Security Considerations

1. **JWT Secret**: Use a strong, unique secret in production
2. **API Keys**: Rotate regularly, store in secrets manager
3. **TLS**: Use HTTPS in production (terminate at load balancer)
4. **Network**: Restrict sandbox network access
5. **Audit**: Enable audit logging for all tool calls
