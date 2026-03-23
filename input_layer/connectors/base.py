from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ConnectorError(RuntimeError):
    """Raised when a connector cannot fetch records."""


@dataclass
class BaseConnector:
    name: str
    source_category: str
    config: dict[str, Any] = field(default_factory=dict)

    def fetch_records(self, cursor: str | None = None) -> list[dict[str, Any]]:
        raise NotImplementedError

