#!/usr/bin/env python3
"""
Web dashboard demo — launch the AgentMesh API server and open the dashboard.

This shows how to embed the API server inside your own process instead of
running ``python -m agentmesh.api.server`` as a separate command. It:

1. Imports the FastAPI ``app`` from ``agentmesh.api``.
2. Starts it on a free port with :mod:`uvicorn` (in a background task).
3. Waits for the server to accept connections, then hits ``/health``.
4. Prints the dashboard URLs so you can open them in a browser.

The dashboard itself is a single static page served by the API (the same
``index.html`` the server returns at ``/``), so you can inspect agents,
tools, providers, metrics and the live message bus from the browser.

Run it directly (no external server required)::

    python examples/web_dashboard_demo.py

It serves for ~20 seconds, then shuts down. Pass ``--keep-open`` to stay up
until you press Ctrl-C.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import urljoin

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))

import httpx
import uvicorn
from agentmesh.api import app


def _wait_until_ready(base_url: str, timeout: float = 10.0) -> bool:
    """Poll /health until the server answers or we time out."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with httpx.Client(timeout=1.0) as client:
                resp = client.get(urljoin(base_url, "/health"))
                if resp.status_code == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.25)
    return False


async def main() -> int:
    parser = argparse.ArgumentParser(description="Launch the AgentMesh dashboard")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host")
    parser.add_argument("--port", type=int, default=8000, help="Bind port")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser")
    parser.add_argument(
        "--keep-open",
        action="store_true",
        help="Keep serving until Ctrl-C (default: auto-shutdown after 20s)",
    )
    args = parser.parse_args()

    base_url = f"http://{args.host}:{args.port}"

    # Configure uvicorn to bind the requested host/port.
    config = uvicorn.Config(app, host=args.host, port=args.port, log_level="warning")
    server = uvicorn.Server(config)

    # Run the server as a background task so we can probe it from this coroutine.
    server_task = asyncio.create_task(server.serve())

    print(f"Starting AgentMesh API server on {base_url} ...")
    if not _wait_until_ready(base_url):
        print("ERROR: server did not become ready in time.")
        server.should_exit = True
        return 1

    with httpx.Client(timeout=5.0) as client:
        health = client.get(urljoin(base_url, "/health")).json()

    print(f"  status    : {health.get('status')} v{health.get('version')}")
    print(f"  sessions  : {health.get('message_bus')}")
    print("\nDashboard is live:")
    print(f"  API docs  : {urljoin(base_url, '/docs')}")
    print(f"  OpenAPI   : {urljoin(base_url, '/openapi.json')}")
    print(f"  Health    : {urljoin(base_url, '/health')}")
    print(f"  Metrics   : {urljoin(base_url, '/metrics')}")
    print(f"  Agents    : {urljoin(base_url, '/api/v1/agents')}")
    print(f"  Dashboard : {base_url}/")

    if not args.no_browser:
        try:
            webbrowser.open(base_url + "/")
            print("\n(Opened the dashboard in your default browser.)")
        except Exception:
            print("\n(Could not open a browser automatically — open the URL above.)")

    if args.keep_open:
        print("\nServing... press Ctrl-C to stop.")
        try:
            await server_task
        except asyncio.CancelledError:
            pass
    else:
        print("\nServing for 20 seconds, then shutting down...")
        await asyncio.sleep(20)
        server.should_exit = True
        await server_task

    print("Server stopped.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        raise SystemExit(0)
