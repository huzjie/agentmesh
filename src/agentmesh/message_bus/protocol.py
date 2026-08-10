"""
AgentMesh Message Bus Protocol — Wire format for agent messages.

Defines the versioned :class:`Envelope` that wraps every payload placed on the
bus, a pluggable :class:`MessageCodec` abstraction, and length-prefixed framing
helpers for stream transports (TCP, WebSocket binary frames, Redis streams).

Frame layout::

    +--------+---------+-------------------+
    | magic  | length  | envelope payload  |
    | 2 bytes| 4 bytes | <length> bytes    |
    +--------+---------+-------------------+
"""

from __future__ import annotations

import gzip
import hashlib
import struct
import uuid
from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional, Tuple

import structlog
from pydantic import BaseModel, Field

from agentmesh.core.exceptions import MessageBusError
from agentmesh.core.models import AgentMessage
from agentmesh.core.serialization import dumps, loads

logger = structlog.get_logger("agentmesh.message_bus.protocol")

#: Wire protocol version, bumped on breaking envelope changes.
PROTOCOL_VERSION = 1

#: Magic bytes identifying an AgentMesh frame ("AM").
FRAME_MAGIC = b"AM"

#: Header size: 2 bytes magic + 4 bytes big-endian length.
HEADER_SIZE = 6

#: Payloads larger than this are gzip-compressed by the codec.
COMPRESSION_THRESHOLD = 8192


class PayloadKind(str, Enum):
    """What the envelope body contains."""

    AGENT_MESSAGE = "agent_message"
    EVENT = "event"
    CONTROL = "control"
    RAW = "raw"


class Envelope(BaseModel):
    """Versioned wrapper around a bus payload."""

    version: int = PROTOCOL_VERSION
    envelope_id: str = Field(default_factory=lambda: f"env-{uuid.uuid4().hex[:16]}")
    kind: PayloadKind = PayloadKind.AGENT_MESSAGE
    topic: str = ""
    sender_id: str = ""
    receiver_id: Optional[str] = None
    correlation_id: Optional[str] = None
    headers: Dict[str, str] = Field(default_factory=dict)
    payload: Any = None
    checksum: str = ""
    compressed: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)

    def compute_checksum(self) -> str:
        """SHA-256 over the canonical JSON form of the payload."""
        return hashlib.sha256(dumps(self.payload, sort_keys=True).encode("utf-8")).hexdigest()

    def seal(self) -> "Envelope":
        """Populate the checksum field and return self (fluent)."""
        self.checksum = self.compute_checksum()
        return self

    def verify(self) -> bool:
        """Return True when the payload matches the stored checksum."""
        if not self.checksum:
            return True
        return self.checksum == self.compute_checksum()

    @classmethod
    def for_message(cls, message: AgentMessage, topic: str = "") -> "Envelope":
        """Wrap an :class:`AgentMessage` in a sealed envelope."""
        return cls(
            kind=PayloadKind.AGENT_MESSAGE,
            topic=topic or f"agent.{message.receiver_id or 'broadcast'}",
            sender_id=message.sender_id,
            receiver_id=message.receiver_id,
            correlation_id=message.correlation_id,
            headers={
                "message_type": message.message_type.value,
                "priority": message.priority.value,
                "message_id": message.message_id,
            },
            payload=message.model_dump(mode="json"),
        ).seal()

    def to_message(self) -> AgentMessage:
        """Rebuild the :class:`AgentMessage` carried by this envelope."""
        if self.kind is not PayloadKind.AGENT_MESSAGE:
            raise MessageBusError(f"Envelope {self.envelope_id} does not carry an agent message")
        if not isinstance(self.payload, dict):
            raise MessageBusError(f"Envelope {self.envelope_id} payload is not a mapping")
        return AgentMessage(**self.payload)


class MessageCodec(ABC):
    """Encode/decode envelopes to and from bytes."""

    content_type = "application/octet-stream"

    @abstractmethod
    def encode(self, envelope: Envelope) -> bytes:
        """Serialize an envelope."""

    @abstractmethod
    def decode(self, data: bytes) -> Envelope:
        """Deserialize an envelope."""


class JSONCodec(MessageCodec):
    """
    Default codec: UTF-8 JSON with transparent gzip for large payloads.

    Compression is signalled by the ``compressed`` envelope flag, so a decoder
    never has to sniff the byte stream.
    """

    content_type = "application/json"

    def __init__(self, compression_threshold: int = COMPRESSION_THRESHOLD):
        self.compression_threshold = compression_threshold

    def encode(self, envelope: Envelope) -> bytes:
        if not envelope.checksum:
            envelope.seal()
        envelope.compressed = len(dumps(envelope.payload)) >= self.compression_threshold
        raw = dumps(envelope.model_dump(mode="json")).encode("utf-8")
        if envelope.compressed:
            return b"\x01" + gzip.compress(raw)
        return b"\x00" + raw

    def decode(self, data: bytes) -> Envelope:
        if not data:
            raise MessageBusError("Cannot decode an empty payload")
        flag, body = data[:1], data[1:]
        if flag == b"\x01":
            body = gzip.decompress(body)
        elif flag != b"\x00":
            # Tolerate raw JSON produced by other clients (no flag byte).
            body = data
        try:
            return Envelope(**loads(body))
        except MessageBusError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise MessageBusError(f"Malformed envelope: {exc}") from exc


_default_codec = JSONCodec()


def get_codec() -> MessageCodec:
    """Return the process-wide default codec."""
    return _default_codec


def set_codec(codec: MessageCodec) -> None:
    """Override the default codec (e.g. msgpack in high-throughput setups)."""
    global _default_codec
    _default_codec = codec


# --- convenience helpers -------------------------------------------------


def serialize_message(message: AgentMessage, topic: str = "", codec: Optional[MessageCodec] = None) -> bytes:
    """Serialize an :class:`AgentMessage` into wire bytes."""
    return (codec or _default_codec).encode(Envelope.for_message(message, topic=topic))


def deserialize_message(data: bytes, codec: Optional[MessageCodec] = None) -> AgentMessage:
    """Recover an :class:`AgentMessage` from wire bytes, verifying the checksum."""
    envelope = (codec or _default_codec).decode(data)
    if not envelope.verify():
        raise MessageBusError(f"Checksum mismatch for envelope {envelope.envelope_id}")
    return envelope.to_message()


def pack_frame(data: bytes) -> bytes:
    """Prefix a payload with the AgentMesh frame header."""
    if len(data) > 0xFFFFFFFF:
        raise MessageBusError("Frame payload exceeds 4 GiB")
    return FRAME_MAGIC + struct.pack(">I", len(data)) + data


def unpack_frame(buffer: bytes) -> Tuple[Optional[bytes], bytes]:
    """
    Extract one frame from a stream buffer.

    Returns ``(payload, remaining)``. ``payload`` is None when the buffer does
    not yet hold a complete frame.
    """
    if len(buffer) < HEADER_SIZE:
        return None, buffer
    if buffer[:2] != FRAME_MAGIC:
        raise MessageBusError("Invalid frame magic; stream is out of sync")
    (length,) = struct.unpack(">I", buffer[2:HEADER_SIZE])
    end = HEADER_SIZE + length
    if len(buffer) < end:
        return None, buffer
    return buffer[HEADER_SIZE:end], buffer[end:]


class FrameDecoder:
    """Incremental frame decoder for stream transports."""

    def __init__(self, codec: Optional[MessageCodec] = None):
        self._buffer = b""
        self._codec = codec or _default_codec

    def feed(self, chunk: bytes) -> list[Envelope]:
        """Append bytes and return every complete envelope decoded so far."""
        self._buffer += chunk
        envelopes: list[Envelope] = []
        while True:
            payload, self._buffer = unpack_frame(self._buffer)
            if payload is None:
                break
            envelopes.append(self._codec.decode(payload))
        return envelopes

    @property
    def pending_bytes(self) -> int:
        return len(self._buffer)

    def reset(self) -> None:
        self._buffer = b""


__all__ = [
    "COMPRESSION_THRESHOLD",
    "Envelope",
    "FRAME_MAGIC",
    "FrameDecoder",
    "HEADER_SIZE",
    "JSONCodec",
    "MessageCodec",
    "PROTOCOL_VERSION",
    "PayloadKind",
    "deserialize_message",
    "get_codec",
    "pack_frame",
    "serialize_message",
    "set_codec",
    "unpack_frame",
]
