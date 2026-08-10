# AgentMesh API Reference

Base URL: `http://localhost:8000`

## Authentication

All API endpoints require authentication via JWT token or API key.

### Headers
```
Authorization: Bearer <jwt_token>
# or
X-API-Key: <api_key>
```

## Endpoints

### Health

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check |
| GET | `/health/ready` | Readiness probe |
| GET | `/metrics` | Prometheus metrics |

### Agents

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/agents` | Create agent |
| GET | `/api/v1/agents` | List agents |
| GET | `/api/v1/agents/{id}` | Get agent details |
| DELETE | `/api/v1/agents/{id}` | Delete agent |

### Sessions

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/sessions` | List active sessions |
| GET | `/api/v1/sessions/{id}/peers` | List peer agents |

### Workflows

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/workflows` | Create workflow |
| POST | `/api/v1/workflows/{id}/execute` | Execute workflow |
| GET | `/api/v1/workflows/executions` | List executions |
| GET | `/api/v1/workflows/executions/{id}` | Get execution status |
| POST | `/api/v1/workflows/executions/{id}/cancel` | Cancel execution |

### Messages

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/messages` | Send message |
| POST | `/api/v1/messages/handoff` | Handoff task |

### Providers

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/providers` | List providers |
| POST | `/api/v1/providers/{name}/chat` | Chat completion |

### Tools

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/tools` | List tools |
| POST | `/api/v1/tools/{name}/execute` | Execute tool |

### Audit

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/audit` | Get audit logs |

### WebSocket

| Path | Description |
|------|-------------|
| `/ws/{session_id}` | Real-time message stream |

## Example Requests

### Create Agent
```bash
curl -X POST http://localhost:8000/api/v1/agents \
  -H "Content-Type: application/json" \
  -d '{
    "name": "my-agent",
    "role": "worker",
    "provider": "openai",
    "model": "gpt-5.6-luna"
  }'
```

### Execute Workflow
```bash
curl -X POST http://localhost:8000/api/v1/workflows/wf-abc123/execute \
  -H "Content-Type: application/json" \
  -d '{
    "workflow_id": "wf-abc123",
    "name": "test-workflow",
    "topology": "sequential",
    "agents": [
      {"name": "a1", "role": "worker"},
      {"name": "a2", "role": "worker"}
    ]
  }'
```

### Send Message
```bash
curl -X POST http://localhost:8000/api/v1/messages \
  -H "Content-Type: application/json" \
  -d '{
    "message_type": "task",
    "sender_id": "cli",
    "receiver_id": "agent-abc123",
    "content": "Hello!"
  }'
```
