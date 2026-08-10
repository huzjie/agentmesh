"""
AgentMesh Audit Logging — append-only, tamper-evident audit trail.

Every event is appended to an in-memory list and chained into a SHA-256 hash
chain: each entry stores ``prev_hash`` (the hash of its predecessor) and its
own ``hash`` computed over the whole entry.  ``verify_chain`` replays the
chain and reports the first tampered index, so any modification or reordering
of past entries is detectable.

Re-exported from :mod:`agentmesh.security` so the public API is unchanged.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

import structlog

from agentmesh.core.config import get_config

logger = structlog.get_logger("agentmesh.security.audit")


class AuditLogger:
    """Append-only audit log with hash-chain tamper evidence."""

    def __init__(self) -> None:
        self._config = get_config().security.audit
        self._entries: List[Dict[str, Any]] = []
        self._tail_hash: Optional[str] = None

    def log(
        self,
        action: str,
        subject: str,
        resource: str = "",
        details: Optional[Dict[str, Any]] = None,
        result: str = "success",
    ) -> None:
        """Append an audit event to the trail."""
        if not self._config.enabled:
            return

        entry: Dict[str, Any] = {
            "timestamp": datetime.utcnow().isoformat(),
            "action": action,
            "subject": subject,
            "resource": resource,
            "details": details or {},
            "result": result,
            "prev_hash": self._tail_hash or "",
            "hash": "",
        }
        entry["hash"] = self._hash_entry(entry)
        self._tail_hash = entry["hash"]
        self._entries.append(entry)
        logger.info("audit", action=action, subject=subject, resource=resource, result=result)

    def log_tool_call(self, agent_id: str, tool_name: str, params: Dict, result: str) -> None:
        """Log a tool call (if configured)."""
        if self._config.log_all_tool_calls:
            self.log(
                action="tool_call",
                subject=agent_id,
                resource=tool_name,
                details={"params": params},
                result=result,
            )

    def get_entries(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get the most recent audit entries as a detached list."""
        if limit <= 0:
            limit = len(self._entries)
        return self._entries[-limit:]

    def query(
        self,
        subject: Optional[str] = None,
        action: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Query audit entries with optional filters."""
        results = self._entries
        if subject:
            results = [e for e in results if e["subject"] == subject]
        if action:
            results = [e for e in results if e["action"] == action]
        if since:
            results = [e for e in results if datetime.fromisoformat(e["timestamp"]) >= since]
        return results

    # ------------------------------------------------------------------ #
    # hash chain / tamper evidence
    # ------------------------------------------------------------------ #

    @staticmethod
    def _hash_entry(entry: Dict[str, Any]) -> str:
        """SHA-256 over the canonical JSON form of an entry (minus its own hash)."""
        payload = {key: value for key, value in entry.items() if key != "hash"}
        canonical = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    def verify_chain(self) -> bool:
        """Return True when every entry's hash and linkage is intact."""
        prev = ""
        for entry in self._entries:
            if entry.get("prev_hash", "") != prev:
                return False
            if entry.get("hash", "") != self._hash_entry(entry):
                return False
            prev = entry.get("hash", "")
        return True

    def tampered_indices(self) -> List[int]:
        """Indices of entries whose hash/link no longer matches the chain."""
        bad: List[int] = []
        prev = ""
        for index, entry in enumerate(self._entries):
            if entry.get("prev_hash", "") != prev or entry.get("hash", "") != self._hash_entry(entry):
                bad.append(index)
            prev = entry.get("hash", "")
        return bad


# Global singleton
_audit_logger: Optional[AuditLogger] = None


def get_audit_logger() -> AuditLogger:
    """Return the process-wide :class:`AuditLogger`, creating it on first use."""
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AuditLogger()
    return _audit_logger


def set_audit_logger(logger_: Optional[AuditLogger]) -> None:
    """Override (or reset with ``None``) the process-wide audit logger."""
    global _audit_logger
    _audit_logger = logger_


__all__ = [
    "AuditLogger",
    "get_audit_logger",
    "set_audit_logger",
]
