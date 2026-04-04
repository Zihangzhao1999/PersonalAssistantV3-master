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
        raise RuntimeError("Could not locate repo_bootstrap.py for test_sender_field_backfill.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import AsanaSettings, GmailSettings
from reasoning_layer.automation.asana_task_publisher import AsanaTaskPublisher, AsanaTaskPublisherError
from reasoning_layer.automation.sender_field_backfill import SenderFieldBackfillService


class BackfillProvider:
    def __init__(self, tasks: dict[str, dict]):
        self.tasks = tasks

    def list_project_task_refs(self, project_gid: str, cursor: str | None, limit: int):
        if cursor:
            return [], None
        return [{"gid": task_gid} for task_gid in self.tasks], None

    def get_task(self, task_gid: str):
        return dict(self.tasks[task_gid])

    def list_project_custom_field_settings(self, project_gid: str):
        return []

    def get_project(self, project_gid: str):
        return {"gid": project_gid, "workspace": {"gid": "workspace-1", "name": "Workspace"}}

    def create_text_custom_field(self, *, workspace_gid: str, field_name: str):
        return {"gid": "sender-field-1", "name": field_name, "resource_subtype": "text"}

    def add_custom_field_to_project(self, *, project_gid: str, custom_field_gid: str):
        return {"project_gid": project_gid, "custom_field_gid": custom_field_gid}

    def update_task_custom_field_text_value(self, *, task_gid: str, field_gid: str, value: str):
        return {"gid": task_gid, "field_gid": field_gid, "value": value}


class RecordingPublisher(AsanaTaskPublisher):
    def __init__(self, settings: AsanaSettings, provider):
        super().__init__(settings=settings, provider=provider)
        self.synced: list[dict[str, str]] = []

    def sync_sender_field(self, *, task_gid: str, sender_value: str) -> str:
        self.synced.append({"task_gid": task_gid, "sender_value": sender_value})
        return "sender-field-1"


class FakeGmailConnector:
    def __init__(self, sender_map: dict[str, str]):
        self.sender_map = sender_map

    def get_message_sender(self, message_id: str) -> str:
        return self.sender_map.get(message_id, "")


class SenderFieldBackfillServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.asana_settings = AsanaSettings(
            access_token="token",
            project_gid="project-1",
            max_results=50,
            request_timeout_seconds=30,
        )
        self.gmail_settings = GmailSettings(
            client_secret_file="secrets/gmail/credentials.json",
            token_file="secrets/gmail/token.json",
            query="in:inbox category:primary",
            max_results=20,
        )

    def test_backfill_prefers_from_line_in_notes(self):
        provider = BackfillProvider(
            tasks={
                "task-1": {
                    "gid": "task-1",
                    "notes": "From: Alice Chen <alice@example.com>\nGmail message_id: msg-1\n",
                }
            }
        )
        publisher = RecordingPublisher(self.asana_settings, provider)
        service = SenderFieldBackfillService(
            asana_settings=self.asana_settings,
            gmail_settings=self.gmail_settings,
            asana_publisher=publisher,
            gmail_connector=FakeGmailConnector({"msg-1": "Fallback Sender <fallback@example.com>"}),
        )

        summary = service.run()

        self.assertEqual(summary["updated"], 1)
        self.assertEqual(summary["gmail_fallback_used"], 0)
        self.assertEqual(publisher.synced, [{"task_gid": "task-1", "sender_value": "Alice Chen"}])

    def test_backfill_falls_back_to_gmail_sender_lookup(self):
        provider = BackfillProvider(
            tasks={
                "task-1": {
                    "gid": "task-1",
                    "notes": "Classification: important_meeting\nGmail message_id: msg-1\n",
                }
            }
        )
        publisher = RecordingPublisher(self.asana_settings, provider)
        service = SenderFieldBackfillService(
            asana_settings=self.asana_settings,
            gmail_settings=self.gmail_settings,
            asana_publisher=publisher,
            gmail_connector=FakeGmailConnector({"msg-1": "alice@example.com"}),
        )

        summary = service.run()

        self.assertEqual(summary["updated"], 1)
        self.assertEqual(summary["gmail_fallback_used"], 1)
        self.assertEqual(publisher.synced, [{"task_gid": "task-1", "sender_value": "alice@example.com"}])

    def test_backfill_skips_non_gmail_tasks(self):
        provider = BackfillProvider(tasks={"task-1": {"gid": "task-1", "notes": "No Gmail anchor here"}})
        publisher = RecordingPublisher(self.asana_settings, provider)
        service = SenderFieldBackfillService(
            asana_settings=self.asana_settings,
            gmail_settings=self.gmail_settings,
            asana_publisher=publisher,
        )

        summary = service.run()

        self.assertEqual(summary["eligible"], 0)
        self.assertEqual(summary["updated"], 0)
        self.assertEqual(publisher.synced, [])


if __name__ == "__main__":
    unittest.main()
