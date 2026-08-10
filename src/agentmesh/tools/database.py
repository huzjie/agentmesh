"""
AgentMesh Database Tool — read-only SQL access via sqlite3.

Connections are opened in SQLite read-only URI mode (``mode=ro``) so the
database file can never be modified, and the statement itself is rejected
unless it is a read-only query (``SELECT`` / ``WITH`` / ``PRAGMA`` /
``EXPLAIN``).  Results are returned as a list of row dicts, capped by
``limit``.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

import structlog

from agentmesh.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

logger = structlog.get_logger("agentmesh.tools.database")

#: Statements allowed by the tool (all read-only).
_READ_ONLY_RE = re.compile(r"^\s*(select|with|pragma|explain)\b", re.IGNORECASE)

_PARAMETERS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "Read-only SQL query (SELECT/WITH/PRAGMA/EXPLAIN)"},
        "database": {"type": "string", "description": "Path to the SQLite database file"},
        "limit": {"type": "integer", "description": "Maximum number of rows to return", "default": 100},
    },
    "required": ["query"],
}


class DatabaseTool(BaseTool):
    """
    Run a read-only SQL query against a SQLite database.

    Parameters
    ----------
    query : str
        Read-only SQL query.
    database : str, optional
        Path to the SQLite database file.  May also be supplied when
        constructing the tool as a default.
    limit : int, optional
        Maximum rows to return (default 100).
    """

    name = "database_query"
    description = "Run a read-only SQL query against a SQLite database"
    parameters: Dict[str, Any] = _PARAMETERS
    required_permissions = [ToolPermission.TOOL_EXECUTE]
    timeout = 30

    def __init__(
        self,
        *,
        database_path: Optional[str] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(name=name, description=description, **kwargs)
        self._database_path = database_path

    async def run(self, params: Dict[str, Any], context: Optional[ToolContext] = None) -> ToolResult:
        query = str(params.get("query", "")).strip()
        if not query:
            return ToolResult(success=False, output="Error: No query provided")

        if not _READ_ONLY_RE.match(query):
            return ToolResult(success=False, output="Error: Only read-only queries (SELECT/WITH/PRAGMA/EXPLAIN) are allowed")

        db_path = str(params.get("database") or self._database_path or "")
        if not db_path:
            return ToolResult(success=False, output="Error: No database path provided")

        limit = max(1, min(int(params.get("limit") or 100), 1000))
        if re.search(r"\blimit\b", query, re.IGNORECASE) is None:
            query = f"{query} LIMIT {limit}"

        try:
            # Run the query in a thread so a slow query never blocks the loop.
            rows = await self._execute(db_path, query)
        except sqlite3.Error as exc:
            return ToolResult(success=False, output=f"Database error: {exc}", error=str(exc))
        except OSError as exc:
            return ToolResult(success=False, output=f"Database error: {exc}", error=str(exc))

        return ToolResult(success=True, output=rows, metadata={"rows": len(rows)})

    async def _execute(self, db_path: str, query: str) -> List[Dict[str, Any]]:
        import asyncio

        def _run() -> List[Dict[str, Any]]:
            uri = Path(db_path).resolve().as_uri() + "?mode=ro"
            connection = sqlite3.connect(uri, uri=True, timeout=5.0)
            try:
                connection.row_factory = sqlite3.Row
                cursor = connection.execute(query)
                return [dict(row) for row in cursor.fetchall()]
            finally:
                connection.close()

        return await asyncio.to_thread(_run)


__all__ = ["DatabaseTool"]
