"""
AgentMesh Core Retry — Backoff helpers for flaky I/O.

Provides a single ``@retry`` decorator that works for both synchronous and
asynchronous callables, plus a reusable :class:`RetryPolicy` model that can be
loaded from configuration and shared between provider clients, the message bus
and sandbox drivers.
"""

from __future__ import annotations

import asyncio
import functools
import random
import time
from typing import Any, Callable, Iterable, Optional, Tuple, Type, TypeVar

import structlog
from pydantic import BaseModel, Field

from agentmesh.core.exceptions import (
    AgentMeshError,
    MessageBusError,
    ProviderError,
    SandboxError,
)

logger = structlog.get_logger("agentmesh.core.retry")

F = TypeVar("F", bound=Callable[..., Any])

#: Exceptions that are worth retrying by default.
DEFAULT_RETRYABLE: Tuple[Type[BaseException], ...] = (
    ConnectionError,
    TimeoutError,
    asyncio.TimeoutError,
    OSError,
    ProviderError,
    MessageBusError,
    SandboxError,
)


class RetryExhaustedError(AgentMeshError):
    """Raised when every retry attempt failed."""

    def __init__(self, message: str, attempts: int, last_error: str = "", **kwargs: Any):
        details = kwargs.pop("details", {})
        details.update({"attempts": attempts, "last_error": last_error})
        super().__init__(message, code="RETRY_EXHAUSTED", details=details, **kwargs)


class RetryPolicy(BaseModel):
    """Declarative retry configuration."""

    max_attempts: int = Field(default=3, ge=1)
    base_delay: float = Field(default=0.5, ge=0.0)
    max_delay: float = Field(default=30.0, ge=0.0)
    exponential_base: float = Field(default=2.0, ge=1.0)
    jitter: float = Field(default=0.1, ge=0.0, le=1.0)

    def delay_for(self, attempt: int) -> float:
        """
        Delay before ``attempt`` (1-based) is retried.

        Uses exponential backoff capped at ``max_delay`` with proportional
        jitter to avoid synchronized retry storms.
        """
        raw = self.base_delay * (self.exponential_base ** max(attempt - 1, 0))
        capped = min(raw, self.max_delay)
        if self.jitter:
            spread = capped * self.jitter
            capped = max(0.0, capped + random.uniform(-spread, spread))
        return capped


def default_policy() -> RetryPolicy:
    """Build a policy from the global message-bus retry configuration."""
    from agentmesh.core.config import get_config

    bus = get_config().message_bus
    return RetryPolicy(max_attempts=bus.retry_max_attempts, base_delay=bus.retry_backoff_base)


def retry(
    max_attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 30.0,
    exponential_base: float = 2.0,
    jitter: float = 0.1,
    retry_on: Iterable[Type[BaseException]] = DEFAULT_RETRYABLE,
    on_retry: Optional[Callable[[int, BaseException, float], None]] = None,
    policy: Optional[RetryPolicy] = None,
) -> Callable[[F], F]:
    """
    Retry decorator with exponential backoff.

    Works transparently on sync and async functions::

        @retry(max_attempts=5, base_delay=0.2)
        async def fetch(): ...
    """
    resolved = policy or RetryPolicy(
        max_attempts=max_attempts,
        base_delay=base_delay,
        max_delay=max_delay,
        exponential_base=exponential_base,
        jitter=jitter,
    )
    retryable = tuple(retry_on)

    def decorator(func: F) -> F:
        if asyncio.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                last_error: Optional[BaseException] = None
                for attempt in range(1, resolved.max_attempts + 1):
                    try:
                        return await func(*args, **kwargs)
                    except retryable as exc:
                        last_error = exc
                        if attempt >= resolved.max_attempts:
                            break
                        delay = resolved.delay_for(attempt)
                        logger.warning(
                            "retrying",
                            func=func.__qualname__,
                            attempt=attempt,
                            max_attempts=resolved.max_attempts,
                            delay=round(delay, 3),
                            error=str(exc),
                        )
                        if on_retry:
                            on_retry(attempt, exc, delay)
                        await asyncio.sleep(delay)
                raise RetryExhaustedError(
                    f"{func.__qualname__} failed after {resolved.max_attempts} attempts",
                    attempts=resolved.max_attempts,
                    last_error=str(last_error),
                ) from last_error

            return async_wrapper  # type: ignore[return-value]

        @functools.wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            last_error: Optional[BaseException] = None
            for attempt in range(1, resolved.max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except retryable as exc:
                    last_error = exc
                    if attempt >= resolved.max_attempts:
                        break
                    delay = resolved.delay_for(attempt)
                    logger.warning(
                        "retrying",
                        func=func.__qualname__,
                        attempt=attempt,
                        max_attempts=resolved.max_attempts,
                        delay=round(delay, 3),
                        error=str(exc),
                    )
                    if on_retry:
                        on_retry(attempt, exc, delay)
                    time.sleep(delay)
            raise RetryExhaustedError(
                f"{func.__qualname__} failed after {resolved.max_attempts} attempts",
                attempts=resolved.max_attempts,
                last_error=str(last_error),
            ) from last_error

        return sync_wrapper  # type: ignore[return-value]

    return decorator


async def retry_call(
    func: Callable[..., Any],
    *args: Any,
    policy: Optional[RetryPolicy] = None,
    retry_on: Iterable[Type[BaseException]] = DEFAULT_RETRYABLE,
    **kwargs: Any,
) -> Any:
    """Call an (async or sync) callable with retries, without decorating it."""
    resolved = policy or RetryPolicy()
    retryable = tuple(retry_on)
    last_error: Optional[BaseException] = None

    for attempt in range(1, resolved.max_attempts + 1):
        try:
            result = func(*args, **kwargs)
            if asyncio.iscoroutine(result):
                return await result
            return result
        except retryable as exc:
            last_error = exc
            if attempt >= resolved.max_attempts:
                break
            await asyncio.sleep(resolved.delay_for(attempt))

    raise RetryExhaustedError(
        f"{getattr(func, '__qualname__', func)} failed after {resolved.max_attempts} attempts",
        attempts=resolved.max_attempts,
        last_error=str(last_error),
    ) from last_error


class CircuitBreaker:
    """
    Simple circuit breaker used together with :func:`retry`.

    After ``failure_threshold`` consecutive failures the breaker opens and
    rejects calls for ``reset_timeout`` seconds, then allows a single probe.
    """

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"

    def __init__(self, failure_threshold: int = 5, reset_timeout: float = 30.0):
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self._failures = 0
        self._opened_at = 0.0
        self._state = self.CLOSED

    @property
    def state(self) -> str:
        if self._state == self.OPEN and (time.time() - self._opened_at) >= self.reset_timeout:
            self._state = self.HALF_OPEN
        return self._state

    def allow(self) -> bool:
        """Return True when a call may proceed."""
        return self.state != self.OPEN

    def record_success(self) -> None:
        self._failures = 0
        self._state = self.CLOSED

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._state = self.OPEN
            self._opened_at = time.time()
            logger.warning("circuit_breaker_opened", failures=self._failures)

    async def call(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Execute a callable through the breaker."""
        if not self.allow():
            raise AgentMeshError("Circuit breaker is open", code="CIRCUIT_OPEN")
        try:
            result = func(*args, **kwargs)
            if asyncio.iscoroutine(result):
                result = await result
        except Exception:
            self.record_failure()
            raise
        self.record_success()
        return result


__all__ = [
    "CircuitBreaker",
    "DEFAULT_RETRYABLE",
    "RetryExhaustedError",
    "RetryPolicy",
    "default_policy",
    "retry",
    "retry_call",
]
