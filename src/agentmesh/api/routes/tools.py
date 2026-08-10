"""
AgentMesh API — Tool discovery and execution routes.

``POST /tools/{tool_name}/execute`` passes a :class:`ToolContext` built from
the authenticated caller so the registry can enforce each tool's
``required_permissions``.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from agentmesh.core.exceptions import AgentMeshError, ToolExecutionError
from agentmesh.security import Permission, TokenPayload, get_audit_logger
from agentmesh.tools import ToolContext, ToolRegistry
from agentmesh.api.deps import get_current_user, get_registry, require_permission

router = APIRouter(tags=["tools"])


@router.get("/tools")
@router.get("/api/v1/tools")
async def list_tools(
    registry: ToolRegistry = Depends(get_registry),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """List all available tools."""
    tools = [
        {"name": definition.name, "description": definition.description}
        for definition in registry.list_definitions()
    ]
    return {"tools": tools, "total": len(tools)}


@router.post("/tools/{tool_name}/execute")
@router.post("/api/v1/tools/{tool_name}/execute")
async def execute_tool(
    tool_name: str,
    params: Dict[str, Any],
    registry: ToolRegistry = Depends(get_registry),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Execute a tool with the caller's permissions attached."""
    require_permission(token, Permission.TOOL_EXECUTE)

    context = ToolContext(
        agent_id=token.sub,
        user_id=token.sub,
        permissions=list(token.permissions),
    )
    try:
        result = await registry.execute(tool_name, params, context=context)
    except ToolExecutionError as exc:
        raise HTTPException(status_code=400, detail={"error": exc.code, "message": exc.message})
    except AgentMeshError as exc:
        raise HTTPException(status_code=403, detail={"error": exc.code, "message": exc.message})

    get_audit_logger().log_tool_call(token.sub, tool_name, params, "success")
    return {"tool": tool_name, "result": result}


__all__ = ["router"]
