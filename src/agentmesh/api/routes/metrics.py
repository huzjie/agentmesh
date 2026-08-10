"""
AgentMesh API — Prometheus metrics route.

Renders the global :class:`~agentmesh.core.metrics.MetricsCollector` in the
Prometheus text exposition format (the default).  Clients that prefer JSON —
e.g. the ``agentmesh-sdk``'s ``get_metrics()`` — may pass ``?format=json`` or
send an ``Accept: application/json`` header.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response

from agentmesh.core.metrics import get_metrics_collector

router = APIRouter(tags=["metrics"])


@router.get("/metrics")
async def metrics(request: Request, format: Optional[str] = Query(default=None)) -> Response:
    """
    Expose metrics for Prometheus scraping.

    Defaults to the Prometheus text exposition format.  ``format=json`` (or an
    ``Accept: application/json`` header) returns a JSON snapshot instead.
    """
    collector = get_metrics_collector()

    output_format = format
    if output_format is None:
        accept = request.headers.get("accept", "")
        if "application/json" in accept:
            output_format = "json"
        else:
            output_format = "prometheus"

    if output_format == "json":
        return JSONResponse(content=collector.snapshot())

    return Response(content=collector.render(), media_type=collector.content_type)


__all__ = ["router"]
