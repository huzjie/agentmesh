"""
AgentMesh Logging — Structured logging with structlog.

Provides JSON-formatted structured logs with request tracing support.
"""

from __future__ import annotations

import logging
import sys
from typing import Any, Dict

import structlog


def configure_logging(
    level: str = "INFO",
    json_format: bool = True,
    add_processors: bool = True,
) -> None:
    """Configure structured logging for AgentMesh."""

    timestamper = structlog.processors.TimeStamper(fmt="iso")

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
    ]

    if json_format:
        shared_processors.append(structlog.processors.format_exc_info)

    if add_processors:
        shared_processors.extend([
            structlog.dev.set_exc_info,
            structlog.processors.UnicodeDecoder(),
        ])

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Configure standard logging
    formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.dev.ConsoleRenderer() if not json_format else structlog.processors.JSONRenderer(),
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Quiet noisy libraries
    for lib in ("httpx", "urllib3", "asyncio", "aiosqlite", "websockets"):
        logging.getLogger(lib).setLevel(logging.WARNING)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Get a structured logger for a module."""
    return structlog.get_logger(name)


class LogContext:
    """Context manager for adding structured context to logs."""

    def __init__(self, **kwargs: Any):
        self.kwargs = kwargs
        self._token = None

    def __enter__(self):
        self._token = structlog.contextvars.bind_contextvars(**self.kwargs)
        return self

    def __exit__(self, *args):
        if self._token:
            structlog.contextvars.unbind_contextvars(*self.kwargs.keys())
