from __future__ import annotations

from common.models import OrganizationalEvent


class ConfidenceScorer:
    def calculate_overall(self, event: OrganizationalEvent, language_confidence: float, entities, sentiment, classification_tags) -> float:
        text = event.text_for_analysis()
        scores = [language_confidence]
        if entities:
            scores.append(sum(entity.confidence for entity in entities) / len(entities))
        if sentiment:
            scores.append(sentiment.confidence)
        if classification_tags:
            scores.append(min(1.0, 0.5 + (len(classification_tags) * 0.08)))
        scores.append(0.9 if len(text) > 120 else 0.75 if len(text) > 40 else 0.55)
        return round(sum(scores) / len(scores), 3)

