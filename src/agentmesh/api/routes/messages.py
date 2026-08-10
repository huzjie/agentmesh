"""
AgentMesh API — Messaging routes.

Provides:
- ``POST /messages`` — send (cross-session) messages on the bus.
- ``GET  /messages`` — retrieve stored messages, optionally filtered to a
  thread (session id, sender, receiver or correlation id).
- ``POST /api/v1/messages/handoff`` — task handoff (legacy SDK route).
- ``WS   /ws/{session_id}`` — real-time message streaming.

The WebSocket route consumes :func:`agentmesh.message_bus.get_message_bus`
(the same singleton started by the server lifespan).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import structlog
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect

from agentmesh.core.models import AgentMessage, SessionInfo
from agentmesh.message_bus import MessageBus, get_message_bus
from agentmesh.security import TokenPayload, get_audit_logger
from agentmesh.api.deps import get_broker, get_current_user

logger = structlog.get_logger("agentmesh.api.messages")

router = APIRouter(tags=["messages"])


@router.post("/messages")
@router.post("/api/v1/messages")
async def send_message(
    message: AgentMessage,
    bus: MessageBus = Depends(get_broker),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Send a message via the message bus."""
    message_id = await bus.send(message)
    get_audit_logger().log("message_sent", token.sub, message.message_id, result="success")
    return {"message_id": message_id, "status": "sent"}


@router.get("/messages")
async def list_messages(
    thread: Optional[str] = Query(default=None, description="Session/thread to filter by"),
    limit: int = Query(default=100, ge=1, le=1000),
    bus: MessageBus = Depends(get_broker),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """List stored messages, optionally filtered to a thread."""
    store = getattr(bus, "_message_store", {})
    messages: List[Dict[str, Any]] = []

    for message in store.values():
        if thread and not _matches_thread(message, thread):
            continue
        messages.append(message.model_dump(mode="json"))

    messages.sort(key=lambda m: m.get("created_at") or "")
    return {"messages": messages[-limit:], "total": len(messages)}


def _matches_thread(message: AgentMessage, thread: str) -> bool:
    return any(
        candidate == thread
        for candidate in (
            message.session_id,
            message.sender_id,
            message.receiver_id,
            message.correlation_id,
        )
        if candidate
    )


@router.post("/api/v1/messages/handoff")
async def handoff_task(
    from_session: str,
    to_session: str,
    content: Dict[str, Any],
    context_summary: str = "",
    bus: MessageBus = Depends(get_broker),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Hand off a task from one agent session to another (cross-session)."""
    message = await bus.handoff(from_session, to_session, content, context_summary)
    get_audit_logger().log("handoff", token.sub, f"{from_session}->{to_session}")
    return {"message_id": message.message_id, "status": "handoff_sent"}


@router.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str) -> None:
    """WebSocket endpoint for real-time message streaming."""
    await websocket.accept()

    bus = get_message_bus()
    logger.info("websocket_connected", session_id=session_id)

    try:
        # Register a temporary session if not already present.
        if bus.is_running and bus.get_session(session_id) is None:
            temp_session = SessionInfo(session_id=session_id, agent_id=f"ws-{session_id}")
            await bus.register_session(temp_session)

        async for message in bus.receive_stream(session_id):
            await websocket.send_json({
                "type": message.message_type.value,
                "sender": message.sender_id,
                "receiver": message.receiver_id,
                "content": message.content,
                "message_id": message.message_id,
                "session_id": message.session_id,
                "timestamp": message.created_at.isoformat(),
            })

    except WebSocketDisconnect:
        logger.info("websocket_disconnected", session_id=session_id)
    except Exception as exc:  # noqa: BLE001 - socket errors are non-fatal
        logger.error("websocket_error", session_id=session_id, error=str(exc))
    finally:
        if bus.is_running and bus.get_session(session_id) is not None:
            await bus.unregister_session(session_id)


__all__ = ["router"]
