from __future__ import annotations

from common.bus import get_bus
from common.constants import STREAM_ORGANIZATIONAL_EVENTS
from common.models import OrganizationalEvent


class EventPublisher:
    def __init__(self, stream_name: str = STREAM_ORGANIZATIONAL_EVENTS):
        self.stream_name = stream_name
        self.bus = get_bus()

    def publish(self, event: OrganizationalEvent) -> int:
        return self.bus.append(self.stream_name, event.to_dict())

