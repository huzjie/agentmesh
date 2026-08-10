"""
AgentMesh API — Health, readiness and version routes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict

from fastapi import APIRouter, Depends

from agentmesh.core.config import AgentMeshConfig, get_config
from agentmesh.message_bus import MessageBus, get_message_bus
from agentmesh.api.deps import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check() -> Dict[str, Any]:
    """Health check endpoint."""
    bus: MessageBus = get_message_bus()
    return {
        "status": "healthy",
        "version": get_config().app.version,
        "timestamp": datetime.utcnow().isoformat(),
        "message_bus": bus.active_sessions if bus.is_running else 0,
    }


@router.get("/health/ready")
@router.get("/ready")
async def readiness_check() -> Dict[str, Any]:
    """Kubernetes readiness probe."""
    bus: MessageBus = get_message_bus()
    checks = {
        "message_bus": bus.is_running,
        "orchestrator": True,
    }
    return {"ready": all(checks.values()), "checks": checks}


@router.get("/version")
async def version_check(config: AgentMeshConfig = Depends(get_settings)) -> Dict[str, Any]:
    """Service version information."""
    return {
        "name": config.app.name,
        "version": config.app.version,
        "environment": config.app.environment,
        "debug": config.app.debug,
    }


__all__ = ["router"]
