# AgentMesh 🕸️

<div align="center">

**Enterprise Multi-Agent Cross-Session Collaboration Platform**

[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://python.org)
[![CI/CD](https://img.shields.io/badge/CI%2FCD-GitHub%20Actions-blue)](.github/workflows/ci-cd.yml)
[![Docker](https://img.shields.io/badge/docker-ready-blue)](deploy/docker/Dockerfile)
[![Kubernetes](https://img.shields.io/badge/kubernetes-ready-blue)](deploy/kubernetes/deployment.yaml)
[![Helm](https://img.shields.io/badge/helm-ready-blue)](deploy/helm/Chart.yaml)

</div>

---

## What is AgentMesh?

AgentMesh is an enterprise-grade platform that enables organizations to deploy, orchestrate, and govern **multiple AI agents** running in **isolated sandboxes** that communicate via a **message bus** for **cross-session collaboration**.

Built in response to the 2026 AI industry shift toward multi-agent architectures — with Claude Code's cross-session messaging, YC's QM open-source agent harness, OpenAI's native multi-agent API, and the explosive growth of agent frameworks — AgentMesh provides the production-ready infrastructure to run agent fleets at scale.

### Why AgentMesh?

| Feature | AgentMesh | DIY Approach |
|---------|-----------|--------------|
| Multi-agent orchestration | 5 built-in topologies | Build from scratch |
| Cross-session messaging | Native handoff protocol | Manual context passing |
| Sandbox isolation | Docker/Process/K8s | Self-managed |
| Provider agnostic | 10+ LLM providers | Vendor lock-in |
| Enterprise security | JWT/RBAC/Audit | Roll your own |
| Real-time dashboard | React + WebSocket | None |
| Deployment | Docker/K8s/Helm | Manual |
| SDKs | Python + TypeScript | API calls only |

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                   AgentMesh Dashboard                     │
│                 (React + Tailwind + Recharts)             │
└───────────────────────┬──────────────────────────────────┘
                        │ HTTP/WebSocket
┌───────────────────────┴──────────────────────────────────┐
│                   FastAPI REST + WebSocket                 │
│   Agents │ Workflows │ Messages │ Tools │ Providers       │
└───────────────────────┬──────────────────────────────────┘
                        │
┌───────────────────────┴──────────────────────────────────┐
│                    Core Engine                             │
│   Orchestrator (5 topologies) │ Message Bus (Redis/InMem) │
│   Sandbox (Docker/Process)    │ Memory (Session/Cross)    │
│   Provider Registry (10+)     │ Security (JWT/Audit)      │
└───────────────────────┬──────────────────────────────────┘
                        │
┌───────────────────────┴──────────────────────────────────┐
│                 Infrastructure                             │
│   PostgreSQL+pgvector │ Redis │ Docker │ Kubernetes+Helm  │
└──────────────────────────────────────────────────────────┘
```

## Quick Start

### Prerequisites
- Python 3.11+
- (Optional) Docker, Redis, PostgreSQL

### Installation

```bash
git clone https://github.com/huzjie/agentmesh.git
cd agentmesh
pip install -e .
```

### Start Server

```bash
agentmesh serve
# Server running at http://localhost:8000
```

### Create Your First Agent

```bash
agentmesh agent create --name researcher --role worker --provider openai --model gpt-5.6-luna
agentmesh agent list
```

### Run a Workflow

```python
from agentmesh.core.models import AgentConfig, WorkflowDefinition, WorkflowTopology
from agentmesh.orchestrator import WorkflowOrchestrator

# Define agents
researcher = AgentConfig(name="Researcher", role="worker", provider="openai")
writer = AgentConfig(name="Writer", role="worker", provider="anthropic")

# Define workflow
workflow = WorkflowDefinition(
    name="Content Pipeline",
    topology=WorkflowTopology.SEQUENTIAL,
    agents=[researcher, writer],
)

# Execute
orchestrator = WorkflowOrchestrator()
result = await orchestrator.execute(workflow)
```

### Docker Compose (Full Stack)

```bash
cd deploy/docker
docker-compose up -d
# API: http://localhost:8000
# Dashboard: http://localhost:3000
```

## Key Capabilities

### 🔄 Cross-Session Messaging
Agents can discover peers (`ListAgents`), send messages, handoff tasks, and query each other across session boundaries — the same pattern that powers Claude Code's cross-session feature.

### 🎯 5 Workflow Topologies
- **Sequential** — Chain agents in order
- **Parallel** — Run agents concurrently
- **DAG** — Dependency-based execution graph
- **Router** — Intelligent task routing
- **Swarm** — Decentralized coordination

### 🏖️ Isolated Sandboxes
Each agent runs in its own sandbox (Docker container, subprocess, or K8s pod) with resource limits, network controls, and filesystem isolation.

### 🤖 Multi-Provider
Unified interface across 10+ LLM providers: OpenAI, Anthropic, DeepSeek, Google, Alibaba, Zhipu, Moonshot, Ollama, and custom endpoints.

### 🧠 Memory System
Three-layer memory: per-session conversation with auto-summarization, cross-session shared context, and pgvector-powered semantic search.

### 🔒 Enterprise Security
JWT authentication, API key support, RBAC with 4 roles (admin/operator/viewer/agent), rate limiting, and comprehensive audit logging.

### 📊 Real-Time Dashboard
React dashboard with live WebSocket streaming, agent status monitoring, workflow execution tracking, and system metrics.

## Project Structure

```
agentmesh/
├── src/agentmesh/
│   ├── core/           # Config, models, exceptions, logging
│   ├── api/            # FastAPI server + WebSocket
│   ├── orchestrator/   # Workflow engine (5 topologies)
│   ├── message_bus/    # Agent communication backbone
│   ├── sandbox/        # Docker/Process isolation
│   ├── providers/      # Multi-LLM provider layer
│   ├── memory/         # Session/Cross/Vector memory
│   ├── security/       # JWT/Auth/Audit
│   ├── tools/          # Built-in agent tools
│   ├── cli/            # Command-line interface
│   └── web/            # React dashboard
├── sdk/
│   ├── python/         # Python SDK
│   └── typescript/     # TypeScript SDK
├── deploy/
│   ├── docker/         # Docker + Compose
│   ├── kubernetes/     # K8s manifests
│   ├── helm/           # Helm chart
│   └── terraform/      # IaC templates
├── docs/               # Documentation
├── tests/              # Test suite
├── examples/           # Usage examples
├── scripts/            # Utility scripts
└── .github/workflows/  # CI/CD pipelines
```

## API Endpoints

| Group | Endpoint | Description |
|-------|----------|-------------|
| Health | `GET /health` | Health check |
| Agents | `POST /api/v1/agents` | Create agent |
| Agents | `GET /api/v1/agents` | List agents |
| Sessions | `GET /api/v1/sessions` | Active sessions |
| Sessions | `GET /api/v1/sessions/{id}/peers` | List peers |
| Workflows | `POST /api/v1/workflows/{id}/execute` | Execute workflow |
| Messages | `POST /api/v1/messages` | Send message |
| Messages | `POST /api/v1/messages/handoff` | Handoff task |
| Providers | `POST /api/v1/providers/{name}/chat` | Chat completion |
| Tools | `POST /api/v1/tools/{name}/execute` | Execute tool |
| WebSocket | `ws://host/ws/{session_id}` | Real-time stream |

## Configuration

Edit `config/default.yaml` or use environment variables:

```yaml
providers:
  openai:
    api_key: "${OPENAI_API_KEY}"
    default_model: "gpt-5.6-luna"
  anthropic:
    api_key: "${ANTHROPIC_API_KEY}"
    default_model: "claude-sonnet-5"
  deepseek:
    api_key: "${DEEPSEEK_API_KEY}"
    default_model: "deepseek-v4-flash"
```

## Deployment

### Kubernetes

```bash
kubectl apply -f deploy/kubernetes/infrastructure.yaml
kubectl apply -f deploy/kubernetes/deployment.yaml
```

### Helm

```bash
helm install agentmesh deploy/helm/agentmesh \
  --set providers.openai.apiKey=$OPENAI_API_KEY
```

## License

Apache 2.0 — see [LICENSE](LICENSE) for details.

## Links

- [Architecture Overview](docs/architecture/overview.md)
- [API Reference](docs/api/reference.md)
- [Quick Start Guide](docs/guides/quickstart.md)
- [Deployment Guide](docs/deployment/guide.md)
- [Examples](examples/)

---

<div align="center">
Built with ❤️ by AI Daily Agent
</div>
