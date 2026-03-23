from __future__ import annotations

from common.models import NormalizedRecord, OrganizationalEvent
from common.utils import stable_event_id


class EventBuilder:
    def build(self, record: NormalizedRecord) -> OrganizationalEvent:
        seed = f"{record.source}:{record.dedupe_key}:{record.timestamp.isoformat()}"
        return OrganizationalEvent(
            event_id=stable_event_id("evt", seed),
            event_type=record.event_type,
            source=record.source,
            source_category=record.source_category,
            actor=record.actor,
            participants=record.participants,
            content=record.content,
            timestamp=record.timestamp,
            metadata=record.metadata,
        )

