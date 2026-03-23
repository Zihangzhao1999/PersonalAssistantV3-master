from __future__ import annotations

from dataclasses import MISSING, fields, is_dataclass
from datetime import datetime
from types import UnionType
from typing import Any, Union, get_args, get_origin, get_type_hints


def _serialize(value: Any) -> Any:
    if is_dataclass(value):
        return {field.name: _serialize(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    return value


def _deserialize(value: Any, annotation: Any) -> Any:
    if value is None:
        return None

    origin = get_origin(annotation)
    args = get_args(annotation)

    if origin in (list, tuple):
        item_type = args[0] if args else Any
        if not isinstance(value, (list, tuple)):
            return [_deserialize(value, item_type)]
        return [_deserialize(item, item_type) for item in value]

    if origin is dict:
        value_type = args[1] if len(args) > 1 else Any
        return {key: _deserialize(item, value_type) for key, item in value.items()}

    if origin in (Union, UnionType):
        non_none = [arg for arg in args if arg is not type(None)]
        for inner in non_none:
            try:
                return _deserialize(value, inner)
            except Exception:
                continue
        return value

    if annotation is datetime:
        if isinstance(value, datetime):
            return value
        return datetime.fromisoformat(value)

    if hasattr(annotation, "from_dict") and isinstance(value, dict):
        return annotation.from_dict(value)

    return value


class SerializableDataclass:
    """Dataclass mixin with JSON-safe conversion helpers."""

    def to_dict(self) -> dict[str, Any]:
        return _serialize(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]):
        type_hints = get_type_hints(cls)
        values = {}
        for field in fields(cls):
            if field.name not in payload:
                if field.default is not MISSING:
                    values[field.name] = field.default
                    continue
                if field.default_factory is not MISSING:
                    values[field.name] = field.default_factory()
                    continue
                values[field.name] = None
                continue
            annotation = type_hints.get(field.name, field.type)
            values[field.name] = _deserialize(payload.get(field.name), annotation)
        return cls(**values)
