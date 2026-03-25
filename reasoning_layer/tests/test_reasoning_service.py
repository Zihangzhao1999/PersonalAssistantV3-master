from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_reasoning_service.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import json
import unittest
from datetime import date
from urllib import request
from urllib.error import HTTPError

from common.bus import get_bus
from common.sample_data import SAMPLE_ASANA_RECORD, SAMPLE_GMAIL_RECORD, SAMPLE_OUTLOOK_RECORD
from common.models import OrganizationalEvent
from common.test_support import reset_runtime_state
from input_layer.connectors.asana import AsanaConnector
from input_layer.connectors.gmail import GmailConnector
from input_layer.connectors.outlook import OutlookConnector
from input_layer.connectors.google_drive import GoogleDriveConnector
from input_layer.service import InputLayerService
from memory_layer.api.query_service import QueryService
from memory_layer.service import MemoryWriterService
from perception_layer.service import PerceptionLayerService
from perception_layer.pipeline.processor import PerceptionProcessor
from reasoning_layer.api.routes import ReasoningAPI, create_handler
from reasoning_layer.context.retriever import MemoryRetriever
from reasoning_layer.llm.qwen_client import QwenClientError
from reasoning_layer.modules.qa_engine import QAEngine
from reasoning_layer.modules.risk_detector import RiskDetector
from reasoning_layer.modules.simulator import Simulator
from reasoning_layer.modules.summarizer import Summarizer
from reasoning_layer.modules.task_extractor import TaskExtractor
from reasoning_layer.output.risk_radar import RiskRadarFormatter
from reasoning_layer.triggers.event_trigger import EventTrigger
from http.server import ThreadingHTTPServer
import threading


class FakeLLMAdapter:
    def __init__(self, enabled=True, answer_text="LLM answer", briefing_payload=None, error=None):
        self._enabled = enabled
        self.answer_text = answer_text
        self.briefing_payload = briefing_payload or {
            "summary": "LLM generated briefing summary",
            "sections": [{"title": "LLM highlights", "content": "A synthetic section from qwen."}],
        }
        self.error = error

    def is_enabled(self):
        return self._enabled

    def answer_question(self, question, documents):
        if self.error:
            raise self.error
        return self.answer_text

    def generate_briefing(self, time_period, focus_areas, events, risks, tasks):
        if self.error:
            raise self.error
        return self.briefing_payload

    def generate_document_briefing(self, documents):
        if self.error:
            raise self.error
        return {
            "summary": "LLM generated origin briefing summary",
            "sections": [
                {"title": "Origin", "content": "Origin section"},
                {"title": "Architecture Memory", "content": "Architecture Memory section"},
                {"title": "Carry Forward", "content": "Carry Forward section"},
            ],
        }


class FakeDriveProvider:
    def __init__(self):
        self.pages = {
            (None, None): (
                [
                    {
                        "id": "drive-knowledge",
                        "name": "strategy-notes",
                        "mimeType": "application/vnd.google-apps.document",
                        "modifiedTime": "2026-03-20T16:00:00+00:00",
                        "owners": [{"emailAddress": "planner@example.com"}],
                        "webViewLink": "https://drive.google.com/file/d/drive-knowledge/view",
                    }
                ],
                None,
            )
        }

    def list_files(self, parent_id, page_token, page_size, shared_drive_id, include_shared_drives):
        return self.pages.get((parent_id, page_token), ([], None))

    def export_google_doc(self, file_id):
        return "Drive knowledge for PROJ-123 and Acme Corp renewal planning."

    def download_text_file(self, file_id):
        return ""


class ReasoningLayerTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        processor = PerceptionProcessor()
        event = OrganizationalEvent(
            "evt1",
            "EMAIL_RECEIVED",
            "gmail",
            "email",
            "alice@example.com",
            ["bob@example.com"],
            {"subject": "PROJ-123 delay", "body": "Please review PROJ-123 by 2026-03-25. It is urgent and the project is behind schedule."},
            metadata={},
        )
        perceived = processor.process(event)
        get_bus().append("stream:perceived_objects", perceived.to_dict())
        MemoryWriterService().process_available()
        query_service = QueryService()
        self.retriever = MemoryRetriever(query_service=query_service)
        self.normal_day = lambda: date(2026, 3, 25)

    def _standard_summarizer(self, llm_adapter=None) -> Summarizer:
        kwargs = {"current_local_date_provider": self.normal_day}
        if llm_adapter is not None:
            kwargs["llm_adapter"] = llm_adapter
        return Summarizer(self.retriever, **kwargs)

    def test_reasoning_modules_and_event_trigger(self):
        risks = RiskDetector(self.retriever).scan_for_risks()
        tasks = TaskExtractor(self.retriever).scan_recent_events()
        briefing = self._standard_summarizer().generate_briefing("day")
        answer = QAEngine(self.retriever).answer("What is the latest update on PROJ-123?")
        prediction = Simulator(self.retriever).predict_project_delay("PROJ-123")

        self.assertTrue(risks)
        self.assertTrue(tasks)
        self.assertIn(tasks[0].due_status, {"overdue", "due_soon", "high_priority", "none"})
        self.assertTrue(briefing.summary)
        self.assertTrue(answer.answer)
        self.assertIn("delay_probability", prediction)

        published = EventTrigger(
            risk_detector=RiskDetector(self.retriever),
            task_extractor=TaskExtractor(self.retriever),
            summarizer=self._standard_summarizer(),
        ).process_available()
        self.assertGreaterEqual(published["risks"], 1)
        self.assertGreaterEqual(published["tasks"], 1)
        self.assertGreaterEqual(published["briefings"], 1)
        risk_payload = RiskRadarFormatter().format_for_display(risks)
        self.assertTrue(risk_payload["heatmap_rows"])

    def test_qa_engine_uses_llm_and_preserves_sources(self):
        answer = QAEngine(self.retriever, llm_adapter=FakeLLMAdapter(answer_text="Contextual answer from qwen.")).answer(
            "What is the latest update on PROJ-123?"
        )
        self.assertEqual(answer.answer, "Contextual answer from qwen.")
        self.assertTrue(answer.sources)

    def test_qa_engine_falls_back_when_llm_fails(self):
        answer = QAEngine(
            self.retriever,
            llm_adapter=FakeLLMAdapter(error=QwenClientError("llm failed")),
        ).answer("What is the latest update on PROJ-123?")
        self.assertIn("PROJ-123", answer.answer)

    def test_summarizer_uses_llm_and_falls_back_on_error(self):
        llm_briefing = self._standard_summarizer(llm_adapter=FakeLLMAdapter()).generate_briefing("day")
        self.assertEqual(llm_briefing.summary, "LLM generated briefing summary")
        self.assertTrue(llm_briefing.key_risks)
        self.assertTrue(llm_briefing.key_tasks)

        fallback_briefing = self._standard_summarizer(
            llm_adapter=FakeLLMAdapter(error=QwenClientError("bad json")),
        ).generate_briefing("day")
        self.assertNotEqual(fallback_briefing.summary, "")
        self.assertNotEqual(fallback_briefing.summary, "LLM generated briefing summary")

    def test_google_drive_document_flows_into_ask_api_and_briefings(self):  # Google Drive文档内容能够被问答API和战略简报模块正确使用
        reset_runtime_state()
        service = InputLayerService(connectors=[GoogleDriveConnector(provider=FakeDriveProvider())])
        published = service.sync_once()
        self.assertEqual(len(published), 1)

        perceived = PerceptionLayerService().process_available()
        self.assertEqual(len(perceived), 1)
        MemoryWriterService().process_available()

        api = ReasoningAPI(query_service=QueryService())
        api.qa_engine.llm_adapter = FakeLLMAdapter(enabled=False)
        api.summarizer.llm_adapter = FakeLLMAdapter(enabled=False)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(api))
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        try:
            body = json.dumps({"question": "What does the drive doc say about PROJ-123?"}).encode("utf-8")
            req = request.Request(
                f"http://127.0.0.1:{server.server_port}/ask",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(req, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.server_close()

        self.assertIn("PROJ-123", payload["answer"])

        trigger = EventTrigger(
            risk_detector=RiskDetector(self.retriever),
            task_extractor=TaskExtractor(self.retriever),
            summarizer=self._standard_summarizer(llm_adapter=FakeLLMAdapter(enabled=False)),
        )
        published = trigger.process_available()
        self.assertGreaterEqual(published["briefings"], 1)
        briefings = get_bus().channel_history("output:briefings")
        self.assertTrue(briefings)
        self.assertIn("PROJ-123", json.dumps(briefings[-1][1], ensure_ascii=False))

    def test_outlook_messages_flow_into_ask_api_sources(self):  # Outlook邮件内容能够被问答API正确使用，并且来源标记为outlook，但目前未接入outlook api，保留接口测试逻辑
        reset_runtime_state()
        service = InputLayerService(connectors=[OutlookConnector(messages=[SAMPLE_OUTLOOK_RECORD])])
        published = service.sync_once()
        self.assertEqual(len(published), 1)
        PerceptionLayerService().process_available()
        MemoryWriterService().process_available()

        api = ReasoningAPI(query_service=QueryService())
        api.qa_engine.llm_adapter = FakeLLMAdapter(enabled=False)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(api))
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        try:
            body = json.dumps({"question": "What is the latest update on PROJ-456?"}).encode("utf-8")
            req = request.Request(
                f"http://127.0.0.1:{server.server_port}/ask",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(req, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.server_close()

        self.assertIn("PROJ-456", payload["answer"])
        self.assertTrue(any(source.get("source") == "outlook" for source in payload["sources"]))

    def test_gmail_messages_flow_into_ask_api_sources(self):    # Gmail问答来源
        reset_runtime_state()
        service = InputLayerService(connectors=[GmailConnector(messages=[SAMPLE_GMAIL_RECORD])])
        published = service.sync_once()
        self.assertEqual(len(published), 1)
        PerceptionLayerService().process_available()
        MemoryWriterService().process_available()

        api = ReasoningAPI(query_service=QueryService())
        api.qa_engine.llm_adapter = FakeLLMAdapter(enabled=False)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(api))
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        try:
            body = json.dumps({"question": "What is the latest update on PROJ-123?"}).encode("utf-8")
            req = request.Request(
                f"http://127.0.0.1:{server.server_port}/ask",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(req, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.server_close()

        self.assertIn("PROJ-123", payload["answer"])
        self.assertTrue(any(source.get("source") == "gmail" for source in payload["sources"]))

    def test_asana_tasks_flow_into_ask_api_sources(self):   # Asana任务问答来源
        reset_runtime_state()
        service = InputLayerService(connectors=[AsanaConnector(tasks=[SAMPLE_ASANA_RECORD])])
        published = service.sync_once()
        self.assertEqual(len(published), 1)
        PerceptionLayerService().process_available()
        MemoryWriterService().process_available()

        api = ReasoningAPI(query_service=QueryService())
        api.qa_engine.llm_adapter = FakeLLMAdapter(enabled=False)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(api))
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        try:
            body = json.dumps({"question": "What does the Asana task say about the board packet?"}).encode("utf-8")
            req = request.Request(
                f"http://127.0.0.1:{server.server_port}/ask",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(req, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.server_close()

        self.assertIn("board packet", payload["answer"].lower())
        self.assertTrue(any(source.get("source") == "asana" for source in payload["sources"]))


if __name__ == "__main__":
    unittest.main()
