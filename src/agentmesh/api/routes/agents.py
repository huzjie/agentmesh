"""
AgentMesh API — Agent management routes.

Provides CRUD over registered agents plus a ``run`` endpoint that submits a
single agent as a one-step sequential workflow (the same path the SDK takes).

Routes are exposed on both the canonical unprefixed paths (``/agents``) and
the legacy ``/api/v1`` paths the SDK uses.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from agentmesh.core.models import AgentConfig, WorkflowDefinition, WorkflowTopology
from agentmesh.orchestrator.engine import OrchestratorEngine
from agentmesh.security import (
    Permission,
    TokenPayload,
    get_audit_logger,
)
from agentmesh.api.deps import get_current_user, get_engine, require_permission

logger = structlog.get_logger("agentmesh.api.agents")

router = APIRouter(tags=["agents"])


class RunAgentRequest(BaseModel):
    """Body for ``POST /agents/{agent_id}/run``."""

    task: str = ""
    timeout: int = Field(default=300, ge=1, le=86400)


@router.post("/agents", status_code=status.HTTP_201_CREATED)
@router.post("/api/v1/agents", status_code=status.HTTP_201_CREATED)
async def create_agent(
    config: AgentConfig,
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Create and register a new agent."""
    require_permission(token, Permission.AGENT_CREATE)
    engine.register_agent(config)
    get_audit_logger().log("agent_created", token.sub, config.agent_id)
    logger.info("agent_created", agent_id=config.agent_id, name=config.name)
    return {"agent_id": config.agent_id, "name": config.name, "status": "registered"}


@router.get("/agents")
@router.get("/api/v1/agents")
async def list_agents(
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """List all registered agents."""
    require_permission(token, Permission.AGENT_READ)
    agents = [
        {
            "agent_id": config.agent_id,
            "name": config.name,
            "role": config.role.value,
            "model": config.model or config.provider,
            "status": "registered",
        }
        for config in engine.registered_agents
    ]
    return {"agents": agents, "total": len(agents)}


@router.get("/agents/{agent_id}")
@router.get("/api/v1/agents/{agent_id}")
async def get_agent(
    agent_id: str,
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Get a registered agent's full definition."""
    require_permission(token, Permission.AGENT_READ)
    agent = engine.get_agent(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent.model_dump()


@router.delete("/agents/{agent_id}")
@router.delete("/api/v1/agents/{agent_id}")
async def delete_agent(
    agent_id: str,
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Unregister an agent."""
    require_permission(token, Permission.AGENT_DELETE)
    engine.unregister_agent(agent_id)
    get_audit_logger().log("agent_deleted", token.sub, agent_id)
    return {"status": "deleted", "agent_id": agent_id}


@router.post("/agents/{agent_id}/run")
async def run_agent(
    agent_id: str,
    body: Optional[RunAgentRequest] = None,
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """
    Run a single registered agent on a task.

    The agent is submitted as a one-step ``sequential`` workflow, exactly what
    the orchestrator does for a single-agent pipeline.
    """
    require_permission(token, Permission.WORKFLOW_EXECUTE)
    agent = engine.get_agent(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    body = body or RunAgentRequest()
    workflow = WorkflowDefinition(
        name=f"run-{agent.name}",
        description=body.task or "",
        topology=WorkflowTopology.SEQUENTIAL,
        agents=[agent],
        timeout=body.timeout,
        metadata={"single_agent": True},
    )

    started = datetime.utcnow()
    execution = await engine.execute(workflow)
    duration = (
        (execution.completed_at - execution.started_at).total_seconds()
        if execution.completed_at and execution.started_at
        else (datetime.utcnow() - started).total_seconds()
    )

    get_audit_logger().log("agent_run", token.sub, agent_id, details={"task": body.task})

    return {
        "execution_id": execution.execution_id,
        "agent_id": agent_id,
        "status": execution.status.value,
        "results": execution.results,
        "errors": execution.errors,
        "duration": duration,
    }


__all__ = ["router"]
