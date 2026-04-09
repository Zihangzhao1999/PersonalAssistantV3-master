from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_output_service.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import unittest
from unittest.mock import Mock

from common.test_support import reset_runtime_state
from output_layer.backend.service import OutputCollectorService


class OutputCollectorServiceTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()

    def test_refresh_for_request_processes_messages_when_background_is_not_running(self):
        collector = OutputCollectorService()
        risks_consumer = Mock()
        tasks_consumer = Mock()
        briefings_consumer = Mock()
        drafts_consumer = Mock()
        mail_replies_consumer = Mock()
        risks_consumer.consume_available.return_value = [{"total_risks": 1}]
        tasks_consumer.consume_available.return_value = [{"tasks": []}]
        briefings_consumer.consume_available.return_value = []
        drafts_consumer.consume_available.return_value = []
        mail_replies_consumer.consume_available.return_value = []
        collector.consumers = {
            "risks": risks_consumer,
            "tasks": tasks_consumer,
            "briefings": briefings_consumer,
            "drafts": drafts_consumer,
            "mail_replies": mail_replies_consumer,
        }
        collector._handle_payload = Mock()

        processed = collector.refresh_for_request()

        self.assertEqual(processed, {"risks": 1, "tasks": 1, "briefings": 0, "drafts": 0, "mail_replies": 0})
        collector._handle_payload.assert_any_call("risks", {"total_risks": 1})
        collector._handle_payload.assert_any_call("tasks", {"tasks": []})
        self.assertEqual(collector._handle_payload.call_count, 2)

    def test_refresh_for_request_is_noop_when_background_consumers_are_running(self):
        collector = OutputCollectorService()
        consumer = Mock()
        consumer.consume_available.return_value = [{"tasks": []}]
        collector.consumers = {
            "risks": Mock(consume_available=Mock(return_value=[])),
            "tasks": consumer,
            "briefings": Mock(consume_available=Mock(return_value=[])),
            "drafts": Mock(consume_available=Mock(return_value=[])),
            "mail_replies": Mock(consume_available=Mock(return_value=[])),
        }
        collector._started = True
        collector._handle_payload = Mock()

        processed = collector.refresh_for_request()

        self.assertEqual(processed, {"risks": 0, "tasks": 0, "briefings": 0, "drafts": 0, "mail_replies": 0})
        consumer.consume_available.assert_not_called()
        collector._handle_payload.assert_not_called()


if __name__ == "__main__":
    unittest.main()
