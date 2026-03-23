from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class StoredVectorRecord:
    perception_id: str
    vector: list[float]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class StoredDocument:
    perception_id: str
    payload: dict[str, Any] = field(default_factory=dict)

