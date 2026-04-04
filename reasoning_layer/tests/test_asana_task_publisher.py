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
        raise RuntimeError("Could not locate repo_bootstrap.py for test_asana_task_publisher.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import AsanaSettings
from reasoning_layer.automation.asana_task_publisher import AsanaTaskPublisher


class FakeAsanaProvider:
    def __init__(self, task_refs: list[dict], task_details: dict[str, dict]):
        self.task_refs = task_refs
        self.task_details = task_details
        self.list_calls: list[tuple[str, str | None, int]] = []
        self.get_calls: list[str] = []
        self.project = {"gid": "project-1", "workspace": {"gid": "workspace-1", "name": "Workspace"}}
        self.custom_field_settings: list[dict] = []
        self.created_custom_fields: list[dict] = []
        self.added_custom_fields: list[tuple[str, str]] = []
        self.updated_task_fields: list[dict] = []

    def list_project_task_refs(self, project_gid: str, cursor: str | None, limit: int):
        self.list_calls.append((project_gid, cursor, limit))
        return list(self.task_refs), None

    def get_task(self, task_gid: str) -> dict:
        self.get_calls.append(task_gid)
        return dict(self.task_details[task_gid])

    def get_project(self, project_gid: str) -> dict:
        return dict(self.project)

    def list_project_custom_field_settings(self, project_gid: str) -> list[dict]:
        return list(self.custom_field_settings)

    def create_text_custom_field(self, *, workspace_gid: str, field_name: str) -> dict:
        created = {
            "gid": f"custom-field-{len(self.created_custom_fields) + 1}",
            "name": field_name,
            "resource_subtype": "text",
            "workspace": {"gid": workspace_gid},
        }
        self.created_custom_fields.append(created)
        return dict(created)

    def add_custom_field_to_project(self, *, project_gid: str, custom_field_gid: str) -> dict:
        self.added_custom_fields.append((project_gid, custom_field_gid))
        return {"project_gid": project_gid, "custom_field_gid": custom_field_gid}

    def update_task_custom_field_text_value(self, *, task_gid: str, field_gid: str, value: str) -> dict:
        self.updated_task_fields.append(
            {"task_gid": task_gid, "field_gid": field_gid, "value": value}
        )
        return {"gid": task_gid}


class AsanaTaskPublisherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = AsanaSettings(
            access_token="token",
            project_gid="project-1",
            max_results=50,
            request_timeout_seconds=30,
        )

    def test_find_existing_task_by_gmail_message_id_matches_notes_exactly(self):
        provider = FakeAsanaProvider(
            task_refs=[{"gid": "task-1"}, {"gid": "task-2"}],
            task_details={
                "task-1": {
                    "gid": "task-1",
                    "notes": "Classification: important_meeting\nGmail message_id: msg-123\n",
                },
                "task-2": {
                    "gid": "task-2",
                    "notes": "Classification: important_customer_requirement\nGmail message_id: msg-999\n",
                },
            },
        )
        publisher = AsanaTaskPublisher(settings=self.settings, provider=provider)

        match = publisher.find_existing_task_by_gmail_message_id("msg-123")

        self.assertIsNotNone(match)
        self.assertEqual(match.task_gid, "task-1")
        self.assertEqual(match.classification, "important_meeting")
        self.assertEqual(match.duplicate_task_gids, ())

    def test_find_existing_task_by_gmail_message_id_returns_first_match_and_duplicate_ids(self):
        provider = FakeAsanaProvider(
            task_refs=[{"gid": "task-1"}, {"gid": "task-2"}],
            task_details={
                "task-1": {
                    "gid": "task-1",
                    "notes": "Classification: important_meeting\nGmail message_id: msg-123\n",
                },
                "task-2": {
                    "gid": "task-2",
                    "notes": "Classification: important_meeting\nGmail message_id: msg-123\n",
                },
            },
        )
        publisher = AsanaTaskPublisher(settings=self.settings, provider=provider)

        match = publisher.find_existing_task_by_gmail_message_id("msg-123")

        self.assertIsNotNone(match)
        self.assertEqual(match.task_gid, "task-1")
        self.assertEqual(match.duplicate_task_gids, ("task-1", "task-2"))

    def test_find_existing_task_by_gmail_message_id_returns_none_when_no_match_exists(self):
        provider = FakeAsanaProvider(
            task_refs=[{"gid": "task-1"}],
            task_details={
                "task-1": {
                    "gid": "task-1",
                    "notes": "Classification: important_meeting\nGmail message_id: other-msg\n",
                },
            },
        )
        publisher = AsanaTaskPublisher(settings=self.settings, provider=provider)

        match = publisher.find_existing_task_by_gmail_message_id("msg-123")

        self.assertIsNone(match)

    def test_sync_sender_field_reuses_existing_text_field(self):
        provider = FakeAsanaProvider(task_refs=[], task_details={})
        provider.custom_field_settings = [
            {
                "custom_field": {
                    "gid": "sender-field-1",
                    "name": "Sender",
                    "resource_subtype": "text",
                    "type": "text",
                }
            }
        ]
        publisher = AsanaTaskPublisher(settings=self.settings, provider=provider)

        field_gid = publisher.sync_sender_field(task_gid="task-1", sender_value="Alice Chen")

        self.assertEqual(field_gid, "sender-field-1")
        self.assertEqual(provider.created_custom_fields, [])
        self.assertEqual(
            provider.updated_task_fields,
            [{"task_gid": "task-1", "field_gid": "sender-field-1", "value": "Alice Chen"}],
        )

    def test_sync_sender_field_creates_sender_field_when_missing(self):
        provider = FakeAsanaProvider(task_refs=[], task_details={})
        publisher = AsanaTaskPublisher(settings=self.settings, provider=provider)

        field_gid = publisher.sync_sender_field(task_gid="task-1", sender_value="Alice Chen")

        self.assertEqual(field_gid, "custom-field-1")
        self.assertEqual(provider.created_custom_fields[0]["name"], "Sender")
        self.assertEqual(provider.added_custom_fields, [("project-1", "custom-field-1")])
        self.assertEqual(provider.updated_task_fields[0]["field_gid"], "custom-field-1")

    def test_sync_sender_field_rejects_non_text_sender_field(self):
        provider = FakeAsanaProvider(task_refs=[], task_details={})
        provider.custom_field_settings = [
            {
                "custom_field": {
                    "gid": "sender-field-1",
                    "name": "Sender",
                    "resource_subtype": "enum",
                    "type": "enum",
                }
            }
        ]
        publisher = AsanaTaskPublisher(settings=self.settings, provider=provider)

        with self.assertRaisesRegex(RuntimeError, "not a text field"):
            publisher.sync_sender_field(task_gid="task-1", sender_value="Alice Chen")


if __name__ == "__main__":
    unittest.main()
