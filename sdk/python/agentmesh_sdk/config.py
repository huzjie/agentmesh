"""
SDK configuration loading.

Configuration can be supplied three ways (highest priority first):

1. explicit keyword arguments to :class:`~agentmesh_sdk.client.AgentMeshClient`
2. a plain ``dict``  -> :meth:`ClientConfig.from_dict`
3. environment variables -> :meth:`ClientConfig.from_env`

Environment variables (prefix ``AGENTMESH_``)::

    AGENTMESH_BASE_URL        default http://localhost:8000
    AGENTMESH_API_KEY         sent as the X-API-Key header
    AGENTMESH_API_KEY_HEADER  default X-API-Key (matches security.api_key.header_name)
    AGENTMESH_TOKEN           JWT, sent as "Authorization: Bearer <token>"
    AGENTMESH_TIMEOUT         seconds, default 60
    AGENTMESH_MAX_RETRIES     retries for connection errors / 5xx, default 2
    AGENTMESH_RETRY_BACKOFF   base seconds for exponential backoff, default 0.5
    AGENTMESH_VERIFY_SSL      1/0, true/false, default true
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Mapping, Optional

from .exceptions import ConfigurationError

__all__ = ["ClientConfig", "DEFAULT_BASE_URL", "ENV_PREFIX", "load_config"]

DEFAULT_BASE_URL = "http://localhost:8000"
ENV_PREFIX = "AGENTMESH_"

_TRUE = {"1", "true", "yes", "on", "y"}
_FALSE = {"0", "false", "no", "off", "n"}


def _as_bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    raise ConfigurationError(f"{name} must be a boolean-like value, got {value!r}")


def _as_float(value: Any, name: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"{name} must be a number, got {value!r}") from exc


def _as_int(value: Any, name: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"{name} must be an integer, got {value!r}") from exc


@dataclass
class ClientConfig:
    """Connection settings for :class:`~agentmesh_sdk.client.AgentMeshClient`."""

    base_url: str = DEFAULT_BASE_URL
    api_key: Optional[str] = None
    api_key_header: str = "X-API-Key"
    token: Optional[str] = None
    timeout: float = 60.0
    max_retries: int = 2
    retry_backoff: float = 0.5
    verify_ssl: bool = True
    headers: Dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.base_url:
            raise ConfigurationError("base_url must not be empty")
        self.base_url = self.base_url.rstrip("/")
        if "://" not in self.base_url:
            raise ConfigurationError(
                f"base_url must include a scheme (http:// or https://), got {self.base_url!r}"
            )
        if self.timeout <= 0:
            raise ConfigurationError(f"timeout must be > 0, got {self.timeout}")
        if self.max_retries < 0:
            raise ConfigurationError(f"max_retries must be >= 0, got {self.max_retries}")
        if self.retry_backoff < 0:
            raise ConfigurationError(f"retry_backoff must be >= 0, got {self.retry_backoff}")

    # --- construction helpers -------------------------------------------------

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None, prefix: str = ENV_PREFIX) -> "ClientConfig":
        """Build a config from environment variables."""
        source = os.environ if env is None else env

        def get(name: str) -> Optional[str]:
            value = source.get(f"{prefix}{name}")
            return value if value not in (None, "") else None

        raw: Dict[str, Any] = {}
        if (v := get("BASE_URL")) is not None:
            raw["base_url"] = v
        if (v := get("API_KEY")) is not None:
            raw["api_key"] = v
        if (v := get("API_KEY_HEADER")) is not None:
            raw["api_key_header"] = v
        if (v := get("TOKEN")) is not None:
            raw["token"] = v
        if (v := get("TIMEOUT")) is not None:
            raw["timeout"] = _as_float(v, f"{prefix}TIMEOUT")
        if (v := get("MAX_RETRIES")) is not None:
            raw["max_retries"] = _as_int(v, f"{prefix}MAX_RETRIES")
        if (v := get("RETRY_BACKOFF")) is not None:
            raw["retry_backoff"] = _as_float(v, f"{prefix}RETRY_BACKOFF")
        if (v := get("VERIFY_SSL")) is not None:
            raw["verify_ssl"] = _as_bool(v, f"{prefix}VERIFY_SSL")

        return cls(**raw)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ClientConfig":
        """Build a config from a plain mapping, ignoring unknown keys."""
        known = {f for f in cls.__dataclass_fields__}
        unknown = set(data) - known
        if unknown:
            raise ConfigurationError(
                f"Unknown configuration keys: {sorted(unknown)}. Allowed: {sorted(known)}"
            )

        raw = dict(data)
        if "timeout" in raw:
            raw["timeout"] = _as_float(raw["timeout"], "timeout")
        if "max_retries" in raw:
            raw["max_retries"] = _as_int(raw["max_retries"], "max_retries")
        if "retry_backoff" in raw:
            raw["retry_backoff"] = _as_float(raw["retry_backoff"], "retry_backoff")
        if "verify_ssl" in raw:
            raw["verify_ssl"] = _as_bool(raw["verify_ssl"], "verify_ssl")
        if "headers" in raw and raw["headers"] is not None:
            raw["headers"] = {str(k): str(v) for k, v in dict(raw["headers"]).items()}
        return cls(**raw)

    def merge(self, **overrides: Any) -> "ClientConfig":
        """Return a copy with non-``None`` overrides applied."""
        clean = {k: v for k, v in overrides.items() if v is not None}
        if not clean:
            return replace(self)
        merged = {**self.to_dict(), **clean}
        return ClientConfig.from_dict(merged)

    # --- output ---------------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {
            "base_url": self.base_url,
            "api_key": self.api_key,
            "api_key_header": self.api_key_header,
            "token": self.token,
            "timeout": self.timeout,
            "max_retries": self.max_retries,
            "retry_backoff": self.retry_backoff,
            "verify_ssl": self.verify_ssl,
            "headers": dict(self.headers),
        }

    def build_headers(self) -> Dict[str, str]:
        """HTTP headers for every request, including auth."""
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        headers.update(self.headers)
        if self.api_key:
            headers[self.api_key_header] = self.api_key
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    @property
    def ws_base_url(self) -> str:
        """WebSocket origin derived from ``base_url`` (http -> ws, https -> wss)."""
        if self.base_url.startswith("https://"):
            return "wss://" + self.base_url[len("https://") :]
        if self.base_url.startswith("http://"):
            return "ws://" + self.base_url[len("http://") :]
        return self.base_url

    def __repr__(self) -> str:  # keep secrets out of logs
        masked_key = "***" if self.api_key else None
        masked_token = "***" if self.token else None
        return (
            f"ClientConfig(base_url={self.base_url!r}, api_key={masked_key!r}, "
            f"token={masked_token!r}, timeout={self.timeout}, max_retries={self.max_retries})"
        )


def load_config(
    source: Optional[Mapping[str, Any]] = None,
    *,
    use_env: bool = True,
    **overrides: Any,
) -> ClientConfig:
    """
    Load a :class:`ClientConfig` from env vars and/or a mapping.

    >>> load_config({"base_url": "http://api.internal:8000"}, use_env=False).base_url
    'http://api.internal:8000'
    """
    config = ClientConfig.from_env() if use_env else ClientConfig()
    if source:
        config = config.merge(**dict(source))
    return config.merge(**overrides)
