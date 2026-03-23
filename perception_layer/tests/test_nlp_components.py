from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_nlp_components.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import os
import shutil
import unittest
import uuid
from unittest.mock import patch

from common.constants import DATA_DIR
from common.models import OrganizationalEvent
from common.test_support import reset_runtime_state
from perception_layer.core.embedding_generator import EmbeddingGenerator
from perception_layer.core.entity_extractor import EntityExtractor
from perception_layer.core.language_detector import LanguageDetector
from perception_layer.core.sentiment_analyzer import SentimentAnalyzer
from perception_layer.pipeline.processor import PerceptionProcessor


class _FakeFastTextModel:
    def __init__(self, label: str, score: float):
        self.label = label
        self.score = score

    def predict(self, text: str, k: int = 1):
        del text, k
        return [f"__label__{self.label}"], [self.score]


class PerceptionNlpComponentTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()

    def test_language_detector_corrects_misclassified_chinese(self):
        detector = LanguageDetector()
        detector._model = _FakeFastTextModel("pt", 0.278)

        zh_result = detector.detect("这是一个中文项目更新，请今天审批预算。")
        detector._model = _FakeFastTextModel("en", 0.911)
        en_result = detector.detect("Please review the budget today.")

        self.assertEqual(zh_result["language"], "zh")
        self.assertEqual(en_result["language"], "en")
        self.assertTrue(detector.runtime_status()["fallback_enabled"])
        # print("这是一个中文项目更新，请今天审批预算。results: ", zh_result)
        # print("Please review the budget today. results:", en_result)


    def test_entity_extractor_emits_canonical_types_and_typed_custom_entries(self):     #   提取实体
        custom_path = DATA_DIR / f"custom_entities_{uuid.uuid4().hex}.txt"
        custom_path.parent.mkdir(parents=True, exist_ok=True)
        custom_path.write_text("Customer Renewal\tORG\nPHASEGATE-ALPHA\tPROJECT_CODE\n", encoding="utf-8")
        try:
            with patch.dict(os.environ, {"CUSTOM_ENTITIES_PATH": str(custom_path)}, clear=False):
                extractor = EntityExtractor()
            extractor.en_nlp = None
            extractor.zh_nlp = None
            event = OrganizationalEvent(
                event_id="entity-check",
                event_type="EMAIL_RECEIVED",
                source="gmail",
                source_category="email",
                actor="alice.smith@example.com",
                participants=["bob.lee@example.com"],
                content={
                    "subject": "Acme Corp PROJ-123 payment due",
                    "body": "Alice Smith asked Bob Lee to approve USD 12000 by 2026-03-25. Contact finance@example.com today for Customer Renewal under PHASEGATE-ALPHA.",
                    "company": "Acme Corp",
                },
                metadata={},
            )

            entities = extractor.extract(event, "en")
            print(entities)
            types = {entity.type for entity in entities}
            custom_entities = [(entity.text, entity.type, entity.source) for entity in entities if entity.source == "custom_dictionary"]

            self.assertTrue({"PERSON", "ORG", "DATE", "MONEY", "PROJECT_CODE", "EMAIL"}.issubset(types))
            self.assertNotIn("ORGANIZATION", types)
            self.assertIn(("Customer Renewal", "ORG", "custom_dictionary"), custom_entities)
            self.assertIn(("PHASEGATE-ALPHA", "PROJECT_CODE", "custom_dictionary"), custom_entities)
            usd_labels = [entity.type for entity in entities if entity.text == "USD 12000"]
            self.assertIn("MONEY", usd_labels)
            self.assertNotIn("DATE", usd_labels)
        finally:
            custom_path.unlink(missing_ok=True)

    def test_sentiment_analyzer_scores_polarity_urgency_and_frustration(self):
        analyzer = SentimentAnalyzer()

        sentiment = analyzer.analyze(
            "This is urgent, we are blocked, frustrated, and unhappy about the delay today.",
            "en",
        )
        print("Sentiment analysis results:", sentiment)
        self.assertLess(sentiment.polarity, 0.5)
        self.assertGreater(sentiment.urgency, 0.0)
        self.assertGreater(sentiment.frustration, 0.0)

    def test_embedding_generator_supports_model_and_hash_fallback(self):
        generator = EmbeddingGenerator()

        model_embedding = generator.generate("Please review the roadmap and budget.")
        generator._encoder = None
        fallback_embedding = generator.generate("Please review the roadmap and budget.")

        self.assertEqual(model_embedding.dimensions, 384)
        self.assertEqual(fallback_embedding.dimensions, 384)
        self.assertEqual(generator.backend_name(), "hashed-bow-384")
        # print("model_embedding vector sample:", model_embedding)    # Test dimension of embeddings


    def test_processor_performance_smoke_stays_below_500ms(self):
        processor = PerceptionProcessor()
        event = OrganizationalEvent(
            event_id="bench-1",
            event_type="EMAIL_RECEIVED",
            source="gmail",
            source_category="email",
            actor="alice@example.com",
            participants=["bob@example.com"],
            content={
                "subject": "PROJ-2026 Budget delay needs immediate review",
                "body": "Bob, we are blocked on the vendor contract. Please approve USD 12000 by 2026-03-25. Contact finance@example.com today.",
            },
            metadata={},
        )

        processor.process(event)
        timings = [processor.process(event).processing_time_ms for _ in range(5)]

        self.assertLess(max(timings), 500)  # Ensure that the processing time stays below 500ms even with the fallback embedding generator, which is less efficient than a model-based approach.


if __name__ == "__main__":
    unittest.main()
