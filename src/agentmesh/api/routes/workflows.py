"""
AgentMesh API — Workflow management and execution routes.

Adds a server-side catalogue of workflow definitions (the historical server
kept none), so definitions can be listed and re-run by id, while preserving
the legacy ``/api/v1/workflows/...`` execution routes the SDK depends on.

Route ordering note: ``/api/v1/workflows/executions`` must be registered
before ``/api/v1/workflows/{workflow_id}`` so ``executions`` is not captured
as a workflow id.  Decorators apply bottom-up, so the executions handlers are
declared below in the exact required order.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from agentmesh.core.models import WorkflowDefinition
from agentmesh.orchestrator.engine import OrchestratorEngine
from agentmesh.security import (
    Permission,
    TokenPayload,
    get_audit_logger,
)
from agentmesh.api.deps import get_current_user, get_engine, require_permission

router = APIRouter(tags=["workflows"])

#: Server-side catalogue of workflow definitions (module-local).
_workflow_definitions: Dict[str, WorkflowDefinition] = {}


class RunWorkflowRequest(BaseModel):
    """Body for ``POST /workflows/{workflow_id}/run``."""

    task: str = ""
    timeout: int = Field(default=3600, ge=1, le=86400)
    input: Optional[Dict[str, Any]] = None


def _execution_summary(execution) -> Dict[str, Any]:
    return {
        "execution_id": execution.execution_id,
        "workflow_id": execution.workflow_id,
        "status": execution.status.value,
        "started_at": execution.started_at.isoformat() if execution.started_at else None,
        "completed_at": execution.completed_at.isoformat() if execution.completed_at else None,
        "current_step": execution.current_step,
        "total_steps": execution.total_steps,
    }


# --- definition CRUD ------------------------------------------------------


@router.post("/workflows", status_code=status.HTTP_201_CREATED)
@router.post("/api/v1/workflows", status_code=status.HTTP_201_CREATED)
async def create_workflow(
    workflow: WorkflowDefinition,
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Store a workflow definition for later execution."""
    require_permission(token, Permission.WORKFLOW_CREATE)
    _workflow_definitions[workflow.workflow_id] = workflow
    get_audit_logger().log("workflow_created", token.sub, workflow.workflow_id)
    return {"workflow_id": workflow.workflow_id, "name": workflow.name, "topology": workflow.topology.value}


@router.get("/workflows")
async def list_workflows(
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """List all stored workflow definitions."""
    require_permission(token, Permission.WORKFLOW_READ)
    workflows = [
        {
            "workflow_id": wf.workflow_id,
            "name": wf.name,
            "description": wf.description,
            "topology": wf.topology.value,
            "agents": len(wf.agents),
            "timeout": wf.timeout,
        }
        for wf in _workflow_definitions.values()
    ]
    return {"workflows": workflows, "total": len(workflows)}


@router.get("/workflows/{workflow_id}")
async def get_workflow(
    workflow_id: str,
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Get a stored workflow definition."""
    require_permission(token, Permission.WORKFLOW_READ)
    workflow = _workflow_definitions.get(workflow_id)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return workflow.model_dump()


@router.post("/workflows/{workflow_id}/run")
async def run_workflow(
    workflow_id: str,
    body: Optional[RunWorkflowRequest] = None,
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Run a previously stored workflow definition."""
    require_permission(token, Permission.WORKFLOW_EXECUTE)
    workflow = _workflow_definitions.get(workflow_id)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")

    body = body or RunWorkflowRequest()
    if body.task:
        workflow.description = body.task
    if body.input:
        workflow.metadata = {**workflow.metadata, **body.input}

    execution = await engine.execute(workflow)
    get_audit_logger().log(
        "workflow_executed",
        token.sub,
        workflow_id,
        details={"execution_id": execution.execution_id},
    )
    return {
        "execution_id": execution.execution_id,
        "workflow_id": workflow_id,
        "status": execution.status.value,
        "results": execution.results,
        "errors": execution.errors,
        "duration": (
            (execution.completed_at - execution.started_at).total_seconds()
            if execution.completed_at and execution.started_at
            else 0
        ),
    }


# --- legacy execution routes (SDK contract) --------------------------------


@router.get("/api/v1/workflows/executions")
async def list_executions(
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """List active workflow executions."""
    require_permission(token, Permission.WORKFLOW_READ)
    executions = engine.list_executions()
    return {
        "executions": [_execution_summary(e) for e in executions],
        "total": len(executions),
    }


@router.get("/api/v1/workflows/executions/{execution_id}")
async def get_execution(
    execution_id: str,
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Get a workflow execution (active or completed history)."""
    require_permission(token, Permission.WORKFLOW_READ)
    execution = engine.get_execution(execution_id)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    return execution.model_dump()


@router.post("/api/v1/workflows/executions/{execution_id}/cancel")
async def cancel_execution(
    execution_id: str,
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Cancel a running workflow execution."""
    require_permission(token, Permission.WORKFLOW_DELETE)
    cancelled = engine.cancel_execution(execution_id)
    if not cancelled:
        raise HTTPException(status_code=404, detail="Execution not found or already completed")
    return {"status": "cancelled", "execution_id": execution_id}


@router.post("/api/v1/workflows/{workflow_id}/execute")
async def execute_workflow(
    workflow_id: str,
    workflow: WorkflowDefinition,
    engine: OrchestratorEngine = Depends(get_engine),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """
    Execute a workflow definition carried in the request body (SDK contract).

    The path id must match the body's ``workflow_id``.
    """
    require_permission(token, Permission.WORKFLOW_EXECUTE)
    if workflow.workflow_id != workflow_id:
        raise HTTPException(status_code=400, detail="Path workflow_id does not match body")

    execution = await engine.execute(workflow)
    get_audit_logger().log(
        "workflow_executed",
        token.sub,
        workflow_id,
        details={"execution_id": execution.execution_id},
    )
    return {
        "execution_id": execution.execution_id,
        "status": execution.status.value,
        "results": execution.results,
        "errors": execution.errors,
        "duration": (
            (execution.completed_at - execution.started_at).total_seconds()
            if execution.completed_at and execution.started_at
            else 0
        ),
    }


__all__ = ["router"]
