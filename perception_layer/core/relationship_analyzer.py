from __future__ import annotations

from common.models import OrganizationalEvent, Relationship


class RelationshipAnalyzer:
    def analyze(self, event: OrganizationalEvent, entities) -> list[Relationship]:
        relationships: list[Relationship] = []

        for participant in event.participants:
            if participant and participant != event.actor:
                relationships.append(
                    Relationship(
                        from_entity=event.actor,
                        to_entity=participant,
                        relationship_type="COMMUNICATES_WITH",
                        confidence=0.85,
                        evidence="source participants",
                    )
                )

        persons = [entity for entity in entities if entity.type == "PERSON"]
        targets = [entity for entity in entities if entity.type in {"PROJECT_CODE", "ORGANIZATION", "TOPIC", "DOCUMENT"}]
        for person in persons:
            for target in targets:
                relationships.append(
                    Relationship(
                        from_entity=person.text,
                        to_entity=target.text,
                        relationship_type="MENTIONS",
                        confidence=0.62,
                        evidence="co-occurrence",
                    )
                )

        deduped = []
        seen = set()
        for relationship in relationships:
            key = (relationship.from_entity, relationship.to_entity, relationship.relationship_type)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(relationship)
        return deduped

