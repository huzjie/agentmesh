"""
AgentMesh API Routes — aggregate every route module into one router.

The aggregated ``router`` is included by :func:`agentmesh.api.server.create_app`.
"""

from __future__ import annotations

from fastapi import APIRouter

from agentmesh.api.routes.agents import router as agents_router
from agentmesh.api.routes.audit import router as audit_router
from agentmesh.api.routes.health import router as health_router
from agentmesh.api.routes.messages import router as messages_router
from agentmesh.api.routes.metrics import router as metrics_router
from agentmesh.api.routes.providers import router as providers_router
from agentmesh.api.routes.sessions import router as sessions_router
from agentmesh.api.routes.tools import router as tools_router
from agentmesh.api.routes.workflows import router as workflows_router

router = APIRouter()
router.include_router(agents_router)
router.include_router(workflows_router)
router.include_router(messages_router)
router.include_router(tools_router)
router.include_router(metrics_router)
router.include_router(health_router)
router.include_router(sessions_router)
router.include_router(providers_router)
router.include_router(audit_router)

__all__ = ["router"]
