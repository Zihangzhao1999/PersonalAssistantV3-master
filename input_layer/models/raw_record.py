from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from common.utils import utc_now


@dataclass
class RawRecord:
    integration_id: str
    record_id: str
    payload: dict[str, Any]
    cursor: str | None = None
    received_at: datetime = field(default_factory=utc_now)

