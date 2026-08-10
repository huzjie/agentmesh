# AgentMesh Dockerfile — Multi-stage build for minimal image size

# ---- Stage 1: Builder ----
FROM python:3.12-slim AS builder

WORKDIR /app

# Install build dependencies
RUN pip install --no-cache-dir hatchling

# Copy project files
COPY pyproject.toml .
COPY src/ src/

# Build wheel
RUN python -m hatchling build

# ---- Stage 2: Runtime ----
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="AgentMesh"
LABEL org.opencontainers.image.description="Enterprise Multi-Agent Cross-Session Collaboration Platform"
LABEL org.opencontainers.image.version="1.0.0"
LABEL org.opencontainers.image.licenses="Apache-2.0"

WORKDIR /app

# Install runtime dependencies
RUN pip install --no-cache-dir \
    pydantic>=2.0 pydantic-settings>=2.0 httpx>=0.27 \
    fastapi>=0.115 uvicorn[standard]>=0.30 \
    websockets>=13.0 redis>=5.0 \
    sqlalchemy>=2.0 asyncpg>=0.29 alembic>=1.13 \
    cryptography>=43.0 pyjwt>=2.9 tenacity>=9.0 \
    structlog>=24.0 prometheus-client>=0.20 \
    opentelemetry-api>=1.27 opentelemetry-sdk>=1.27 \
    pyyaml>=6.0 rich>=13.0 typer>=0.12 jinja2>=3.1 \
    aiofiles>=24.0 python-multipart>=0.0.12

# Copy wheel from builder
COPY --from=builder /app/dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm /tmp/*.whl

# Copy config
COPY config/ config/

# Create non-root user
RUN useradd --create-home --shell /bin/bash agentmesh
USER agentmesh

# Create data directories
RUN mkdir -p /home/agentmesh/data/logs /home/agentmesh/data/projects

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

ENTRYPOINT ["python", "-m", "agentmesh.api.server"]
