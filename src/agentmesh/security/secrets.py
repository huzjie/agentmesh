"""
AgentMesh Secrets — environment / KEYS-file secret loading and redaction.

:class:`SecretManager` loads secrets from three sources in increasing priority:

1. ``AGENTMESH_*`` environment variables (``AGENTMESH_OPENAI_API_KEY`` becomes
   ``openai_api_key``).
2. Well-known secret-named environment variables (``OPENAI_API_KEY``, ...).
3. A ``keys.env`` / ``.env`` file on disk (``KEY=VALUE`` lines).

It also provides ``redact`` / ``redact_dict`` helpers so secrets never leak
into logs or audit entries.

Re-exported from :mod:`agentmesh.security` so it is importable as
``from agentmesh.security import SecretManager``.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import structlog

logger = structlog.get_logger("agentmesh.security.secrets")

#: Name patterns that indicate a value is sensitive.
_SECRET_KEY_PATTERN = re.compile(
    r"(?i)(api[_-]?key|secret|token|password|passwd|credential|authorization|private[_-]?key|access[_-]?key)"
)

#: Candidate key files, in order of preference.
_KEY_FILE_CANDIDATES = (".env", "keys.env", "config/keys.env")


class SecretManager:
    """
    Loads secrets from env vars and key files, and redacts them for logs.

    Usage::

        secrets = get_secret_manager()
        api_key = secrets.get("openai_api_key")
        safe = secrets.redact_dict({"api_key": "sk-...", "note": "hello"})
    """

    def __init__(
        self,
        env_prefix: str = "AGENTMESH_",
        keys_path: Optional[str] = None,
        load_key_files: bool = True,
    ) -> None:
        self._env_prefix = env_prefix
        self._secrets: Dict[str, str] = {}
        self._load_env()
        if load_key_files:
            self._load_key_files(keys_path)
        logger.info("secret_manager_initialized", count=len(self._secrets))

    # ------------------------------------------------------------------ #
    # loading
    # ------------------------------------------------------------------ #

    def _load_env(self) -> None:
        for name, value in os.environ.items():
            if self._env_prefix and name.startswith(self._env_prefix):
                key = name[len(self._env_prefix):].lower()
                self._secrets[key] = value
        # Fall back to bare well-known secret names (e.g. OPENAI_API_KEY).
        for name, value in os.environ.items():
            if name.startswith(self._env_prefix):
                continue
            if _SECRET_KEY_PATTERN.search(name):
                self._secrets.setdefault(name.lower(), value)

    def _load_key_files(self, keys_path: Optional[str]) -> None:
        candidates: List[Path] = []
        if keys_path:
            candidates.append(Path(keys_path))
        cwd = Path.cwd()
        candidates.extend(cwd / name for name in _KEY_FILE_CANDIDATES)

        for candidate in candidates:
            if candidate.is_file():
                try:
                    self._parse_key_file(candidate)
                except OSError as exc:  # pragma: no cover - permissions etc.
                    logger.warning("key_file_unreadable", path=str(candidate), error=str(exc))

    def _parse_key_file(self, path: Path) -> None:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            self._secrets[name.strip().lower()] = value.strip().strip('"').strip("'")

    # ------------------------------------------------------------------ #
    # access
    # ------------------------------------------------------------------ #

    def get(self, name: str, default: str = "") -> str:
        """Return a secret by name (case- and separator-insensitive)."""
        key = name.lower().replace("-", "_")
        return self._secrets.get(key, default)

    def get_secret(self, name: str, default: str = "") -> str:
        """Alias for :meth:`get`."""
        return self.get(name, default)

    def has(self, name: str) -> bool:
        key = name.lower().replace("-", "_")
        return key in self._secrets

    def set(self, name: str, value: str) -> None:
        """Store a secret at runtime (e.g. injected by an operator)."""
        self._secrets[name.lower().replace("-", "_")] = value

    def all(self) -> Dict[str, str]:
        """Copy of every loaded secret (use with care — includes raw values)."""
        return dict(self._secrets)

    def list_keys(self) -> List[str]:
        """Names of the loaded secrets, sorted."""
        return sorted(self._secrets)

    def clear(self) -> None:
        self._secrets.clear()

    # ------------------------------------------------------------------ #
    # redaction
    # ------------------------------------------------------------------ #

    def redact(self, value: Any) -> str:
        """
        Mask a sensitive value for logging.

        Short values become ``***``; longer ones keep their first and last
        characters: ``"sk-abcdef"`` -> ``"sk-...ef"``.
        """
        text = str(value)
        if not text:
            return ""
        if len(text) < 5:
            return "***"
        if len(text) <= 8:
            return f"{text[:2]}...{text[-1]}"
        return f"{text[:3]}...{text[-2:]}"

    def redact_value(self, value: Any) -> str:
        """Alias for :meth:`redact`."""
        return self.redact(value)

    def redact_dict(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Deep-redact any value whose key looks like a secret."""
        redacted: Dict[str, Any] = {}
        for key, value in data.items():
            if _SECRET_KEY_PATTERN.search(str(key)):
                redacted[key] = self.redact(value)
            elif isinstance(value, dict):
                redacted[key] = self.redact_dict(value)
            elif isinstance(value, list):
                redacted[key] = [
                    self.redact_dict(item) if isinstance(item, dict) else item for item in value
                ]
            else:
                redacted[key] = value
        return redacted


# Global singleton
_secret_manager: Optional[SecretManager] = None


def get_secret_manager() -> SecretManager:
    """Return the process-wide :class:`SecretManager`, creating it on first use."""
    global _secret_manager
    if _secret_manager is None:
        _secret_manager = SecretManager()
    return _secret_manager


def set_secret_manager(manager: Optional[SecretManager]) -> None:
    """Override (or reset with ``None``) the process-wide secret manager."""
    global _secret_manager
    _secret_manager = manager


__all__ = [
    "SecretManager",
    "get_secret_manager",
    "set_secret_manager",
]
