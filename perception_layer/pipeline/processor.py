"""Core transformation pipeline from organizational events to perceived objects."""

from __future__ import annotations

import time

from common.models import OrganizationalEvent, PerceivedObject
from common.utils import stable_event_id, utc_now

from perception_layer.core.classifier import ContentClassifier
from perception_layer.core.confidence_scorer import ConfidenceScorer
from perception_layer.core.embedding_generator import EmbeddingGenerator
from perception_layer.core.entity_extractor import EntityExtractor
from perception_layer.core.language_detector import LanguageDetector
from perception_layer.core.relationship_analyzer import RelationshipAnalyzer
from perception_layer.core.sentiment_analyzer import SentimentAnalyzer
from perception_layer.model_bootstrap import current_formal_model_status


class PerceptionProcessor:
    """Bundle all perception sub-models behind one deterministic processing entrypoint."""
    def __init__(self):
        self.classifier = ContentClassifier()
        self.language_detector = LanguageDetector()
        self.entity_extractor = EntityExtractor()
        self.sentiment_analyzer = SentimentAnalyzer()
        self.relationship_analyzer = RelationshipAnalyzer()
        self.embedding_generator = EmbeddingGenerator()
        self.confidence_scorer = ConfidenceScorer()

    def process(self, event: OrganizationalEvent) -> PerceivedObject:
        """Run the full perception stack and return a single stored-friendly object."""
        started = time.perf_counter()
        text = event.text_for_analysis()
        # All downstream stores and reasoning modules depend on this order so that
        # derived confidence scores see the same language/entities/sentiment inputs.
        classification_tags = self.classifier.classify(event)
        language_result = self.language_detector.detect(text)
        entities = self.entity_extractor.extract(event, language_result["language"])
        sentiment = self.sentiment_analyzer.analyze(text, language_result["language"])
        relationships = self.relationship_analyzer.analyze(event, entities)
        embedding = self.embedding_generator.generate(text)
        confidence = self.confidence_scorer.calculate_overall(
            event,
            float(language_result["confidence"]),
            entities,
            sentiment,
            classification_tags,
        )
        processing_time = int((time.perf_counter() - started) * 1000)
        return PerceivedObject(
            perception_id=stable_event_id("perc", f"{event.event_id}:{text}"),
            original_event_id=event.event_id,
            language=str(language_result["language"]),
            classification_tags=classification_tags,
            entities=entities,
            sentiment=sentiment,
            relationships=relationships,
            embedding=embedding,
            confidence=confidence,
            processing_time_ms=processing_time,
            timestamp=utc_now(),
            content_preview=text[:240],
            source_event=event,
        )

    def runtime_summary(self) -> dict:
        """Expose the active backends so operators can verify the formal model chain at runtime."""
        return {
            "formal_model_chain": current_formal_model_status(),
            "language_detection": self.language_detector.runtime_status(),
            "entity_extraction": self.entity_extractor.runtime_status(),
            "sentiment_analysis": self.sentiment_analyzer.runtime_status(),
            "embedding_generation": self.embedding_generator.runtime_status(),
        }
