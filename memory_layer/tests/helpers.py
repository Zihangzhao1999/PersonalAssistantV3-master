from __future__ import annotations

from datetime import timedelta

from common.models import Embedding, Entity, OrganizationalEvent, PerceivedObject, Relationship, Sentiment
from common.utils import utc_now


def build_perceived_object(
    *,
    perception_id: str,
    original_event_id: str,
    source_category: str = "project",
    timestamp=None,
    content_preview: str = "Project Orion rollout",
    ttl_days: int | None = None,
    entities: list[Entity] | None = None,
    relationships: list[Relationship] | None = None,
) -> PerceivedObject:
    timestamp = timestamp or utc_now()
    metadata = {}
    if ttl_days is not None:
        metadata["ttl_days"] = ttl_days
    event = OrganizationalEvent(
        event_id=original_event_id,
        event_type="UPDATED",
        source="test",
        source_category=source_category,
        actor="alice@example.com",
        participants=["bob@example.com"],
        content={"subject": content_preview, "body": content_preview},
        timestamp=timestamp,
        metadata=metadata,
    )
    return PerceivedObject(
        perception_id=perception_id,
        original_event_id=original_event_id,
        language="en",
        classification_tags=[source_category],
        entities=entities
        or [
            Entity(text="Acme", type="ORG", confidence=0.98),
            Entity(text="Bob", type="PERSON", confidence=0.91),
        ],
        sentiment=Sentiment(polarity=0.1, urgency=0.4, frustration=0.2, formality=0.7, confidence=0.9),
        relationships=relationships
        or [
            Relationship(
                from_entity="Acme",
                to_entity="Bob",
                relationship_type="assigned_to",
                confidence=0.88,
                evidence=content_preview,
            )
        ],
        embedding=Embedding(vector=[0.1, 0.3, 0.5], model="test", version="1", dimensions=3),
        confidence=0.95,
        processing_time_ms=5,
        timestamp=timestamp,
        content_preview=content_preview,
        source_event=event,
    )


def aged_timestamp(days: int) -> object:
    return utc_now() - timedelta(days=days)
