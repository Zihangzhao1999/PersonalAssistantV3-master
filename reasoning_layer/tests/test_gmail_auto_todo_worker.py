from __future__ import annotations

import importlib.util
import os
import shutil
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_gmail_auto_todo_worker.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import AsanaSettings, GmailAutoTodoSettings, GmailSettings
from common.sample_data import SAMPLE_GMAIL_RECORD
from input_layer.connectors.gmail import GmailConnector
from reasoning_layer.automation.asana_task_publisher import AsanaTaskPublisherError
from reasoning_layer.automation.asana_project_resolver import ResolvedAsanaProject
from reasoning_layer.automation.gmail_auto_todo_store import GmailAutoTodoStore
from reasoning_layer.automation.gmail_auto_todo_worker import GmailAutoTodoWorker


class DisabledLLMAdapter:
    def is_enabled(self):
        return False


class FakeLLMAdapter:
    def __init__(self, payload: dict):
        self.payload = payload

    def is_enabled(self):
        return True

    def classify_gmail_for_asana(self, email_record):
        return self.payload


class RecordingAsanaPublisher:
    def __init__(self):
        self.calls: list[dict] = []
        self.existing_matches: dict[str, dict] = {}
        self.lookup_calls: list[str] = []
        self.sync_calls: list[dict[str, str]] = []

    def create_task(self, *, title, notes, due_on=None, assignee=None):
        self.calls.append(
            {
                "title": title,
                "notes": notes,
                "due_on": due_on,
                "assignee": assignee,
            }
        )
        return f"asana-{len(self.calls)}"

    def find_existing_task_by_gmail_message_id(self, gmail_message_id: str):
        self.lookup_calls.append(gmail_message_id)
        match = self.existing_matches.get(gmail_message_id)
        if match is None:
            return None
        from reasoning_layer.automation.asana_task_publisher import ExistingAsanaTaskMatch

        return ExistingAsanaTaskMatch(
            task_gid=match["task_gid"],
            classification=match.get("classification", ""),
            duplicate_task_gids=tuple(match.get("duplicate_task_gids", ())),
        )

    def sync_sender_field(self, *, task_gid: str, sender_value: str):
        self.sync_calls.append({"task_gid": task_gid, "sender_value": sender_value})
        return "sender-field-1"


class FlakyAsanaPublisher:
    def __init__(self):
        self.calls = 0

    def create_task(self, *, title, notes, due_on=None, assignee=None):
        self.calls += 1
        if self.calls == 1:
            raise AsanaTaskPublisherError("temporary failure")
        return "asana-retry-success"


class RecordingResolver:
    def __init__(self, resolved_project: ResolvedAsanaProject):
        self.resolved_project = resolved_project

    def resolve(self) -> ResolvedAsanaProject:
        return self.resolved_project


class GmailAutoTodoWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_parent = Path(__file__).resolve().parents[2] / ".tmp-gmail-auto-todo-tests"
        temp_parent.mkdir(parents=True, exist_ok=True)
        self.runtime_dir = temp_parent / f"gmail-auto-todo-{uuid4().hex}"
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self.runtime_dir, ignore_errors=True))
        self.settings = GmailAutoTodoSettings(
            enabled=True,
            interval_minutes=30,
            query="in:inbox is:unread",
            max_results=20,
            assignee=None,
            database_path=str(self.runtime_dir / "gmail_auto_todo.db"),
            ignore_ttl_hours=24,
        )
        self.gmail_settings = GmailSettings(
            client_secret_file="secrets/gmail/credentials.json",
            token_file="secrets/gmail/token.json",
            query="in:inbox is:unread",
            max_results=20,
        )
        self.asana_settings = AsanaSettings(
            access_token="token",
            project_gid="project",
            max_results=50,
            request_timeout_seconds=30,
            project_name="Skylar Test",
        )

    def _store(self) -> GmailAutoTodoStore:
        return GmailAutoTodoStore(self.settings.database_path, ignore_ttl_hours=self.settings.ignore_ttl_hours)

    def test_process_once_creates_customer_requirement_task_and_is_idempotent(self):
        email_record = dict(SAMPLE_GMAIL_RECORD)
        email_record.update(
            {
                "message_id": "customer-001",
                "sender": "pm@customer-example.com",
                "receiver": "owner@skylar.local",
                "subject": "Urgent feature request for enterprise rollout",
                "body": "Need a new reporting feature before 2026-04-10 for the rollout.",
            }
        )
        publisher = RecordingAsanaPublisher()
        worker = GmailAutoTodoWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            asana_settings=self.asana_settings,
            gmail_connector=GmailConnector(messages=[email_record]),
            asana_publisher=publisher,
            llm_adapter=DisabledLLMAdapter(),
            store=self._store(),
        )

        first = worker.process_once()
        second = worker.process_once()

        self.assertEqual(first["created"], 1)
        self.assertEqual(second["skipped"], 1)
        self.assertEqual(len(publisher.calls), 1)
        self.assertEqual(publisher.lookup_calls, ["customer-001"])
        self.assertEqual(
            publisher.sync_calls,
            [{"task_gid": "asana-1", "sender_value": "pm@customer-example.com"}],
        )
        self.assertEqual(publisher.calls[0]["title"], "Customer request: Urgent feature request for enterprise rollout")
        self.assertIn("Gmail message_id: customer-001", publisher.calls[0]["notes"])

    def test_process_once_uses_llm_meeting_classification_and_due_date(self):
        email_record = dict(SAMPLE_GMAIL_RECORD)
        email_record.update(
            {
                "message_id": "meeting-001",
                "sender": "exec@customer-example.com",
                "receiver": "owner@skylar.local",
                "subject": "Executive review meeting",
                "body": "Please join the executive review meeting on 2026-04-11 10:30 AM.",
            }
        )
        publisher = RecordingAsanaPublisher()
        worker = GmailAutoTodoWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            asana_settings=self.asana_settings,
            gmail_connector=GmailConnector(messages=[email_record]),
            asana_publisher=publisher,
            llm_adapter=FakeLLMAdapter(
                {
                    "classification": "important_meeting",
                    "reason": "Executive review with a clear time signal.",
                    "summary": "Executive review meeting requested by the customer.",
                    "suggested_title": "Prepare for executive review meeting",
                    "todo_items": ["Review agenda", "Prepare materials"],
                    "due_hint": "2026-04-11 10:30 AM",
                }
            ),
            store=self._store(),
        )

        summary = worker.process_once()

        self.assertEqual(summary["created"], 1)
        self.assertEqual(publisher.calls[0]["title"], "Prepare for executive review meeting")
        self.assertEqual(publisher.calls[0]["due_on"], "2026-04-11")
        self.assertEqual(
            publisher.sync_calls,
            [{"task_gid": "asana-1", "sender_value": "exec@customer-example.com"}],
        )

    def test_ignore_records_are_temporarily_suppressed(self):
        email_record = dict(SAMPLE_GMAIL_RECORD)
        email_record.update(
            {
                "message_id": "ignore-001",
                "sender": "alerts@internal.local",
                "receiver": "owner@skylar.local",
                "subject": "Nightly digest",
                "body": "Routine nightly digest with no action required.",
            }
        )
        publisher = RecordingAsanaPublisher()
        worker = GmailAutoTodoWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            asana_settings=self.asana_settings,
            gmail_connector=GmailConnector(messages=[email_record]),
            asana_publisher=publisher,
            llm_adapter=DisabledLLMAdapter(),
            store=self._store(),
        )

        first = worker.process_once()
        second = worker.process_once()

        self.assertEqual(first["ignored"], 1)
        self.assertEqual(second["skipped"], 1)
        self.assertEqual(publisher.calls, [])

    def test_failed_asana_write_retries_on_next_cycle(self):
        email_record = dict(SAMPLE_GMAIL_RECORD)
        email_record.update(
            {
                "message_id": "retry-001",
                "sender": "pm@customer-example.com",
                "receiver": "owner@skylar.local",
                "subject": "Contract request",
                "body": "Please send the updated contract request for the urgent renewal.",
            }
        )
        publisher = FlakyAsanaPublisher()
        worker = GmailAutoTodoWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            asana_settings=self.asana_settings,
            gmail_connector=GmailConnector(messages=[email_record]),
            asana_publisher=publisher,
            llm_adapter=DisabledLLMAdapter(),
            store=self._store(),
        )

        first = worker.process_once()
        second = worker.process_once()

        self.assertEqual(first["failed"], 1)
        self.assertEqual(second["created"], 1)
        self.assertEqual(publisher.calls, 2)

    def test_process_once_recovers_local_state_from_existing_asana_task(self):
        email_record = dict(SAMPLE_GMAIL_RECORD)
        email_record.update(
            {
                "message_id": "recover-001",
                "sender": "pm@customer-example.com",
                "receiver": "owner@skylar.local",
                "subject": "Executive review meeting",
                "body": "Please join the executive review meeting on 2026-04-11 10:30 AM.",
            }
        )
        publisher = RecordingAsanaPublisher()
        publisher.existing_matches["recover-001"] = {
            "task_gid": "asana-existing-1",
            "classification": "important_meeting",
        }
        store = self._store()
        worker = GmailAutoTodoWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            asana_settings=self.asana_settings,
            gmail_connector=GmailConnector(messages=[email_record]),
            asana_publisher=publisher,
            llm_adapter=DisabledLLMAdapter(),
            store=store,
        )

        summary = worker.process_once()
        record = store.get_record("recover-001", target_project_gid="project")

        self.assertEqual(summary["created"], 0)
        self.assertEqual(summary["skipped"], 1)
        self.assertEqual(publisher.calls, [])
        self.assertEqual(
            publisher.sync_calls,
            [{"task_gid": "asana-existing-1", "sender_value": "pm@customer-example.com"}],
        )
        self.assertEqual(record["decision_status"], "created")
        self.assertEqual(record["classification"], "important_meeting")
        self.assertEqual(record["asana_task_gid"], "asana-existing-1")

    def test_process_once_recovers_when_asana_has_duplicate_matches_without_creating(self):
        email_record = dict(SAMPLE_GMAIL_RECORD)
        email_record.update(
            {
                "message_id": "recover-dup-001",
                "sender": "pm@customer-example.com",
                "receiver": "owner@skylar.local",
                "subject": "Contract request",
                "body": "Please send the updated contract request for the urgent renewal.",
            }
        )
        publisher = RecordingAsanaPublisher()
        publisher.existing_matches["recover-dup-001"] = {
            "task_gid": "asana-existing-dup-1",
            "classification": "important_customer_requirement",
            "duplicate_task_gids": ("asana-existing-dup-1", "asana-existing-dup-2"),
        }
        store = self._store()
        worker = GmailAutoTodoWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            asana_settings=self.asana_settings,
            gmail_connector=GmailConnector(messages=[email_record]),
            asana_publisher=publisher,
            llm_adapter=DisabledLLMAdapter(),
            store=store,
        )

        summary = worker.process_once()
        record = store.get_record("recover-dup-001", target_project_gid="project")

        self.assertEqual(summary["created"], 0)
        self.assertEqual(summary["skipped"], 1)
        self.assertEqual(publisher.calls, [])
        self.assertEqual(record["asana_task_gid"], "asana-existing-dup-1")
        self.assertEqual(record["classification"], "important_customer_requirement")

    def test_run_forever_keeps_worker_alive_after_cycle_failure(self):
        worker = GmailAutoTodoWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            asana_settings=self.asana_settings,
            gmail_connector=GmailConnector(messages=[]),
            asana_publisher=RecordingAsanaPublisher(),
            llm_adapter=DisabledLLMAdapter(),
            store=self._store(),
            sleep_fn=lambda _seconds: None,
        )
        calls = {"count": 0}

        def flaky_process_once():
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("transient asana api failure")
            return {"fetched": 0, "skipped": 0, "created": 0, "ignored": 0, "failed": 0}

        worker.process_once = flaky_process_once

        worker.run_forever(max_iterations=2)

        self.assertEqual(calls["count"], 2)

    def test_worker_requires_project_name_instead_of_falling_back_to_default_asana_project_gid(self):
        with patch.dict(
            os.environ,
            {
                "ASANA_ACCESS_TOKEN": "token",
                "ASANA_PROJECT_GID": "default-project",
                "GMAIL_AUTO_TODO_ASANA_PROJECT_NAME": "",
            },
            clear=False,
        ):
            worker = GmailAutoTodoWorker(
                settings=self.settings,
                gmail_settings=self.gmail_settings,
                gmail_connector=GmailConnector(messages=[]),
                asana_publisher=RecordingAsanaPublisher(),
                llm_adapter=DisabledLLMAdapter(),
                store=self._store(),
            )

        self.assertIsNone(worker.asana_settings.project_gid)
        with self.assertRaisesRegex(RuntimeError, "GMAIL_AUTO_TODO_ASANA_PROJECT_NAME"):
            worker.process_once()

    def test_worker_resolves_project_name_to_gid_when_gid_is_missing(self):
        asana_settings = AsanaSettings(
            access_token="token",
            project_gid=None,
            max_results=50,
            request_timeout_seconds=30,
            project_name="Skylar Launch Plan",
        )
        worker = GmailAutoTodoWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            asana_settings=asana_settings,
            gmail_connector=GmailConnector(messages=[]),
            asana_publisher=RecordingAsanaPublisher(),
            llm_adapter=DisabledLLMAdapter(),
            store=self._store(),
            asana_project_resolver=RecordingResolver(
                ResolvedAsanaProject(
                    project_gid="resolved-project",
                    project_name="Skylar Launch Plan",
                    workspace_gid="workspace-1",
                    workspace_name="Workspace",
                )
            ),
        )

        self.assertEqual(worker.asana_settings.project_gid, "resolved-project")
        self.assertEqual(worker.resolved_asana_project_name, "Skylar Launch Plan")

    def test_worker_prefers_explicit_project_name_over_default_asana_project_gid(self):
        with patch.dict(
            os.environ,
            {
                "ASANA_ACCESS_TOKEN": "token",
                "ASANA_PROJECT_GID": "default-project",
                "GMAIL_AUTO_TODO_ASANA_PROJECT_NAME": "Skylar Launch Plan",
            },
            clear=False,
        ):
            worker = GmailAutoTodoWorker(
                settings=self.settings,
                gmail_settings=self.gmail_settings,
                gmail_connector=GmailConnector(messages=[]),
                asana_publisher=RecordingAsanaPublisher(),
                llm_adapter=DisabledLLMAdapter(),
                store=self._store(),
                asana_project_resolver=RecordingResolver(
                    ResolvedAsanaProject(
                        project_gid="resolved-launch-project",
                        project_name="Skylar Launch Plan",
                        workspace_gid="workspace-1",
                        workspace_name="Workspace",
                    )
                ),
            )

        self.assertEqual(worker.asana_settings.project_gid, "resolved-launch-project")
        self.assertEqual(worker.resolved_asana_project_name, "Skylar Launch Plan")

    def test_worker_creates_again_when_same_message_switches_to_new_project(self):
        email_record = dict(SAMPLE_GMAIL_RECORD)
        email_record.update(
            {
                "message_id": "project-switch-001",
                "sender": "pm@customer-example.com",
                "receiver": "owner@skylar.local",
                "subject": "Urgent feature request for enterprise rollout",
                "body": "Need a new reporting feature before 2026-04-10 for the rollout.",
            }
        )
        store = self._store()
        store.record_created(
            "project-switch-001",
            "thread-1",
            "important_customer_requirement",
            "asana-old-project",
            target_project_gid="old-project",
            target_project_name_snapshot="Old Project",
        )
        publisher = RecordingAsanaPublisher()
        worker = GmailAutoTodoWorker(
            settings=self.settings,
            gmail_settings=self.gmail_settings,
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="new-project",
                max_results=50,
                request_timeout_seconds=30,
                project_name="Skylar Test",
            ),
            gmail_connector=GmailConnector(messages=[email_record]),
            asana_publisher=publisher,
            llm_adapter=DisabledLLMAdapter(),
            store=store,
        )

        summary = worker.process_once()
        old_record = store.get_record("project-switch-001", target_project_gid="old-project")
        new_record = store.get_record("project-switch-001", target_project_gid="new-project")

        self.assertEqual(summary["created"], 1)
        self.assertEqual(len(publisher.calls), 1)
        self.assertEqual(old_record["asana_task_gid"], "asana-old-project")
        self.assertEqual(new_record["asana_task_gid"], "asana-1")
        self.assertEqual(new_record["target_project_name_snapshot"], "Skylar Test")


if __name__ == "__main__":
    unittest.main()
