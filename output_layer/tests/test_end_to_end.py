from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_end_to_end.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import json
import shutil
import threading
import unittest
from urllib import request

from common.sample_data import SAMPLE_ASANA_RECORD, SAMPLE_FEISHU_RECORD, SAMPLE_GMAIL_RECORD, SAMPLE_HUBSPOT_RECORD, SAMPLE_JIRA_RECORD, SAMPLE_OUTLOOK_RECORD, SAMPLE_RSS_XML
from common.constants import DATA_DIR
from common.test_support import reset_runtime_state
from common.models import StructuredQuery
from input_layer.connectors.asana import AsanaConnector
from input_layer.connectors.feishu import FeishuConnector
from input_layer.connectors.gmail import GmailConnector
from input_layer.connectors.hubspot import HubSpotConnector
from input_layer.connectors.jira import JiraConnector
from input_layer.connectors.local_docs import LocalDirectoryConnector
from input_layer.connectors.outlook import OutlookConnector
from input_layer.connectors.rss import RSSConnector
from input_layer.service import InputLayerService
from memory_layer.api.query_service import QueryService
from memory_layer.service import MemoryWriterService
from output_layer.backend.server import create_handler
from output_layer.backend.service import OutputCollectorService
from perception_layer.service import PerceptionLayerService
from reasoning_layer.triggers.event_trigger import EventTrigger
from http.server import ThreadingHTTPServer


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()

    def test_full_pipeline_from_all_connectors_to_output_store(self):
        temp_dir = DATA_DIR / "e2e_test_docs"
        shutil.rmtree(temp_dir, ignore_errors=True)
        temp_dir.mkdir(parents=True, exist_ok=True)
        Path(temp_dir, "customer_note.txt").write_text("Customer onboarding doc for Acme Corp", encoding="utf-8")

        input_service = InputLayerService(
            connectors=[
                GmailConnector(messages=[SAMPLE_GMAIL_RECORD]),
                OutlookConnector(messages=[SAMPLE_OUTLOOK_RECORD]),
                AsanaConnector(tasks=[SAMPLE_ASANA_RECORD]),
                FeishuConnector(tasks=[SAMPLE_FEISHU_RECORD]),
                JiraConnector(issues=[SAMPLE_JIRA_RECORD]),
                LocalDirectoryConnector(directory=str(temp_dir), owner="writer@example.com"),
                RSSConnector(feed_xml=SAMPLE_RSS_XML, feed_name="research"),
                HubSpotConnector(records=[SAMPLE_HUBSPOT_RECORD]),
            ]
        )
        published = input_service.sync_once()
        self.assertEqual(len(published), 8)

        perceived = PerceptionLayerService().process_available()
        self.assertEqual(len(perceived), 8)

        stored = MemoryWriterService().process_available()
        self.assertEqual(len(stored), 8)

        outputs = EventTrigger().process_available()
        self.assertGreaterEqual(outputs["briefings"], 1)

        collector = OutputCollectorService()
        processed = collector.process_available()
        self.assertGreaterEqual(sum(processed.values()), 1)

        risks = collector.store.get_risks()
        tasks = collector.store.get_tasks()
        briefings = collector.store.get_briefings()
        drafts = collector.store.get_drafts()
        search = QueryService().structured_query(StructuredQuery(keywords=["Acme"], limit=10))

        self.assertIn("risks", risks)
        self.assertTrue(risks["heatmap_rows"])
        self.assertIn("tasks", tasks)
        self.assertGreaterEqual(tasks["reminder_summary"]["requires_attention"], 1)
        self.assertTrue(briefings["briefings"])
        self.assertGreaterEqual(len(drafts["drafts"]), 1)
        self.assertTrue(any("OPS-42" in task["title"] or "Finalize launch checklist" in task["title"] for task in tasks["tasks"]))
        self.assertGreaterEqual(search.total, 1)

        query_service = QueryService()
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, query_service))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            draft_id = drafts["drafts"][0]["draft_id"]
            approve_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/email-drafts/approve",
                data=json.dumps({"draft_id": draft_id}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(approve_req, timeout=5) as response:
                approved = json.loads(response.read().decode("utf-8"))

            send_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/email-drafts/send",
                data=json.dumps({"draft_id": draft_id}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(send_req, timeout=5) as response:
                sent = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()

        self.assertEqual(approved["draft"]["status"], "approved")
        self.assertEqual(sent["draft"]["status"], "sent")


if __name__ == "__main__":
    unittest.main()
