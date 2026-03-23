from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_schedule_and_feedback.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import os
import shutil
import unittest

from common.bus import get_bus
from common.constants import CHANNEL_OUTPUT_BRIEFINGS, CHANNEL_OUTPUT_RISK_RADAR, CHANNEL_OUTPUT_TASKS
from common.models import OrganizationalEvent
from common.test_support import reset_runtime_state
from common.constants import DATA_DIR
from memory_layer.service import MemoryWriterService
from perception_layer.pipeline.processor import PerceptionProcessor
from reasoning_layer.feedback.feedback_store import FeedbackStore
from reasoning_layer.feedback.model_updater import ModelUpdater
from reasoning_layer.modules.qa_engine import QAEngine
from reasoning_layer.modules.task_extractor import TaskExtractor
from reasoning_layer.context.retriever import MemoryRetriever
from memory_layer.api.query_service import QueryService
from reasoning_layer.triggers.schedule_trigger import ScheduleTrigger


class ReasoningScheduleAndFeedbackTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        self.processor = PerceptionProcessor()
        self.original_feedback_dir = os.environ.get("FEEDBACK_DIR")
        self.feedback_dir = DATA_DIR / "reasoning_feedback_test"
        shutil.rmtree(self.feedback_dir, ignore_errors=True)
        self.feedback_dir.mkdir(parents=True, exist_ok=True)
        os.environ["FEEDBACK_DIR"] = str(self.feedback_dir)

    def tearDown(self):
        if self.original_feedback_dir is None:
            os.environ.pop("FEEDBACK_DIR", None)
        else:
            os.environ["FEEDBACK_DIR"] = self.original_feedback_dir

    def test_schedule_trigger_publishes_outputs(self):
        event = OrganizationalEvent(
            "evt-schedule",
            "EMAIL_RECEIVED",
            "gmail",
            "email",
            "alice@example.com",
            ["bob@example.com"],
            {"subject": "Delay risk", "body": "Please review PROJ-9 by 2026-03-25. It is urgent and blocked."},
            metadata={},
        )
        perceived = self.processor.process(event)
        get_bus().append("stream:perceived_objects", perceived.to_dict())
        MemoryWriterService().process_available()

        published = ScheduleTrigger(interval_minutes=60).run_once()
        self.assertGreaterEqual(published["briefings"], 1)
        self.assertTrue(get_bus().channel_history(CHANNEL_OUTPUT_BRIEFINGS))
        self.assertTrue(get_bus().channel_history(CHANNEL_OUTPUT_TASKS))
        self.assertTrue(get_bus().channel_history(CHANNEL_OUTPUT_RISK_RADAR))
        scheduler = ScheduleTrigger(interval_minutes=60).build_scheduler()
        self.assertIsNotNone(scheduler)

    def test_feedback_store_and_model_updater(self):
        store = FeedbackStore(self.feedback_dir / "feedback.json")
        store.save(
            {
                "feedback_type": "hallucination",
                "prompt": "What changed?",
                "result": "Incorrect answer",
                "correction": "Use the provided source only",
            }
        )
        updater = ModelUpdater(store)
        applied = updater.apply_updates()
        summary = updater.summary()
        self.assertEqual(summary["total_feedback"], 1)
        self.assertEqual(summary["with_corrections"], 1)
        self.assertIn("hallucination", summary["by_type"])
        self.assertTrue(summary["applied_adjustments"]["source_grounding_required"])
        self.assertTrue(applied["source_grounding_required"])

    def test_feedback_updates_change_follow_on_reasoning_behavior(self):
        store = FeedbackStore(self.feedback_dir / "feedback.json")
        updater = ModelUpdater(store)

        event = {
            "perception_id": "evt-action-item",
            "content_preview": "Action item board packet for the finance team before Friday.",
            "entities": [],
            "source_event": {"source_category": "project", "actor": "alice@example.com", "participants": []},
        }
        extractor = TaskExtractor()
        self.assertEqual(extractor.extract_from_event(event), [])

        store.save({"feedback_type": "missing_task", "prompt": "board packet", "correction": "This should become a task."})
        updater.apply_updates()
        tasks = extractor.extract_from_event(event)
        self.assertTrue(tasks)

        query_service = QueryService()
        retriever = MemoryRetriever(query_service=query_service)
        answer = QAEngine(retriever).answer("What is the latest update on unknown topic?")
        self.assertEqual(answer.confidence, 0.0)


if __name__ == "__main__":
    unittest.main()
