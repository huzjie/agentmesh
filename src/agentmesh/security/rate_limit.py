"""
AgentMesh Rate Limiting — per-key request budget enforcement.

Implements a 60-second sliding-window limiter keyed by an arbitrary subject
(user id, API key id, tenant, session id...).  Each key owns an independent
budget of ``requests_per_minute`` requests; hits older than the window are
dropped before the budget is tested.

Re-exported from :mod:`agentmesh.security` so the public API is unchanged.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional

import structlog

from agentmesh.core.config import get_config
from agentmesh.core.exceptions import RateLimitError

logger = structlog.get_logger("agentmesh.security.rate_limit")

#: Width of the sliding window, in seconds.
WINDOW_SECONDS = 60


class RateLimiter:
    """
    Simple in-memory sliding-window rate limiter.

    Usage::

        limiter = RateLimiter()
        limiter.check("tenant-a")          # allowed while under budget
        limiter.check("tenant-a")          # raises RateLimitError when exhausted
    """

    def __init__(self) -> None:
        self._config = get_config().security.rate_limit
        self._windows: Dict[str, List[float]] = {}

    def check(self, key: str) -> None:
        """
        Check if the rate limit is exceeded for ``key``.

        Raises :class:`~agentmesh.core.exceptions.RateLimitError` when the key
        has already consumed its budget within the current window.
        """
        if not self._config.enabled:
            return

        now = time.time()
        window_start = now - WINDOW_SECONDS

        # Clean old entries
        if key in self._windows:
            self._windows[key] = [t for t in self._windows[key] if t > window_start]
        else:
            self._windows[key] = []

        if len(self._windows[key]) >= self._config.requests_per_minute:
            raise RateLimitError(
                f"Rate limit exceeded: {self._config.requests_per_minute} requests per minute",
                retry_after=WINDOW_SECONDS,
            )

        self._windows[key].append(now)

    def remaining(self, key: str) -> int:
        """How many more requests ``key`` may send before hitting the budget."""
        if not self._config.enabled:
            return -1
        window_start = time.time() - WINDOW_SECONDS
        hits = [t for t in self._windows.get(key, []) if t > window_start]
        return max(0, self._config.requests_per_minute - len(hits))

    def reset(self, key: Optional[str] = None) -> None:
        """Drop recorded hits for one key (or for every key when ``None``)."""
        if key is None:
            self._windows.clear()
        else:
            self._windows.pop(key, None)


# Global singleton
_rate_limiter: Optional[RateLimiter] = None


def get_rate_limiter() -> RateLimiter:
    """Return the process-wide :class:`RateLimiter`, creating it on first use."""
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = RateLimiter()
    return _rate_limiter


def set_rate_limiter(limiter: Optional[RateLimiter]) -> None:
    """Override (or reset with ``None``) the process-wide rate limiter."""
    global _rate_limiter
    _rate_limiter = limiter


__all__ = [
    "WINDOW_SECONDS",
    "RateLimiter",
    "get_rate_limiter",
    "set_rate_limiter",
]
