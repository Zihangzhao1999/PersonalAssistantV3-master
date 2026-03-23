from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from common.utils import utc_now


@dataclass
class TriggerModel:
    trigger_type: str
    payload: dict
    trigger_id: str = ""
    created_at: datetime = field(default_factory=utc_now)


@dataclass
class EventTriggerPayload:
    channel: str
    update_ids: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


@dataclass
class QueryTriggerPayload:
    operation: str
    user_id: str | None = None
    request: dict = field(default_factory=dict)


@dataclass
class ScheduleTriggerPayload:
    schedule_name: str
    period: str
    hours_back: int
    metadata: dict = field(default_factory=dict)
