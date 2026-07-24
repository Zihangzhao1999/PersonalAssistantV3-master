from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_gmail_auto_reply_worker.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import GmailAutoReplySettings, GmailSettings
from common.constants import CHANNEL_OUTPUT_MAIL_REPLIES
from common.sample_data import SAMPLE_GMAIL_RECORD
from input_layer.connectors.gmail import GmailConnector
from reasoning_layer.automation.gmail_auto_reply_worker import GmailAutoReplyWorker


class DisabledLLMAdapter:
    def is_enabled(self):
        return False


class FakeLLMAdapter:
    def is_enabled(self):
        return True

    def generate_gmail_reply_draft(self, email_record):
        return {
            "subject": "Re: Thanks for the update",
            "body": "Hello there,\n\nThank you for the update. I will review it shortly.\n\nBest regards,\nSkylar",
        }


class RecordingBus:
    def __init__(self):
        self.messages: list[tuple[str, dict]] = []

    def publish(self, channel: str, payload: dict) -> None:
        self.messages.append((channel, payload))


class GmailAutoReplyWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = GmailAutoReplySettings(
            enabled=True,
            interval_minutes=30,
            query="in:inbox category:primary is:unread",
            max_results=20,
        )
        self.gmail_settings = GmailSettings(
            client_secret_file="secrets/gmail/credentials.json",
            token_file="secrets/gmail/token.json",
            query="in:inbox category:primary is:unread",
            max_results=20,
        )

    def test_process_once_generates_one_reply_per_unread_message(self):
        record = dict(SAMPLE_GMAIL_RECORD)
        record.update(
            {
                "message_id": "reply-001",
                "thread_id": "thread-001",
                "sender": "Alice Chen <alice@example.com>",
                "subject": "Partnership follow up",
                "body": "Can you share the latest proposal details?",
            }
        )
        bus = RecordingBus()
        worker = GmailAutoReplyWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            gmail_connector=GmailConnector(messages=[record]),
            llm_adapter=DisabledLLMAdapter(),
            bus=bus,
        )

        summary = worker.process_once()

        self.assertEqual(summary["generated"], 1)
        self.assertEqual(bus.messages[0][0], CHANNEL_OUTPUT_MAIL_REPLIES)
        draft = bus.messages[0][1]["drafts"][0]
        self.assertEqual(draft["gmail_message_id"], "reply-001")
        self.assertEqual(draft["sender_name"], "Alice Chen")
        self.assertEqual(draft["sender_email"], "alice@example.com")
        self.assertEqual(draft["original_subject"], "Partnership follow up")
        self.assertTrue(draft["subject"].startswith("Re:"))
        self.assertEqual(draft["source_details"], "Can you share the latest proposal details?")

    def test_process_once_skips_no_reply_senders(self):
        record = dict(SAMPLE_GMAIL_RECORD)
        record.update(
            {
                "message_id": "reply-002",
                "thread_id": "thread-002",
                "sender": "No Reply <no-reply@example.com>",
                "subject": "System notification",
                "body": "This is an automated notification.",
            }
        )
        bus = RecordingBus()
        worker = GmailAutoReplyWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            gmail_connector=GmailConnector(messages=[record]),
            llm_adapter=DisabledLLMAdapter(),
            bus=bus,
        )

        summary = worker.process_once()

        self.assertEqual(summary["generated"], 0)
        self.assertEqual(summary["skipped"], 1)
        self.assertEqual(bus.messages[0][1]["drafts"], [])

    def test_process_once_uses_llm_reply_when_available(self):
        record = dict(SAMPLE_GMAIL_RECORD)
        record.update(
            {
                "message_id": "reply-003",
                "thread_id": "thread-003",
                "sender": "bob@example.com",
                "subject": "Budget review",
                "body": "Could you confirm the budget review timing?",
            }
        )
        bus = RecordingBus()
        worker = GmailAutoReplyWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            gmail_connector=GmailConnector(messages=[record]),
            llm_adapter=FakeLLMAdapter(),
            bus=bus,
        )

        worker.process_once()

        draft = bus.messages[0][1]["drafts"][0]
        self.assertEqual(draft["subject"], "Re: Thanks for the update")
        self.assertIn("Thank you for the update", draft["body"])

    def test_run_forever_keeps_worker_alive_after_cycle_failure(self):
        bus = RecordingBus()
        worker = GmailAutoReplyWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            gmail_connector=GmailConnector(messages=[]),
            llm_adapter=DisabledLLMAdapter(),
            bus=bus,
            sleep_fn=lambda _seconds: None,
        )
        calls = {"count": 0}

        def flaky_process_once():
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("transient gmail oauth failure")
            return {"fetched": 0, "generated": 0, "skipped": 0, "published": 0}

        worker.process_once = flaky_process_once

        worker.run_forever(max_iterations=2)

        self.assertEqual(calls["count"], 2)


if __name__ == "__main__":
    unittest.main()
