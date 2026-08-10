"""
AgentMesh Core Serialization — JSON encoders/decoders for domain objects.

The platform passes pydantic models, dataclasses, enums, datetimes, paths and
sets across the message bus, the persistence layer and the HTTP API. This
module centralises the conversion rules so every subsystem produces the same
wire representation.
"""

from __future__ import annotations

import dataclasses
import json
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum
from pathlib import Path, PurePath
from typing import Any, Callable, Dict, Optional, Type, TypeVar

from pydantic import BaseModel

from agentmesh.core.models import (
    AgentConfig,
    AgentMessage,
    AgentState,
    SessionInfo,
    ToolDefinition,
    WorkflowDefinition,
    WorkflowExecution,
)

T = TypeVar("T", bound=BaseModel)

#: Type marker written by :func:`encode_model` so payloads can round-trip.
TYPE_KEY = "__type__"

_MODEL_REGISTRY: Dict[str, Type[BaseModel]] = {
    "AgentConfig": AgentConfig,
    "AgentMessage": AgentMessage,
    "AgentState": AgentState,
    "SessionInfo": SessionInfo,
    "ToolDefinition": ToolDefinition,
    "WorkflowDefinition": WorkflowDefinition,
    "WorkflowExecution": WorkflowExecution,
}


def register_model(model_cls: Type[BaseModel], name: Optional[str] = None) -> None:
    """Register a pydantic model so tagged payloads can be decoded back."""
    _MODEL_REGISTRY[name or model_cls.__name__] = model_cls


def registered_models() -> Dict[str, Type[BaseModel]]:
    """Return a copy of the model registry."""
    return dict(_MODEL_REGISTRY)


class AgentMeshJSONEncoder(json.JSONEncoder):
    """JSON encoder that understands every AgentMesh value type."""

    def default(self, o: Any) -> Any:  # noqa: D102 - json.JSONEncoder API
        if isinstance(o, BaseModel):
            return o.model_dump(mode="json")
        if dataclasses.is_dataclass(o) and not isinstance(o, type):
            return dataclasses.asdict(o)
        if isinstance(o, Enum):
            return o.value
        if isinstance(o, (datetime, date, time)):
            return o.isoformat()
        if isinstance(o, timedelta):
            return o.total_seconds()
        if isinstance(o, uuid.UUID):
            return str(o)
        if isinstance(o, (Path, PurePath)):
            return str(o)
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, (set, frozenset)):
            return sorted(o, key=str)
        if isinstance(o, (bytes, bytearray)):
            return o.decode("utf-8", errors="replace")
        if hasattr(o, "to_dict") and callable(o.to_dict):
            return o.to_dict()
        return super().default(o)


def to_jsonable(value: Any) -> Any:
    """Convert an arbitrary value into JSON-native Python structures."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    encoder = AgentMeshJSONEncoder()
    return to_jsonable(encoder.default(value))


def dumps(value: Any, *, indent: Optional[int] = None, sort_keys: bool = False) -> str:
    """Serialize any AgentMesh value to a JSON string."""
    return json.dumps(value, cls=AgentMeshJSONEncoder, indent=indent, sort_keys=sort_keys, ensure_ascii=False)


def dumpb(value: Any) -> bytes:
    """Serialize to compact UTF-8 encoded JSON bytes."""
    return dumps(value).encode("utf-8")


def loads(payload: str | bytes) -> Any:
    """Deserialize a JSON string/bytes, resolving tagged models."""
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8")
    return json.loads(payload, object_hook=object_hook)


def object_hook(data: Dict[str, Any]) -> Any:
    """json ``object_hook`` that rebuilds registered pydantic models."""
    type_name = data.get(TYPE_KEY)
    if not type_name:
        return data
    model_cls = _MODEL_REGISTRY.get(type_name)
    if model_cls is None:
        return data
    payload = {k: v for k, v in data.items() if k != TYPE_KEY}
    try:
        return model_cls(**payload)
    except Exception:  # noqa: BLE001 - fall back to the raw dict on schema drift
        return data


def encode_model(model: BaseModel) -> Dict[str, Any]:
    """Dump a model with a type tag so :func:`loads` can restore it."""
    register_model(type(model))
    data = model.model_dump(mode="json")
    data[TYPE_KEY] = type(model).__name__
    return data


def decode_model(model_cls: Type[T], data: Dict[str, Any]) -> T:
    """Build a model instance from a plain dict, ignoring the type tag."""
    payload = {k: v for k, v in data.items() if k != TYPE_KEY}
    return model_cls(**payload)


def parse_datetime(value: Any) -> Optional[datetime]:
    """Best-effort conversion of a value into a datetime."""
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        return datetime.utcfromtimestamp(value)
    if isinstance(value, str):
        text = value.replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            return None
    return None


def clone_model(model: T) -> T:
    """Deep-copy a pydantic model through its JSON representation."""
    return type(model)(**json.loads(model.model_dump_json()))


def make_json_encoder() -> Callable[[Any], str]:
    """Return a ``dumps``-compatible callable for third-party libraries."""
    return dumps


__all__ = [
    "AgentMeshJSONEncoder",
    "TYPE_KEY",
    "clone_model",
    "decode_model",
    "dumpb",
    "dumps",
    "encode_model",
    "loads",
    "make_json_encoder",
    "object_hook",
    "parse_datetime",
    "register_model",
    "registered_models",
    "to_jsonable",
]
