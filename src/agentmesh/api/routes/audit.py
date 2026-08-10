"""
AgentMesh API — Audit log routes (legacy SDK contract).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query

from agentmesh.security import AuditLogger, TokenPayload, get_audit_logger
from agentmesh.api.deps import get_current_user

router = APIRouter(tags=["audit"])


@router.get("/api/v1/audit")
async def get_audit_logs(
    subject: Optional[str] = Query(default=None),
    action: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    audit: AuditLogger = Depends(get_audit_logger),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Get audit log entries, optionally filtered by subject/action."""
    entries = audit.get_entries(limit=limit)

    if subject:
        entries = [e for e in entries if e["subject"] == subject]
    if action:
        entries = [e for e in entries if e["action"] == action]

    return {"entries": entries[-limit:], "total": len(entries)}


__all__ = ["router"]
