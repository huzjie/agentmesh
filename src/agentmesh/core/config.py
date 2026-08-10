"""
AgentMesh Configuration System.

Loads configuration from YAML files with environment variable interpolation.
Supports hierarchical config: defaults -> environment -> overrides.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000
    workers: int = 4
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])


class DatabaseConfig(BaseModel):
    url: str = "postgresql+asyncpg://agentmesh:agentmesh@localhost:5432/agentmesh"
    pool_size: int = 20
    max_overflow: int = 10
    echo: bool = False


class RedisConfig(BaseModel):
    url: str = "redis://localhost:6379/0"
    channel_prefix: str = "agentmesh"


class MessageBusConfig(BaseModel):
    backend: str = "redis"
    max_message_size: int = 1048576
    default_ttl: int = 3600
    retry_max_attempts: int = 3
    retry_backoff_base: float = 1.0


class DockerSandboxConfig(BaseModel):
    image: str = "agentmesh/sandbox:latest"
    network: str = "agentmesh-net"
    memory_limit: str = "512m"
    cpu_limit: float = 1.0
    timeout: int = 300


class ProcessSandboxConfig(BaseModel):
    timeout: int = 120
    max_memory_mb: int = 512


class SandboxConfig(BaseModel):
    default_runtime: str = "docker"
    docker: DockerSandboxConfig = Field(default_factory=DockerSandboxConfig)
    process: ProcessSandboxConfig = Field(default_factory=ProcessSandboxConfig)


class OrchestratorConfig(BaseModel):
    default_topology: str = "sequential"
    max_agents_per_workflow: int = 50
    workflow_timeout: int = 3600
    auto_retry: bool = True
    max_retries: int = 3


class JWTConfig(BaseModel):
    secret_key: str = "change-me-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7


class APIKeyConfig(BaseModel):
    enabled: bool = True
    header_name: str = "X-API-Key"


class RateLimitConfig(BaseModel):
    enabled: bool = True
    requests_per_minute: int = 100


class AuditConfig(BaseModel):
    enabled: bool = True
    log_all_tool_calls: bool = True


class SecurityConfig(BaseModel):
    jwt: JWTConfig = Field(default_factory=JWTConfig)
    api_key: APIKeyConfig = Field(default_factory=APIKeyConfig)
    rate_limit: RateLimitConfig = Field(default_factory=RateLimitConfig)
    audit: AuditConfig = Field(default_factory=AuditConfig)


class ProviderEntry(BaseModel):
    api_base: str = ""
    api_key: str = ""
    default_model: str = ""


class CustomProviderConfig(BaseModel):
    enabled: bool = True
    allow_arbitrary_endpoints: bool = False


class ProvidersConfig(BaseModel):
    openai: ProviderEntry = Field(default_factory=ProviderEntry)
    anthropic: ProviderEntry = Field(default_factory=ProviderEntry)
    deepseek: ProviderEntry = Field(default_factory=ProviderEntry)
    gemini: ProviderEntry = Field(default_factory=ProviderEntry)
    qwen: ProviderEntry = Field(default_factory=ProviderEntry)
    zhipu: ProviderEntry = Field(default_factory=ProviderEntry)
    kimi: ProviderEntry = Field(default_factory=ProviderEntry)
    minimax: ProviderEntry = Field(default_factory=ProviderEntry)
    ollama: ProviderEntry = Field(default_factory=ProviderEntry)
    local: ProviderEntry = Field(default_factory=ProviderEntry)
    custom: CustomProviderConfig = Field(default_factory=CustomProviderConfig)


class VectorStoreConfig(BaseModel):
    enabled: bool = True
    backend: str = "pgvector"
    embedding_dim: int = 1536


class SessionConfig(BaseModel):
    max_history_tokens: int = 128000
    summarize_threshold: int = 64000


class CrossSessionConfig(BaseModel):
    enabled: bool = True
    max_shared_context_tokens: int = 8000


class MemoryConfig(BaseModel):
    backend: str = "postgresql"
    vector_store: VectorStoreConfig = Field(default_factory=VectorStoreConfig)
    session: SessionConfig = Field(default_factory=SessionConfig)
    cross_session: CrossSessionConfig = Field(default_factory=CrossSessionConfig)


class PrometheusConfig(BaseModel):
    enabled: bool = True
    port: int = 9090


class TracingConfig(BaseModel):
    enabled: bool = True
    exporter: str = "otlp"
    endpoint: str = "http://localhost:4317"


class HealthCheckConfig(BaseModel):
    interval: int = 30
    timeout: int = 10


class MonitoringConfig(BaseModel):
    prometheus: PrometheusConfig = Field(default_factory=PrometheusConfig)
    tracing: TracingConfig = Field(default_factory=TracingConfig)
    health_check: HealthCheckConfig = Field(default_factory=HealthCheckConfig)


class AppConfig(BaseModel):
    name: str = "AgentMesh"
    version: str = "1.0.0"
    environment: str = "production"
    debug: bool = False
    log_level: str = "INFO"


class AgentMeshConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTMESH_", env_nested_delimiter="__")

    app: AppConfig = Field(default_factory=AppConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    redis: RedisConfig = Field(default_factory=RedisConfig)
    message_bus: MessageBusConfig = Field(default_factory=MessageBusConfig)
    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)
    orchestrator: OrchestratorConfig = Field(default_factory=OrchestratorConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    providers: ProvidersConfig = Field(default_factory=ProvidersConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    monitoring: MonitoringConfig = Field(default_factory=MonitoringConfig)


_ENV_VAR_PATTERN = re.compile(r"\$\{([^}]+)\}")


def _interpolate_env_vars(value: Any) -> Any:
    """Recursively replace ${VAR} patterns with environment variables."""
    if isinstance(value, str):
        def _replace(m: re.Match) -> str:
            return os.environ.get(m.group(1), m.group(0))
        return _ENV_VAR_PATTERN.sub(_replace, value)
    elif isinstance(value, dict):
        return {k: _interpolate_env_vars(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [_interpolate_env_vars(item) for item in value]
    return value


def load_config(config_path: Optional[str] = None) -> AgentMeshConfig:
    """
    Load configuration from YAML file(s) and environment variables.

    Priority (lowest to highest):
    1. config/default.yaml
    2. config/{AGENTMESH_ENV}.yaml
    3. AGENTMESH_* environment variables
    """
    config_dir = Path(__file__).parent.parent.parent.parent / "config"
    raw: Dict[str, Any] = {}

    # Load default config
    default_path = config_dir / "default.yaml"
    if default_path.exists():
        with open(default_path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

    # Load environment-specific config
    env = os.environ.get("AGENTMESH_ENV", "")
    if env:
        env_path = config_dir / f"{env}.yaml"
        if env_path.exists():
            with open(env_path, "r", encoding="utf-8") as f:
                env_config = yaml.safe_load(f) or {}
                _deep_merge(raw, env_config)

    # Load custom config path
    if config_path:
        custom_path = Path(config_path)
        if custom_path.exists():
            with open(custom_path, "r", encoding="utf-8") as f:
                custom_config = yaml.safe_load(f) or {}
                _deep_merge(raw, custom_config)

    # Interpolate environment variables
    raw = _interpolate_env_vars(raw)

    return AgentMeshConfig(**raw)


def _deep_merge(base: Dict, override: Dict) -> None:
    """Recursively merge override into base dict in-place."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value


# Global config singleton
_config: Optional[AgentMeshConfig] = None


def get_config() -> AgentMeshConfig:
    """Get the global configuration singleton."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def set_config(config: AgentMeshConfig) -> None:
    """Set the global configuration singleton (for testing)."""
    global _config
    _config = config
