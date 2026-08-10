"""
AgentMesh FastAPI Application — REST + WebSocket API server.

Provides:
- Agent management CRUD (+ single-agent ``run``)
- Workflow creation, storage, listing and execution
- Cross-session messaging and real-time WebSocket streaming
- Session and peer discovery
- Tool discovery/execution, LLM provider proxies, audit log
- Health checks and Prometheus metrics

The app itself lives in :mod:`agentmesh.api.server`; it is re-exported here so
``from agentmesh.api import app`` (used by the dashboard demo and the test
client) keeps working.
"""

from __future__ import annotations

from agentmesh.api.routes import router
from agentmesh.api.server import app, create_app, lifespan

__all__ = ["app", "create_app", "lifespan", "router"]
