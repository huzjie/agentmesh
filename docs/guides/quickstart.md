# AgentMesh Quick Start Guide

## Prerequisites

- Python 3.11+
- Docker (optional, for containerized sandbox)
- Redis (optional, for distributed message bus)
- PostgreSQL (optional, for persistent memory)

## Installation

### From Source

```bash
git clone https://github.com/huzjie/agentmesh.git
cd agentmesh
pip install -e .
```

### Using pip

```bash
pip install agentmesh
```

## Quick Start

### 1. Start the API Server

```bash
# Using CLI
agentmesh serve

# Or directly
python -m agentmesh.api.server
```

The server starts on `http://localhost:8000`.

### 2. Using the Python SDK

```python
from agentmesh_sdk import AgentMeshClient
import asyncio

async def main():
    async with AgentMeshClient() as client:
        # Check health
        health = await client.health()
        print(f"Server: {health['status']}")

        # Create an agent
        agent = await client.agents.create(
            name="my-agent",
            role="worker",
            provider="openai",
            model="gpt-5.6-luna"
        )
        print(f"Created agent: {agent['agent_id']}")

asyncio.run(main())
```

### 3. Using the CLI

```bash
# Initialize a project
agentmesh init

# Create an agent
agentmesh agent create --name researcher --role worker

# List agents
agentmesh agent list

# Show configuration
agentmesh config
```

### 4. Docker Compose (Full Stack)

```bash
cd deploy/docker
docker-compose up -d
```

This starts:
- AgentMesh API server (port 8000)
- AgentMesh Dashboard (port 3000)
- PostgreSQL + pgvector (port 5432)
- Redis (port 6379)

### 5. Kubernetes

```bash
kubectl apply -f deploy/kubernetes/infrastructure.yaml
kubectl apply -f deploy/kubernetes/deployment.yaml
```

## Configuration

Edit `config/default.yaml` to configure:

```yaml
providers:
  openai:
    api_key: "sk-xxx"
  anthropic:
    api_key: "sk-ant-xxx"
  deepseek:
    api_key: "sk-xxx"
```

Or use environment variables:
```bash
export OPENAI_API_KEY=sk-xxx
export ANTHROPIC_API_KEY=sk-ant-xxx
export DEEPSEEK_API_KEY=sk-xxx
```

## Workflow Topologies

### Sequential
Agents execute one after another, each receiving the previous agent's output.

### Parallel
All agents execute concurrently on the same task.

### DAG
Agents form a directed acyclic graph with explicit dependencies.

### Router
A router agent analyzes the task and delegates to specialized workers.

### Swarm
Decentralized agents coordinate autonomously via the message bus.

## Next Steps

- Read the [Architecture Overview](architecture/overview.md)
- Browse the [API Reference](api/reference.md)
- Check the [examples](../examples/) directory
