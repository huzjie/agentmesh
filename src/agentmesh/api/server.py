"""
AgentMesh API Server — FastAPI app factory and run entry point.

The application is assembled by :func:`create_app` (middleware, exception
handlers and the aggregated route tree from :mod:`agentmesh.api.routes`); a
module-level ``app`` instance is created so it can be launched with::

    uvicorn agentmesh.api.server:app

The lifespan starts the message bus, the orchestrator engine, the provider
registry and the tool registry, and publishes them on ``app.state`` where the
:mod:`agentmesh.api.deps` read them from.
"""

from __future__ import annotations

import os

import structlog
import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agentmesh.core.config import get_config, load_config
from agentmesh.core.exceptions import (
    AgentMeshError,
    AuthenticationError,
    AuthorizationError,
    RateLimitError,
)
from agentmesh.core.logging import configure_logging
from agentmesh.message_bus import get_message_bus
from agentmesh.orchestrator.engine import OrchestratorEngine
from agentmesh.providers import ProviderRegistry
from agentmesh.tools import get_tool_registry
from agentmesh.api.routes import router as api_router

logger = structlog.get_logger("agentmesh.api.server")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown."""
    config = load_config()
    configure_logging(level=config.app.log_level)
    app.state.config = config

    # Message bus (singleton shared with the WebSocket route)
    bus = get_message_bus()
    await bus.start()
    app.state.message_bus = bus

    # Orchestrator engine (WorkflowOrchestrator + scheduler + telemetry)
    engine = OrchestratorEngine(bus)
    await engine.start()
    app.state.engine = engine

    # Providers
    provider_registry = ProviderRegistry()
    await provider_registry.initialize()
    app.state.provider_registry = provider_registry

    # Tools
    app.state.tool_registry = get_tool_registry()

    logger.info("agentmesh_api_started", version=config.app.version)

    yield

    # Shutdown
    await engine.stop(drain=True)
    await provider_registry.close_all()
    await bus.stop()
    logger.info("agentmesh_api_stopped")


def create_app() -> FastAPI:
    """Build and configure the AgentMesh FastAPI application."""
    app = FastAPI(
        title="AgentMesh API",
        description="Enterprise Multi-Agent Cross-Session Collaboration Platform",
        version=get_config().app.version,
        lifespan=lifespan,
    )

    # CORS
    config = get_config()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.server.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- exception handlers ------------------------------------------------ #

    @app.exception_handler(AgentMeshError)
    async def agentmesh_exception_handler(request: Request, exc: AgentMeshError):
        return JSONResponse(
            status_code=400,
            content={"error": exc.code, "message": exc.message, "details": exc.details},
        )

    @app.exception_handler(AuthenticationError)
    async def authentication_exception_handler(request: Request, exc: AuthenticationError):
        return JSONResponse(
            status_code=401,
            content={"error": exc.code, "message": exc.message},
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(AuthorizationError)
    async def authorization_exception_handler(request: Request, exc: AuthorizationError):
        return JSONResponse(
            status_code=403,
            content={"error": exc.code, "message": exc.message},
        )

    @app.exception_handler(RateLimitError)
    async def rate_limit_exception_handler(request: Request, exc: RateLimitError):
        retry_after = exc.details.get("retry_after", 60)
        return JSONResponse(
            status_code=429,
            content={"error": exc.code, "message": exc.message, "retry_after": retry_after},
            headers={"Retry-After": str(retry_after)},
        )

    # --- routes ------------------------------------------------------------ #
    app.include_router(api_router)

    return app


# Module-level application so ``uvicorn agentmesh.api.server:app`` works.
app = create_app()


def main() -> None:
    """Run the AgentMesh API server."""
    host = os.environ.get("AGENTMESH_HOST", "0.0.0.0")
    port = int(os.environ.get("AGENTMESH_PORT", "8000"))
    workers = int(os.environ.get("AGENTMESH_WORKERS", "1"))
    reload = os.environ.get("AGENTMESH_RELOAD", "").lower() in ("1", "true", "yes")

    print(f"Starting AgentMesh API server on {host}:{port}")
    uvicorn.run(
        "agentmesh.api.server:app",
        host=host,
        port=port,
        workers=workers,
        reload=reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
