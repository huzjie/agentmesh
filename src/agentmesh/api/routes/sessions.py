"""
AgentMesh API — Session discovery routes (legacy SDK contract).

``GET /api/v1/sessions`` lists every registered bus session;
``GET /api/v1/sessions/{session_id}/peers`` implements the ListAgents pattern.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends

from agentmesh.message_bus import MessageBus
from agentmesh.security import TokenPayload
from agentmesh.api.deps import get_broker, get_current_user

router = APIRouter(tags=["sessions"])


@router.get("/api/v1/sessions")
async def list_sessions(
    bus: MessageBus = Depends(get_broker),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """List all active bus sessions."""
    sessions = [
        {
            "session_id": session.session_id,
            "agent_id": session.agent_id,
            "status": session.status.value,
            "created_at": session.created_at.isoformat(),
            "last_active": session.last_active.isoformat(),
        }
        for session in bus.sessions()
    ]
    return {"sessions": sessions, "total": len(sessions)}


@router.get("/api/v1/sessions/{session_id}/peers")
async def list_peers(
    session_id: str,
    bus: MessageBus = Depends(get_broker),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """List reachable peer agents for a session (ListAgents pattern)."""
    peers = await bus.list_agents(session_id)
    return {
        "peers": [
            {
                "session_id": peer.session_id,
                "agent_id": peer.agent_id,
                "status": peer.status.value,
            }
            for peer in peers
        ],
        "total": len(peers),
    }


__all__ = ["router"]
