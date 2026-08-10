# AgentMesh Architecture

## System Overview

AgentMesh is an enterprise-grade multi-agent cross-session collaboration platform. It enables organizations to deploy, orchestrate, and govern multiple AI agents that communicate via a message bus across isolated sandbox environments.

```
┌─────────────────────────────────────────────────────────────┐
│                     AgentMesh Dashboard                      │
│                   (React + Tailwind + Recharts)              │
└─────────────────────────────┬───────────────────────────────┘
                              │ HTTP/WS
┌─────────────────────────────┴───────────────────────────────┐
│                      FastAPI REST + WebSocket                │
│  ┌─────────┐ ┌──────────┐ ┌──────────┐ ┌────────────────┐  │
│  │ Agents  │ │Workflows │ │ Messages │ │ Tools/Providers│  │
│  └─────────┘ └──────────┘ └──────────┘ └────────────────┘  │
└─────────────────────────────┬───────────────────────────────┘
                              │
┌─────────────────────────────┴───────────────────────────────┐
│                    Core Engine Layer                          │
│  ┌──────────────┐ ┌───────────────┐ ┌──────────────────┐   │
│  │ Orchestrator │ │ Message Bus   │ │ Provider Registry│   │
│  │ (5 topologies)│ │ (Redis/InMem) │ │ (10+ providers)  │   │
│  └──────────────┘ └───────────────┘ └──────────────────┘   │
│  ┌──────────────┐ ┌───────────────┐ ┌──────────────────┐   │
│  │   Sandbox    │ │    Memory     │ │    Security      │   │
│  │ (Docker/Proc)│ │ (Session/     │ │ (JWT/Auth/Audit) │   │
│  │              │ │  Cross/Vector)│ │                  │   │
│  └──────────────┘ └───────────────┘ └──────────────────┘   │
└─────────────────────────────┬───────────────────────────────┘
                              │
┌─────────────────────────────┴───────────────────────────────┐
│                    Infrastructure Layer                       │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐  │
│  │PostgreSQL│ │  Redis   │ │  Docker  │ │  Kubernetes  │  │
│  │+pgvector │ │          │ │          │ │  + Helm      │  │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

## Core Components

### 1. Message Bus
The message bus is the central nervous system of AgentMesh. It enables:
- **Point-to-point messaging**: Direct agent-to-agent communication
- **Broadcast messaging**: One-to-many communication
- **Handoff protocol**: Task delegation between agents
- **Peer discovery** (ListAgents): Agents discover reachable peers
- **Message persistence**: Messages stored for replay and audit

### 2. Orchestrator
The orchestrator manages multi-agent workflows with 5 topologies:
- **Sequential**: Agents execute one after another
- **Parallel**: All agents run concurrently
- **DAG**: Directed Acyclic Graph with dependency management
- **Router**: Intelligent task routing to specialized agents
- **Swarm**: Decentralized agent coordination

### 3. Sandbox
Isolated execution environments for agents:
- **Docker**: Container-based isolation with resource limits
- **Process**: Lightweight subprocess sandbox
- **Kubernetes**: Pod-based execution for scale
- **Remote**: External sandbox service integration

### 4. Providers
Multi-provider LLM integration with unified interface:
- OpenAI (GPT-5.6 series)
- Anthropic (Claude series)
- DeepSeek (V4 series)
- Google (Gemini)
- Alibaba (Qwen)
- Zhipu (GLM)
- Moonshot (Kimi)
- Ollama (local models)
- Custom OpenAI-compatible endpoints

### 5. Memory
Three-layer memory architecture:
- **Session Memory**: Per-session conversation with auto-summarization
- **Cross-Session Memory**: Shared context between agent sessions
- **Vector Memory**: Semantic search via pgvector embeddings

### 6. Security
Enterprise security features:
- JWT token authentication
- API key authentication
- Role-based access control (RBAC)
- Rate limiting
- Comprehensive audit logging

## Data Flow

1. **Agent Registration**: Agents are defined and registered with the orchestrator
2. **Workflow Definition**: Users define multi-agent workflows with topology
3. **Workflow Execution**: Orchestrator instantiates agents, creates sessions
4. **Agent Communication**: Agents communicate via message bus (send/receive/handoff)
5. **Cross-Session**: Agents discover peers and share context across sessions
6. **Result Collection**: Results aggregated and returned to caller

## Scalability

- Horizontal scaling via Kubernetes
- Redis-backed message bus for distributed deployments
- PostgreSQL with pgvector for persistent memory
- Stateless API server (scale replicas)
- WebSocket connections for real-time streaming
