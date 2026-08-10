"""
AgentMesh Message Router — Rule-based delivery targeting.

The router turns an :class:`AgentMessage` into a concrete list of destination
session ids. It supports four rule kinds:

- ``direct``   — exact receiver id match
- ``topic``    — glob match against ``metadata["topic"]``
- ``pattern``  — glob match against the receiver id (``worker-*``)
- ``type``     — match on :class:`MessageType`

Multiple targets can share a rule; the configured :class:`LoadBalancer`
decides which of them receives the message (all, round-robin, or least-busy).
"""

from __future__ import annotations

import fnmatch
import itertools
from enum import Enum
from typing import Callable, Dict, Iterable, List, Optional, Sequence

import structlog
from pydantic import BaseModel, Field

from agentmesh.core.models import AgentMessage, MessagePriority, MessageType
from agentmesh.message_bus.broker import MessageBus

logger = structlog.get_logger("agentmesh.message_bus.router")

Predicate = Callable[[AgentMessage], bool]


class RuleKind(str, Enum):
    DIRECT = "direct"
    TOPIC = "topic"
    PATTERN = "pattern"
    TYPE = "type"


class BalanceStrategy(str, Enum):
    ALL = "all"
    ROUND_ROBIN = "round_robin"
    FIRST = "first"


class RoutingRule(BaseModel):
    """A single routing rule evaluated against every message."""

    rule_id: str
    kind: RuleKind = RuleKind.PATTERN
    match: str = "*"
    targets: List[str] = Field(default_factory=list)
    strategy: BalanceStrategy = BalanceStrategy.ALL
    priority: int = 100
    message_types: List[MessageType] = Field(default_factory=list)
    min_priority: Optional[MessagePriority] = None
    enabled: bool = True
    metadata: Dict[str, str] = Field(default_factory=dict)

    def matches(self, message: AgentMessage) -> bool:
        """Return True when this rule applies to the message."""
        if not self.enabled:
            return False
        if self.message_types and message.message_type not in self.message_types:
            return False
        if self.min_priority and not _priority_at_least(message.priority, self.min_priority):
            return False

        if self.kind is RuleKind.DIRECT:
            return message.receiver_id == self.match
        if self.kind is RuleKind.TOPIC:
            topic = str(message.metadata.get("topic", ""))
            return bool(topic) and fnmatch.fnmatchcase(topic, self.match)
        if self.kind is RuleKind.PATTERN:
            receiver = message.receiver_id or ""
            return fnmatch.fnmatchcase(receiver, self.match)
        if self.kind is RuleKind.TYPE:
            return message.message_type.value == self.match
        return False


_PRIORITY_ORDER: Dict[MessagePriority, int] = {
    MessagePriority.LOW: 0,
    MessagePriority.NORMAL: 1,
    MessagePriority.HIGH: 2,
    MessagePriority.CRITICAL: 3,
}


def _priority_at_least(actual: MessagePriority, minimum: MessagePriority) -> bool:
    return _PRIORITY_ORDER[actual] >= _PRIORITY_ORDER[minimum]


class LoadBalancer:
    """Chooses which targets of a rule actually receive a message."""

    def __init__(self) -> None:
        self._cursors: Dict[str, itertools.count] = {}

    def select(self, rule: RoutingRule) -> List[str]:
        if not rule.targets:
            return []
        if rule.strategy is BalanceStrategy.ALL:
            return list(rule.targets)
        if rule.strategy is BalanceStrategy.FIRST:
            return [rule.targets[0]]
        cursor = self._cursors.setdefault(rule.rule_id, itertools.count())
        index = next(cursor) % len(rule.targets)
        return [rule.targets[index]]

    def reset(self) -> None:
        self._cursors.clear()


class MessageRouter:
    """
    Resolves message destinations and (optionally) performs delivery.

    Usage::

        router = MessageRouter(bus)
        router.add_rule(RoutingRule(rule_id="reviewers", kind=RuleKind.TOPIC,
                                    match="review.*", targets=["sess-a", "sess-b"],
                                    strategy=BalanceStrategy.ROUND_ROBIN))
        delivered = await router.dispatch(message)
    """

    def __init__(self, bus: Optional[MessageBus] = None, fallback_to_receiver: bool = True):
        self._bus = bus
        self._rules: List[RoutingRule] = []
        self._predicates: Dict[str, Predicate] = {}
        self._balancer = LoadBalancer()
        self._fallback_to_receiver = fallback_to_receiver
        self._routed = 0
        self._unrouted = 0

    # --- rule management ---

    def add_rule(self, rule: RoutingRule, predicate: Optional[Predicate] = None) -> RoutingRule:
        """Register a rule; higher ``priority`` values are evaluated first."""
        self._rules = [r for r in self._rules if r.rule_id != rule.rule_id]
        self._rules.append(rule)
        self._rules.sort(key=lambda r: r.priority, reverse=True)
        if predicate is not None:
            self._predicates[rule.rule_id] = predicate
        logger.info("routing_rule_added", rule_id=rule.rule_id, kind=rule.kind.value, match=rule.match)
        return rule

    def add_direct_route(self, receiver_id: str, target: str) -> RoutingRule:
        """Shorthand for an exact receiver-id route."""
        return self.add_rule(
            RoutingRule(rule_id=f"direct:{receiver_id}", kind=RuleKind.DIRECT, match=receiver_id, targets=[target])
        )

    def add_topic_route(
        self,
        topic_pattern: str,
        targets: Sequence[str],
        strategy: BalanceStrategy = BalanceStrategy.ALL,
    ) -> RoutingRule:
        """Shorthand for a topic-based route."""
        return self.add_rule(
            RoutingRule(
                rule_id=f"topic:{topic_pattern}",
                kind=RuleKind.TOPIC,
                match=topic_pattern,
                targets=list(targets),
                strategy=strategy,
            )
        )

    def add_pattern_route(
        self,
        pattern: str,
        targets: Sequence[str],
        strategy: BalanceStrategy = BalanceStrategy.ROUND_ROBIN,
    ) -> RoutingRule:
        """Shorthand for an agent-id glob route."""
        return self.add_rule(
            RoutingRule(
                rule_id=f"pattern:{pattern}",
                kind=RuleKind.PATTERN,
                match=pattern,
                targets=list(targets),
                strategy=strategy,
            )
        )

    def remove_rule(self, rule_id: str) -> bool:
        before = len(self._rules)
        self._rules = [r for r in self._rules if r.rule_id != rule_id]
        self._predicates.pop(rule_id, None)
        return len(self._rules) < before

    def rules(self) -> List[RoutingRule]:
        return list(self._rules)

    def clear(self) -> None:
        self._rules.clear()
        self._predicates.clear()
        self._balancer.reset()

    # --- routing ---

    def route(self, message: AgentMessage) -> List[str]:
        """
        Resolve destination session ids for a message.

        Rules are evaluated in priority order and their targets accumulated.
        When no rule matches and ``fallback_to_receiver`` is enabled, the
        message's own ``receiver_id`` is used.
        """
        destinations: List[str] = []
        for rule in self._rules:
            if not rule.matches(message):
                continue
            predicate = self._predicates.get(rule.rule_id)
            if predicate is not None and not predicate(message):
                continue
            for target in self._balancer.select(rule):
                if target not in destinations:
                    destinations.append(target)

        if not destinations and self._fallback_to_receiver and message.receiver_id:
            destinations.append(message.receiver_id)

        if destinations:
            self._routed += 1
        else:
            self._unrouted += 1
        return destinations

    def explain(self, message: AgentMessage) -> List[Dict[str, object]]:
        """Debug helper: which rules matched and what they contributed."""
        trace: List[Dict[str, object]] = []
        for rule in self._rules:
            matched = rule.matches(message)
            predicate = self._predicates.get(rule.rule_id)
            predicate_ok = matched and (predicate is None or predicate(message))
            trace.append(
                {
                    "rule_id": rule.rule_id,
                    "kind": rule.kind.value,
                    "match": rule.match,
                    "matched": matched,
                    "predicate_passed": predicate_ok,
                    "targets": rule.targets,
                }
            )
        return trace

    async def dispatch(self, message: AgentMessage) -> List[str]:
        """
        Route and deliver a message through the bus.

        Returns the session ids the message was delivered to. Broadcast
        messages (no destinations resolved, no receiver) are sent as-is so the
        bus performs its own fan-out.
        """
        if self._bus is None:
            raise RuntimeError("MessageRouter was created without a MessageBus; use route() instead")

        destinations = self.route(message)
        if not destinations:
            await self._bus.send(message)
            return []

        delivered: List[str] = []
        for destination in destinations:
            clone = message.model_copy(deep=True)
            clone.receiver_id = destination
            await self._bus.send(clone)
            delivered.append(destination)
        return delivered

    def stats(self) -> Dict[str, int]:
        return {
            "rules": len(self._rules),
            "routed": self._routed,
            "unrouted": self._unrouted,
        }


def build_default_router(bus: Optional[MessageBus] = None, worker_sessions: Iterable[str] = ()) -> MessageRouter:
    """
    Build a router preloaded with the platform's conventional routes.

    - ``system.*`` topics go to the orchestrator session
    - ``worker-*`` receivers are round-robined across the given worker sessions
    - HANDOFF messages always reach their explicit receiver
    """
    router = MessageRouter(bus)
    workers = list(worker_sessions)
    router.add_topic_route("system.*", ["orchestrator"])
    if workers:
        router.add_pattern_route("worker-*", workers, strategy=BalanceStrategy.ROUND_ROBIN)
    router.add_rule(
        RoutingRule(
            rule_id="handoff-passthrough",
            kind=RuleKind.TYPE,
            match=MessageType.HANDOFF.value,
            targets=[],
            priority=200,
        )
    )
    return router


__all__ = [
    "BalanceStrategy",
    "LoadBalancer",
    "MessageRouter",
    "Predicate",
    "RoutingRule",
    "RuleKind",
    "build_default_router",
]
