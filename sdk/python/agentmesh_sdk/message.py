"""
Message models and the :class:`MessageThread` helper.

:class:`Message` mirrors ``agentmesh.core.models.AgentMessage`` so
``message.to_payload()`` can be POSTed to ``/api/v1/messages``.

Note on routing: ``MessageBus._deliver_to_session`` looks the receiver up in
``_message_queues``, which is keyed by **session id**. So ``receiver_id`` must
be the *session* the target agent is listening on (for WebSocket clients that
is the ``session_id`` used in ``/ws/{session_id}``).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field

from .exceptions import ValidationError

__all__ = [
    "MessageType",
    "MessagePriority",
    "Message",
    "StreamedMessage",
    "MessageThread",
]


class MessageType(str, Enum):
    """Mirrors ``agentmesh.core.models.MessageType``."""

    TASK = "task"
    RESULT = "result"
    QUERY = "query"
    RESPONSE = "response"
    NOTIFICATION = "notification"
    HEARTBEAT = "heartbeat"
    HANDOFF = "handoff"
    ERROR = "error"


class MessagePriority(str, Enum):
    """Mirrors ``agentmesh.core.models.MessagePriority``."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


def _new_message_id() -> str:
    return f"msg-{uuid.uuid4().hex[:16]}"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Message(BaseModel):
    """
    A message on the AgentMesh bus.

    Field names match ``AgentMessage``: ``message_id, message_type, priority,
    sender_id, receiver_id, session_id, workflow_id, content, context_summary,
    reply_to, correlation_id, ttl, created_at, expires_at, metadata``.
    """

    model_config = ConfigDict(extra="ignore")

    message_id: str = Field(default_factory=_new_message_id)
    message_type: MessageType = MessageType.TASK
    priority: MessagePriority = MessagePriority.NORMAL
    sender_id: str
    #: ``None`` broadcasts to every registered session except the sender.
    receiver_id: Optional[str] = None
    session_id: Optional[str] = None
    workflow_id: Optional[str] = None
    content: Any = None
    context_summary: Optional[str] = None
    reply_to: Optional[str] = None
    correlation_id: Optional[str] = None
    ttl: int = 3600
    created_at: datetime = Field(default_factory=_utcnow)
    expires_at: Optional[datetime] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def to_payload(self) -> Dict[str, Any]:
        """JSON body for ``POST /api/v1/messages``."""
        return self.model_dump(mode="json")

    @classmethod
    def from_api(cls, data: Mapping[str, Any]) -> "Message":
        return cls.model_validate(dict(data))

    @property
    def is_broadcast(self) -> bool:
        return self.receiver_id is None

    def reply(
        self,
        content: Any,
        *,
        sender_id: Optional[str] = None,
        message_type: MessageType = MessageType.RESPONSE,
        priority: Optional[MessagePriority] = None,
    ) -> "Message":
        """Build a reply that keeps ``correlation_id`` and swaps sender/receiver."""
        if self.receiver_id is None and sender_id is None:
            raise ValidationError(
                "Cannot infer the replying agent from a broadcast message - pass sender_id"
            )
        return Message(
            message_type=message_type,
            priority=priority or self.priority,
            sender_id=sender_id or str(self.receiver_id),
            receiver_id=self.sender_id,
            session_id=self.session_id,
            workflow_id=self.workflow_id,
            content=content,
            reply_to=self.message_id,
            correlation_id=self.correlation_id or self.message_id,
            ttl=self.ttl,
        )

    def __str__(self) -> str:
        target = self.receiver_id or "*broadcast*"
        return f"{self.message_type.value:<12} {self.sender_id} -> {target}  {self.message_id}"


class StreamedMessage(BaseModel):
    """
    One frame received from ``WS /ws/{session_id}``.

    The server sends a flattened projection of ``AgentMessage``::

        {"type", "sender", "content", "message_id", "timestamp"}
    """

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    message_id: str
    message_type: MessageType = Field(alias="type")
    sender_id: str = Field(alias="sender")
    content: Any = None
    created_at: datetime = Field(alias="timestamp")

    @classmethod
    def from_frame(cls, frame: Mapping[str, Any]) -> "StreamedMessage":
        return cls.model_validate(dict(frame))

    def as_message(self, receiver_id: Optional[str] = None) -> Message:
        """Widen the WS frame back into a full :class:`Message`."""
        return Message(
            message_id=self.message_id,
            message_type=self.message_type,
            sender_id=self.sender_id,
            receiver_id=receiver_id,
            content=self.content,
            created_at=self.created_at,
        )

    def __str__(self) -> str:
        return f"{self.message_type.value:<12} from {self.sender_id}: {self.content!r}"


class MessageThread:
    """
    An ordered conversation between two or more agents.

    The thread keeps every message that shares a ``correlation_id`` (or that is
    linked through ``reply_to``) and can render an LLM-style transcript.

    >>> thread = MessageThread(participants=["sess-a", "sess-b"])
    >>> first = thread.post("sess-a", "sess-b", "Please summarise the report")
    >>> _ = thread.post_reply(first, "Done - 3 key findings", sender_id="sess-b")
    >>> len(thread)
    2
    >>> thread.last().content
    'Done - 3 key findings'
    """

    def __init__(
        self,
        thread_id: Optional[str] = None,
        participants: Optional[Iterable[str]] = None,
        messages: Optional[Iterable[Message]] = None,
    ) -> None:
        self.thread_id = thread_id or f"thread-{uuid.uuid4().hex[:12]}"
        self.participants: List[str] = list(participants or [])
        self._messages: List[Message] = list(messages or [])

    # --- container protocol ---------------------------------------------------

    def __len__(self) -> int:
        return len(self._messages)

    def __iter__(self) -> Iterator[Message]:
        return iter(self._messages)

    def __getitem__(self, index: int) -> Message:
        return self._messages[index]

    @property
    def messages(self) -> List[Message]:
        return list(self._messages)

    # --- mutation -------------------------------------------------------------

    def add(self, message: Message) -> Message:
        """Append an existing message and track its participants."""
        self._messages.append(message)
        for peer in (message.sender_id, message.receiver_id):
            if peer and peer not in self.participants:
                self.participants.append(peer)
        return message

    def post(
        self,
        sender_id: str,
        receiver_id: Optional[str],
        content: Any,
        *,
        message_type: MessageType = MessageType.TASK,
        priority: MessagePriority = MessagePriority.NORMAL,
        context_summary: Optional[str] = None,
        workflow_id: Optional[str] = None,
    ) -> Message:
        """Create, append and return a new message in this thread."""
        message = Message(
            message_type=message_type,
            priority=priority,
            sender_id=sender_id,
            receiver_id=receiver_id,
            content=content,
            context_summary=context_summary,
            workflow_id=workflow_id,
            correlation_id=self.thread_id,
        )
        return self.add(message)

    def post_reply(self, parent: Message, content: Any, *, sender_id: Optional[str] = None) -> Message:
        """Reply to a message already in (or related to) this thread."""
        reply = parent.reply(content, sender_id=sender_id)
        reply.correlation_id = self.thread_id
        return self.add(reply)

    def extend(self, messages: Iterable[Message]) -> "MessageThread":
        for message in messages:
            self.add(message)
        return self

    # --- queries --------------------------------------------------------------

    def last(self) -> Optional[Message]:
        return self._messages[-1] if self._messages else None

    def by_sender(self, sender_id: str) -> List[Message]:
        return [m for m in self._messages if m.sender_id == sender_id]

    def by_type(self, message_type: MessageType) -> List[Message]:
        return [m for m in self._messages if m.message_type == message_type]

    def pending_replies(self) -> List[Message]:
        """Messages that expect an answer but have not received one yet."""
        answered = {m.reply_to for m in self._messages if m.reply_to}
        return [
            m
            for m in self._messages
            if m.message_type in (MessageType.QUERY, MessageType.TASK, MessageType.HANDOFF)
            and m.message_id not in answered
        ]

    def transcript(self) -> str:
        """Human-readable transcript, one line per message."""
        lines = [f"Thread {self.thread_id} ({len(self._messages)} messages)"]
        for message in self._messages:
            stamp = message.created_at.strftime("%H:%M:%S")
            target = message.receiver_id or "*all*"
            lines.append(
                f"  [{stamp}] {message.sender_id} -> {target} "
                f"({message.message_type.value}): {message.content}"
            )
        return "\n".join(lines)

    def to_payloads(self) -> List[Dict[str, Any]]:
        """Every message as an API-ready payload."""
        return [m.to_payload() for m in self._messages]

    def __str__(self) -> str:
        return f"MessageThread({self.thread_id}, participants={self.participants}, messages={len(self)})"
