from __future__ import annotations

import importlib.util
import json
import shutil
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib import request

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_origin_briefing.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.bus import get_bus
from common.constants import CHANNEL_MEMORY_UPDATES, CHANNEL_OUTPUT_BRIEFINGS
from common.test_support import reset_runtime_state
from common.constants import DATA_DIR
from memory_layer.api.query_service import QueryService
from reasoning_layer.context.retriever import MemoryRetriever
from reasoning_layer.api.routes import ReasoningAPI, create_handler
from reasoning_layer.llm.qwen_client import QwenClientError
from reasoning_layer.modules.summarizer import ORIGIN_BRIEFING_TITLE, Summarizer
from reasoning_layer.triggers.event_trigger import EventTrigger


class FakeOriginLLMAdapter:
    def __init__(self, *, enabled: bool = False, error: Exception | None = None, payload: dict | None = None):
        self._enabled = enabled
        self.error = error
        self.payload = payload or {
            "summary": "A commemorative strategy briefing generated from the origin documents.",
            "sections": [
                {"title": "Origin", "content": "Skylar began as a disciplined operating system for organizational signals."},
                {"title": "Architecture Memory", "content": "The architecture still centers on five coordinated layers with traceable reasoning."},
                {"title": "Carry Forward", "content": "The handoff emphasizes preserving polish while extending source coverage."},
            ],
        }

    def is_enabled(self):
        return self._enabled

    def generate_document_briefing(self, documents):
        if self.error:
            raise self.error
        return self.payload


class OriginBriefingTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        scratch_root = DATA_DIR / "reasoning_origin_tests"
        self.repo_root = scratch_root / self._testMethodName
        shutil.rmtree(self.repo_root, ignore_errors=True)
        self.repo_root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self.repo_root, ignore_errors=True))
        (self.repo_root / "docs").mkdir(parents=True, exist_ok=True)
        (self.repo_root / "data" / "input_documents").mkdir(parents=True, exist_ok=True)
        (self.repo_root / "README.md").write_text(
            "Skylar was created to turn scattered organizational signals into strategic decisions.\n"
            "It started as an operating layer for executive clarity.\n",
            encoding="utf-8",
        )
        (self.repo_root / "docs" / "context-summary.md").write_text(
            "The system is organized as input, perception, memory, reasoning, and output layers.\n"
            "Every layer keeps source grounding visible.\n",
            encoding="utf-8",
        )
        (self.repo_root / "docs" / "handoff.md").write_text(
            "The next operator should preserve product polish while expanding source coverage.\n"
            "The handoff centers on continuity and visible capability.\n",
            encoding="utf-8",
        )
        (self.repo_root / "data" / "input_documents" / "ignored.txt").write_text(
            "This local input document should never appear in the commemorative briefing.",
            encoding="utf-8",
        )

    def _summarizer(self, *, current_day: date, llm_adapter=None) -> Summarizer:
        return Summarizer(
            retriever=MemoryRetriever(query_service=QueryService()),
            llm_adapter=llm_adapter or FakeOriginLLMAdapter(enabled=False),
            repo_root=self.repo_root,
            current_local_date_provider=lambda: current_day,
        )

    def test_origin_day_uses_fixed_title_and_repo_documents(self):
        briefing = self._summarizer(current_day=date(2026, 3, 24)).generate_briefing("day")

        self.assertEqual(briefing.title, ORIGIN_BRIEFING_TITLE)
        self.assertEqual([section.title for section in briefing.sections], ["Origin", "Architecture Memory", "Carry Forward"])
        self.assertEqual(
            [section.source_ids for section in briefing.sections],
            [["README.md"], ["docs/context-summary.md"], ["docs/handoff.md"]],
        )
        self.assertEqual(briefing.key_risks, [])
        self.assertEqual(briefing.key_tasks, [])
        self.assertIn("scattered organizational signals", briefing.sections[0].content)
        self.assertNotIn("should never appear", briefing.summary)

    def test_non_origin_day_keeps_fixed_title(self):
        briefing = self._summarizer(current_day=date(2026, 3, 25)).generate_briefing("day")

        self.assertEqual(briefing.title, ORIGIN_BRIEFING_TITLE)

    def test_non_origin_week_and_month_keep_standard_titles(self):
        week_briefing = self._summarizer(current_day=date(2026, 3, 25)).generate_briefing("week")
        month_briefing = self._summarizer(current_day=date(2026, 3, 25)).generate_briefing("month")

        self.assertEqual(week_briefing.title, "Week strategic briefing")
        self.assertEqual(month_briefing.title, "Month strategic briefing")

    def test_missing_origin_documents_do_not_fail(self):
        (self.repo_root / "docs" / "handoff.md").unlink()
        briefing = self._summarizer(current_day=date(2026, 3, 24)).generate_briefing("day")

        self.assertEqual(briefing.title, ORIGIN_BRIEFING_TITLE)
        self.assertIn("Document unavailable: docs/handoff.md.", briefing.sections[2].content)

    def test_origin_briefing_falls_back_when_llm_fails(self):
        briefing = self._summarizer(
            current_day=date(2026, 3, 24),
            llm_adapter=FakeOriginLLMAdapter(enabled=True, error=QwenClientError("bad json")),
        ).generate_briefing("day")

        self.assertEqual(briefing.title, ORIGIN_BRIEFING_TITLE)
        self.assertTrue(briefing.summary)
        self.assertEqual(len(briefing.sections), 3)

    def test_briefing_api_returns_commemorative_title(self):
        api = ReasoningAPI(query_service=QueryService())
        api.summarizer.repo_root = self.repo_root
        api.summarizer.current_local_date_provider = lambda: date(2026, 3, 24)
        api.summarizer.llm_adapter = FakeOriginLLMAdapter(enabled=False)

        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(api))
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        try:
            body = json.dumps({"period": "day"}).encode("utf-8")
            req = request.Request(
                f"http://127.0.0.1:{server.server_port}/briefing",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(req, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.server_close()

        self.assertEqual(payload["title"], ORIGIN_BRIEFING_TITLE)

    def test_event_trigger_publishes_commemorative_briefing(self):
        get_bus().publish(CHANNEL_MEMORY_UPDATES, {"memory_ids": ["perc-1"]})
        trigger = EventTrigger(
            summarizer=self._summarizer(current_day=date(2026, 3, 24)),
            poll_interval_seconds=1,
        )

        published = trigger.process_available()
        history = get_bus().channel_history(CHANNEL_OUTPUT_BRIEFINGS)

        self.assertEqual(published["briefings"], 1)
        self.assertTrue(history)
        self.assertEqual(history[-1][1]["briefing"]["title"], ORIGIN_BRIEFING_TITLE)


if __name__ == "__main__":
    unittest.main()
