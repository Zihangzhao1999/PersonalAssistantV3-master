from __future__ import annotations

from dataclasses import dataclass, field

from common.bus import get_bus
from common.constants import STREAM_ORGANIZATIONAL_EVENTS
from common.models import OrganizationalEvent


@dataclass
class EventStream:
    stream_name: str = STREAM_ORGANIZATIONAL_EVENTS
    bus: object = field(default_factory=get_bus)

    def publish(self, event: OrganizationalEvent) -> int:
        return self.bus.append(self.stream_name, event.to_dict())

