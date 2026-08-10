"""
AgentMesh HTTP Client Tool — httpx-based GET/POST requests.

Provides two registered tools:

- ``web_fetch`` — GET a URL and return up to ``output_limit`` characters,
  matching the historical ``web_fetch`` built-in.
- ``http_request`` — generic GET/POST with optional headers / JSON body.

Responses are truncated to keep tool output LLM-friendly.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import httpx
import structlog

from agentmesh.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

logger = structlog.get_logger("agentmesh.tools.http_client")

_DEFAULT_PARAMETERS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "url": {"type": "string", "description": "URL to request"},
        "method": {"type": "string", "description": "HTTP method", "enum": ["GET", "POST"], "default": "GET"},
        "headers": {"type": "object", "description": "Extra request headers"},
        "json": {"type": "object", "description": "JSON body for POST"},
        "data": {"type": "string", "description": "Raw body for POST"},
        "timeout": {"type": "integer", "description": "Timeout in seconds", "default": 30},
    },
    "required": ["url"],
}


class HttpClientTool(BaseTool):
    """
    Make an HTTP GET or POST request via httpx.

    Parameters
    ----------
    url : str
        Target URL.
    method : str, optional
        ``"GET"`` or ``"POST"``.
    headers : dict, optional
        Extra request headers.
    json : dict, optional
        JSON body (POST only).
    data : str, optional
        Raw body (POST only).
    timeout : int, optional
        Request timeout in seconds.
    """

    name = "http_request"
    description = "Make an HTTP GET or POST request"
    parameters: Dict[str, Any] = _DEFAULT_PARAMETERS
    required_permissions = [ToolPermission.TOOL_EXECUTE]
    timeout = 30

    def __init__(
        self,
        *,
        method: str = "GET",
        output_limit: int = 5000,
        name: Optional[str] = None,
        description: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(name=name, description=description, **kwargs)
        self._method = method.upper()
        self._output_limit = output_limit

    async def run(self, params: Dict[str, Any], context: Optional[ToolContext] = None) -> ToolResult:
        url = str(params.get("url", "")).strip()
        if not url:
            return ToolResult(success=False, output="Error: No URL provided")

        method = str(params.get("method") or self._method).upper()
        if method not in ("GET", "POST"):
            return ToolResult(success=False, output=f"Error: Unsupported method: {method}")

        timeout = max(1.0, min(float(params.get("timeout") or self.timeout), 120.0))

        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                headers = params.get("headers") or None
                if method == "GET":
                    response = await client.get(url, headers=headers)
                else:
                    response = await client.post(
                        url,
                        headers=headers,
                        json=params.get("json"),
                        data=params.get("data"),
                    )
        except httpx.HTTPError as exc:
            return ToolResult(success=False, output=f"Error fetching {url}: {exc}", error=str(exc))

        content = response.text[: self._output_limit]
        return ToolResult(
            success=response.status_code < 400,
            output=content,
            metadata={"status_code": response.status_code, "url": str(response.url)},
        )


__all__ = ["HttpClientTool"]
