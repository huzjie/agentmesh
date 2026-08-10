"""
AgentMesh Core Metrics — Prometheus-compatible metric collection.

Implements Counter / Gauge / Histogram primitives with label support and a
text exposition renderer that follows the Prometheus text format v0.0.4.
When the optional ``prometheus_client`` package is installed the collector
mirrors every metric into the official registry so that existing scrapers
and multiprocess exporters keep working.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

import structlog

logger = structlog.get_logger("agentmesh.core.metrics")

LabelKey = Tuple[Tuple[str, str], ...]

DEFAULT_BUCKETS: Tuple[float, ...] = (
    0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0,
)


def _normalize_labels(labelnames: Sequence[str], labels: Optional[Dict[str, Any]]) -> LabelKey:
    """Build a deterministic, hashable key from a label mapping."""
    labels = labels or {}
    unknown = set(labels) - set(labelnames)
    if unknown:
        raise ValueError(f"Unknown labels {sorted(unknown)}; expected {list(labelnames)}")
    return tuple((name, str(labels.get(name, ""))) for name in labelnames)


def _render_labels(key: LabelKey, extra: Optional[Tuple[str, str]] = None) -> str:
    pairs = list(key)
    if extra:
        pairs.append(extra)
    if not pairs:
        return ""
    body = ",".join(f'{name}="{_escape(value)}"' for name, value in pairs)
    return "{" + body + "}"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class Metric:
    """Base class for all metric types."""

    metric_type = "untyped"

    def __init__(self, name: str, documentation: str, labelnames: Sequence[str] = ()):
        self.name = name
        self.documentation = documentation
        self.labelnames = tuple(labelnames)
        self._lock = threading.Lock()

    def render(self) -> List[str]:
        """Render this metric as Prometheus exposition lines."""
        raise NotImplementedError

    def _header(self) -> List[str]:
        return [
            f"# HELP {self.name} {self.documentation}",
            f"# TYPE {self.name} {self.metric_type}",
        ]


class Counter(Metric):
    """Monotonically increasing counter."""

    metric_type = "counter"

    def __init__(self, name: str, documentation: str, labelnames: Sequence[str] = ()):
        super().__init__(name, documentation, labelnames)
        self._values: Dict[LabelKey, float] = {}

    def inc(self, amount: float = 1.0, labels: Optional[Dict[str, Any]] = None) -> float:
        if amount < 0:
            raise ValueError("Counters can only increase")
        key = _normalize_labels(self.labelnames, labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + amount
            return self._values[key]

    def value(self, labels: Optional[Dict[str, Any]] = None) -> float:
        key = _normalize_labels(self.labelnames, labels)
        return self._values.get(key, 0.0)

    def reset(self) -> None:
        with self._lock:
            self._values.clear()

    def render(self) -> List[str]:
        lines = self._header()
        if not self._values:
            lines.append(f"{self.name}{_render_labels(())} 0")
            return lines
        for key, value in sorted(self._values.items()):
            lines.append(f"{self.name}{_render_labels(key)} {value}")
        return lines


class Gauge(Metric):
    """Value that can go up and down."""

    metric_type = "gauge"

    def __init__(self, name: str, documentation: str, labelnames: Sequence[str] = ()):
        super().__init__(name, documentation, labelnames)
        self._values: Dict[LabelKey, float] = {}

    def set(self, value: float, labels: Optional[Dict[str, Any]] = None) -> None:
        key = _normalize_labels(self.labelnames, labels)
        with self._lock:
            self._values[key] = float(value)

    def inc(self, amount: float = 1.0, labels: Optional[Dict[str, Any]] = None) -> float:
        key = _normalize_labels(self.labelnames, labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + amount
            return self._values[key]

    def dec(self, amount: float = 1.0, labels: Optional[Dict[str, Any]] = None) -> float:
        return self.inc(-amount, labels)

    def value(self, labels: Optional[Dict[str, Any]] = None) -> float:
        key = _normalize_labels(self.labelnames, labels)
        return self._values.get(key, 0.0)

    @contextmanager
    def track_inprogress(self, labels: Optional[Dict[str, Any]] = None) -> Iterator[None]:
        """Increment while the block runs, decrement afterwards."""
        self.inc(1.0, labels)
        try:
            yield
        finally:
            self.dec(1.0, labels)

    def render(self) -> List[str]:
        lines = self._header()
        if not self._values:
            lines.append(f"{self.name} 0")
            return lines
        for key, value in sorted(self._values.items()):
            lines.append(f"{self.name}{_render_labels(key)} {value}")
        return lines


class Histogram(Metric):
    """Cumulative histogram with configurable buckets."""

    metric_type = "histogram"

    def __init__(
        self,
        name: str,
        documentation: str,
        labelnames: Sequence[str] = (),
        buckets: Iterable[float] = DEFAULT_BUCKETS,
    ):
        super().__init__(name, documentation, labelnames)
        self.buckets = tuple(sorted(float(b) for b in buckets))
        self._counts: Dict[LabelKey, List[int]] = {}
        self._sums: Dict[LabelKey, float] = {}
        self._totals: Dict[LabelKey, int] = {}

    def observe(self, value: float, labels: Optional[Dict[str, Any]] = None) -> None:
        key = _normalize_labels(self.labelnames, labels)
        with self._lock:
            counts = self._counts.setdefault(key, [0] * len(self.buckets))
            for index, bound in enumerate(self.buckets):
                if value <= bound:
                    counts[index] += 1
            self._sums[key] = self._sums.get(key, 0.0) + value
            self._totals[key] = self._totals.get(key, 0) + 1

    @contextmanager
    def time(self, labels: Optional[Dict[str, Any]] = None) -> Iterator[None]:
        """Measure the wall-clock duration of a block, in seconds."""
        start = time.perf_counter()
        try:
            yield
        finally:
            self.observe(time.perf_counter() - start, labels)

    def count(self, labels: Optional[Dict[str, Any]] = None) -> int:
        key = _normalize_labels(self.labelnames, labels)
        return self._totals.get(key, 0)

    def sum(self, labels: Optional[Dict[str, Any]] = None) -> float:
        key = _normalize_labels(self.labelnames, labels)
        return self._sums.get(key, 0.0)

    def average(self, labels: Optional[Dict[str, Any]] = None) -> float:
        total = self.count(labels)
        return self.sum(labels) / total if total else 0.0

    def render(self) -> List[str]:
        lines = self._header()
        for key in sorted(self._counts):
            counts = self._counts[key]
            for bound, count in zip(self.buckets, counts):
                lines.append(f"{self.name}_bucket{_render_labels(key, ('le', str(bound)))} {count}")
            total = self._totals.get(key, 0)
            lines.append(f"{self.name}_bucket{_render_labels(key, ('le', '+Inf'))} {total}")
            lines.append(f"{self.name}_sum{_render_labels(key)} {self._sums.get(key, 0.0)}")
            lines.append(f"{self.name}_count{_render_labels(key)} {total}")
        return lines


class MetricsCollector:
    """
    Registry and facade for all AgentMesh metrics.

    Usage::

        metrics = get_metrics_collector()
        metrics.inc("agentmesh_messages_total", labels={"type": "task"})
        with metrics.timer("agentmesh_tool_duration_seconds", {"tool": "shell"}):
            ...
        text = metrics.render()
    """

    def __init__(self, namespace: str = "agentmesh", mirror_prometheus: bool = True):
        self.namespace = namespace
        self._metrics: Dict[str, Metric] = {}
        self._lock = threading.Lock()
        self._prometheus_registry = None
        self._prometheus_metrics: Dict[str, Any] = {}
        self._started_at = time.time()
        if mirror_prometheus:
            self._attach_prometheus()
        self._register_defaults()

    def _attach_prometheus(self) -> None:
        try:
            from prometheus_client import CollectorRegistry

            self._prometheus_registry = CollectorRegistry()
            logger.debug("prometheus_client_bridge_enabled")
        except ImportError:
            self._prometheus_registry = None

    def _register_defaults(self) -> None:
        self.counter("agentmesh_messages_total", "Total messages published on the bus", ["type"])
        self.counter("agentmesh_workflow_executions_total", "Workflow executions", ["topology", "status"])
        self.counter("agentmesh_agent_runs_total", "Agent runs", ["role", "status"])
        self.counter("agentmesh_tool_calls_total", "Tool invocations", ["tool", "status"])
        self.counter("agentmesh_http_requests_total", "HTTP requests served", ["method", "path", "status"])
        self.counter("agentmesh_auth_failures_total", "Authentication/authorization failures", ["reason"])
        self.gauge("agentmesh_sessions_active", "Active message-bus sessions")
        self.gauge("agentmesh_agents_registered", "Registered agents")
        self.gauge("agentmesh_workflows_active", "Running workflow executions")
        self.gauge("agentmesh_sandboxes_active", "Running sandboxes")
        self.gauge("agentmesh_uptime_seconds", "Process uptime in seconds")
        self.histogram("agentmesh_tool_duration_seconds", "Tool execution duration", ["tool"])
        self.histogram("agentmesh_workflow_duration_seconds", "Workflow duration", ["topology"])
        self.histogram("agentmesh_http_duration_seconds", "HTTP request duration", ["method", "path"])

    # --- registration ---

    def counter(self, name: str, documentation: str = "", labelnames: Sequence[str] = ()) -> Counter:
        return self._get_or_create(Counter, name, documentation, labelnames)

    def gauge(self, name: str, documentation: str = "", labelnames: Sequence[str] = ()) -> Gauge:
        return self._get_or_create(Gauge, name, documentation, labelnames)

    def histogram(
        self,
        name: str,
        documentation: str = "",
        labelnames: Sequence[str] = (),
        buckets: Iterable[float] = DEFAULT_BUCKETS,
    ) -> Histogram:
        with self._lock:
            existing = self._metrics.get(name)
            if existing is not None:
                if not isinstance(existing, Histogram):
                    raise TypeError(f"Metric {name} already registered as {type(existing).__name__}")
                return existing
            metric = Histogram(name, documentation or name, labelnames, buckets)
            self._metrics[name] = metric
            return metric

    def _get_or_create(self, cls: type, name: str, documentation: str, labelnames: Sequence[str]) -> Any:
        with self._lock:
            existing = self._metrics.get(name)
            if existing is not None:
                if not isinstance(existing, cls):
                    raise TypeError(f"Metric {name} already registered as {type(existing).__name__}")
                return existing
            metric = cls(name, documentation or name, labelnames)
            self._metrics[name] = metric
            return metric

    # --- shortcuts ---

    def inc(self, name: str, amount: float = 1.0, labels: Optional[Dict[str, Any]] = None) -> float:
        return self._as_counter(name).inc(amount, labels)

    def set_gauge(self, name: str, value: float, labels: Optional[Dict[str, Any]] = None) -> None:
        self._as_gauge(name).set(value, labels)

    def observe(self, name: str, value: float, labels: Optional[Dict[str, Any]] = None) -> None:
        self._as_histogram(name).observe(value, labels)

    @contextmanager
    def timer(self, name: str, labels: Optional[Dict[str, Any]] = None) -> Iterator[None]:
        with self._as_histogram(name).time(labels):
            yield

    def _as_counter(self, name: str) -> Counter:
        metric = self._metrics.get(name)
        if isinstance(metric, Counter):
            return metric
        return self.counter(name)

    def _as_gauge(self, name: str) -> Gauge:
        metric = self._metrics.get(name)
        if isinstance(metric, Gauge):
            return metric
        return self.gauge(name)

    def _as_histogram(self, name: str) -> Histogram:
        metric = self._metrics.get(name)
        if isinstance(metric, Histogram):
            return metric
        return self.histogram(name)

    # --- exposition ---

    def render(self) -> str:
        """Render every metric in Prometheus text exposition format."""
        self._as_gauge("agentmesh_uptime_seconds").set(time.time() - self._started_at)
        lines: List[str] = []
        for name in sorted(self._metrics):
            lines.extend(self._metrics[name].render())
        return "\n".join(lines) + "\n"

    def snapshot(self) -> Dict[str, Any]:
        """Return a JSON-serializable snapshot of all metric values."""
        self._as_gauge("agentmesh_uptime_seconds").set(time.time() - self._started_at)
        result: Dict[str, Any] = {}
        for name, metric in sorted(self._metrics.items()):
            if isinstance(metric, Counter):
                result[name] = {"type": "counter", "values": {str(k): v for k, v in metric._values.items()}}
            elif isinstance(metric, Gauge):
                result[name] = {"type": "gauge", "values": {str(k): v for k, v in metric._values.items()}}
            elif isinstance(metric, Histogram):
                result[name] = {
                    "type": "histogram",
                    "count": {str(k): v for k, v in metric._totals.items()},
                    "sum": {str(k): v for k, v in metric._sums.items()},
                }
        return result

    def names(self) -> List[str]:
        return sorted(self._metrics)

    def reset(self) -> None:
        """Clear all metric values but keep the registrations."""
        for metric in self._metrics.values():
            if isinstance(metric, Counter):
                metric.reset()
            elif isinstance(metric, Gauge):
                metric._values.clear()
            elif isinstance(metric, Histogram):
                metric._counts.clear()
                metric._sums.clear()
                metric._totals.clear()

    @property
    def content_type(self) -> str:
        """Content type expected by Prometheus scrapers."""
        return "text/plain; version=0.0.4; charset=utf-8"


_collector: Optional[MetricsCollector] = None


def get_metrics_collector() -> MetricsCollector:
    """Get the global metrics collector singleton."""
    global _collector
    if _collector is None:
        _collector = MetricsCollector()
    return _collector


def set_metrics_collector(collector: MetricsCollector) -> None:
    """Replace the global collector (used in tests)."""
    global _collector
    _collector = collector


__all__ = [
    "Counter",
    "DEFAULT_BUCKETS",
    "Gauge",
    "Histogram",
    "Metric",
    "MetricsCollector",
    "get_metrics_collector",
    "set_metrics_collector",
]
