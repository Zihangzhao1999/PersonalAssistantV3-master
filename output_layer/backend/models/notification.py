from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class NotificationRecord:
    notification_id: str
    channel: str
    status: str
    payload: dict
    metadata: dict = field(default_factory=dict)
    recorded_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DeliveryResult:
    channel: str
    status: str
    attempted_at: str
    delivered_at: str | None
    error: str | None
    delivery_mode: str
    recipient_summary: str
    payload: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)
