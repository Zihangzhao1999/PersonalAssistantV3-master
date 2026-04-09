from __future__ import annotations

import importlib.util
import json
import shutil
import threading
import unittest
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib import request
from uuid import uuid4

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_auto_todo_tasks.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import AsanaSettings, GmailAutoTodoSettings, GmailSettings
from common.test_support import reset_runtime_state
from input_layer.connectors.base import ConnectorError
from output_layer.backend.auto_todo_tasks import AutoTodoTaskViewService
from output_layer.backend.server import create_handler
from output_layer.backend.service import OutputCollectorService
from reasoning_layer.automation.asana_project_resolver import ResolvedAsanaProject
from reasoning_layer.automation.gmail_auto_todo_store import GmailAutoTodoStore


class FakeAsanaProvider:
    def __init__(self, tasks: dict[str, dict] | None = None, errors: dict[str, Exception] | None = None):
        self.tasks = tasks or {}
        self.errors = errors or {}

    def get_task(self, task_gid: str) -> dict:
        if task_gid in self.errors:
            raise self.errors[task_gid]
        return self.tasks[task_gid]


class RecordingResolver:
    def __init__(self, resolved_project: ResolvedAsanaProject):
        self.resolved_project = resolved_project
        self.calls = 0

    def resolve(self) -> ResolvedAsanaProject:
        self.calls += 1
        return self.resolved_project


class FakeGmailProvider:
    def __init__(
        self,
        message_state_by_id: dict[str, tuple[bool, bool]] | None = None,
        errors: dict[str, Exception] | None = None,
    ):
        self.message_state_by_id = message_state_by_id or {}
        self.errors = errors or {}

    def is_message_unread_and_primary(self, message_id: str) -> bool:
        if message_id in self.errors:
            raise self.errors[message_id]
        if message_id not in self.message_state_by_id:
            raise ConnectorError(f"gmail message {message_id} not found")
        is_unread, is_primary = self.message_state_by_id[message_id]
        return is_unread and is_primary


class StubTaskViewService:
    def __init__(self):
        self.calls: list[bool] = []

    def get_tasks_payload(self, *, include_completed: bool = False) -> dict:
        self.calls.append(include_completed)
        return {
            "tasks": [],
            "reminder_summary": {
                "overdue": 0,
                "due_soon": 0,
                "high_priority": 0,
                "none": 0,
                "requires_attention": 0,
            },
        }


class AutoTodoTaskViewServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_runtime_state()
        temp_parent = Path(__file__).resolve().parents[2] / ".tmp-auto-todo-task-view-tests"
        temp_parent.mkdir(parents=True, exist_ok=True)
        self.runtime_dir = temp_parent / f"auto-todo-task-view-{uuid4().hex}"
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
        self.store = GmailAutoTodoStore(self.settings.database_path, ignore_ttl_hours=self.settings.ignore_ttl_hours)

    def _service(
        self,
        *,
        asana_settings: AsanaSettings,
        provider: FakeAsanaProvider,
        gmail_provider: FakeGmailProvider | None = None,
        resolver: RecordingResolver | None = None,
    ) -> AutoTodoTaskViewService:
        return AutoTodoTaskViewService(
            asana_settings=asana_settings,
            gmail_settings=GmailSettings(
                client_secret_file="client.json",
                token_file="token.json",
                query="in:inbox is:unread",
                max_results=20,
            ),
            gmail_auto_todo_settings=self.settings,
            state_store=self.store,
            asana_provider=provider,
            gmail_provider=gmail_provider,
            asana_project_resolver=resolver,
            now_fn=lambda: datetime(2026, 4, 4, tzinfo=timezone.utc),
        )

    def test_returns_only_created_tasks_from_target_project(self):
        self.store.record_created("msg-created", "thread-1", "important_meeting", "asana-1", target_project_gid="project-1")
        self.store.record_ignored("msg-ignored", "thread-2", "ignore", "not relevant")
        provider = FakeAsanaProvider(
            tasks={
                "asana-1": {
                    "gid": "asana-1",
                    "name": "Prepare launch review",
                    "notes": "Task notes",
                    "permalink_url": "https://app.asana.com/0/1/2",
                    "completed": False,
                    "due_on": "2026-04-05",
                    "assignee": {"name": "Owner", "email": "owner@example.com"},
                    "custom_fields": [{"name": "Sender", "text_value": "Alice Chen", "display_value": "Alice Chen"}],
                    "memberships": [{"project": {"gid": "project-1", "name": "Skylar Launch Plan"}}],
                }
            }
        )
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="project-1",
                max_results=50,
                request_timeout_seconds=30,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({"msg-created": (True, True)}),
        )

        payload = service.get_tasks_payload()

        self.assertEqual(len(payload["tasks"]), 1)
        self.assertEqual(payload["tasks"][0]["gmail_message_id"], "msg-created")
        self.assertEqual(payload["tasks"][0]["sender"], "Alice Chen")
        self.assertEqual(payload["tasks"][0]["classification"], "important_meeting")
        self.assertEqual(payload["tasks"][0]["priority"], "high")
        self.assertEqual(payload["reminder_summary"]["due_soon"], 1)

    def test_sender_falls_back_to_from_line_when_custom_field_is_missing(self):
        self.store.record_created("msg-created", "thread-1", "important_meeting", "asana-8", target_project_gid="project-1")
        provider = FakeAsanaProvider(
            tasks={
                "asana-8": {
                    "gid": "asana-8",
                    "name": "Prepare launch review",
                    "notes": "From: Bob Smith <bob@example.com>\nTask notes",
                    "permalink_url": "https://app.asana.com/0/1/8",
                    "completed": False,
                    "due_on": "",
                    "assignee": {"name": "Owner", "email": "owner@example.com"},
                    "memberships": [{"project": {"gid": "project-1", "name": "Skylar Launch Plan"}}],
                }
            }
        )
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="project-1",
                max_results=50,
                request_timeout_seconds=30,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({"msg-created": (True, True)}),
        )

        payload = service.get_tasks_payload()

        self.assertEqual(payload["tasks"][0]["sender"], "Bob Smith")

    def test_completed_tasks_are_hidden_by_default_and_returned_when_requested(self):
        self.store.record_created("msg-complete", "thread-1", "important_customer_requirement", "asana-2", target_project_gid="project-1")
        provider = FakeAsanaProvider(
            tasks={
                "asana-2": {
                    "gid": "asana-2",
                    "name": "Follow up on customer request",
                    "notes": "Task notes",
                    "permalink_url": "https://app.asana.com/0/1/3",
                    "completed": True,
                    "due_on": "2026-04-01",
                    "assignee": {},
                    "memberships": [{"project": {"gid": "project-1", "name": "Skylar Launch Plan"}}],
                }
            }
        )
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="project-1",
                max_results=50,
                request_timeout_seconds=30,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({"msg-complete": (True, True)}),
        )

        hidden = service.get_tasks_payload()
        included = service.get_tasks_payload(include_completed=True)

        self.assertEqual(hidden["tasks"], [])
        self.assertEqual(len(included["tasks"]), 1)
        self.assertEqual(included["tasks"][0]["status"], "completed")
        self.assertEqual(included["tasks"][0]["due_status"], "none")

    def test_missing_asana_tasks_are_silently_skipped(self):
        self.store.record_created("msg-missing", "thread-1", "important_meeting", "asana-missing", target_project_gid="project-1")
        provider = FakeAsanaProvider(errors={"asana-missing": ConnectorError("asana api error 404: missing task")})
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="project-1",
                max_results=50,
                request_timeout_seconds=30,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({"msg-missing": (True, True)}),
        )

        payload = service.get_tasks_payload(include_completed=True)

        self.assertEqual(payload["tasks"], [])
        self.assertEqual(payload["reminder_summary"]["requires_attention"], 0)

    def test_project_name_resolution_is_used_when_gid_is_missing(self):
        self.store.record_created(
            "msg-project-name",
            "thread-1",
            "important_meeting",
            "asana-4",
            target_project_gid="project-resolved",
        )
        resolver = RecordingResolver(
            ResolvedAsanaProject(
                project_gid="project-resolved",
                project_name="Skylar Launch Plan",
                workspace_gid="workspace-1",
                workspace_name="Workspace",
            )
        )
        provider = FakeAsanaProvider(
            tasks={
                "asana-4": {
                    "gid": "asana-4",
                    "name": "Executive meeting prep",
                    "notes": "Task notes",
                    "permalink_url": "https://app.asana.com/0/1/4",
                    "completed": False,
                    "due_on": "",
                    "assignee": {},
                    "memberships": [{"project": {"gid": "project-resolved", "name": "Skylar Launch Plan"}}],
                }
            }
        )
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid=None,
                max_results=50,
                request_timeout_seconds=30,
                project_name=" skylar launch plan ",
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({"msg-project-name": (True, True)}),
            resolver=resolver,
        )

        payload = service.get_tasks_payload()

        self.assertEqual(resolver.calls, 1)
        self.assertEqual(payload["tasks"][0]["asana_task_gid"], "asana-4")
        self.assertEqual(payload["tasks"][0]["due_status"], "high_priority")

    def test_missing_project_name_raises_clear_configuration_error(self):
        self.store.record_created("msg-created", "thread-1", "important_meeting", "asana-1", target_project_gid="project-1")
        provider = FakeAsanaProvider(tasks={})
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid=None,
                max_results=50,
                request_timeout_seconds=30,
                project_name=None,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({}),
        )

        with self.assertRaisesRegex(RuntimeError, "GMAIL_AUTO_TODO_ASANA_PROJECT_NAME"):
            service.get_tasks_payload()

    def test_only_current_project_records_are_returned(self):
        self.store.record_created("msg-shared", "thread-1", "important_meeting", "asana-old", target_project_gid="project-old")
        self.store.record_created("msg-shared", "thread-1", "important_meeting", "asana-new", target_project_gid="project-new")
        provider = FakeAsanaProvider(
            tasks={
                "asana-old": {
                    "gid": "asana-old",
                    "name": "Old project task",
                    "notes": "Task notes",
                    "permalink_url": "https://app.asana.com/0/1/old",
                    "completed": False,
                    "due_on": "",
                    "assignee": {},
                    "memberships": [{"project": {"gid": "project-old", "name": "Old Project"}}],
                },
                "asana-new": {
                    "gid": "asana-new",
                    "name": "New project task",
                    "notes": "Task notes",
                    "permalink_url": "https://app.asana.com/0/1/new",
                    "completed": False,
                    "due_on": "",
                    "assignee": {},
                    "memberships": [{"project": {"gid": "project-new", "name": "New Project"}}],
                },
            }
        )
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="project-new",
                max_results=50,
                request_timeout_seconds=30,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({"msg-shared": (True, True)}),
        )

        payload = service.get_tasks_payload(include_completed=True)

        self.assertEqual([task["asana_task_gid"] for task in payload["tasks"]], ["asana-new"])

    def test_legacy_records_are_still_visible_when_task_belongs_to_current_project(self):
        self.store.record_created("msg-legacy", "thread-1", "important_meeting", "asana-legacy")
        provider = FakeAsanaProvider(
            tasks={
                "asana-legacy": {
                    "gid": "asana-legacy",
                    "name": "Legacy current-project task",
                    "notes": "Task notes",
                    "permalink_url": "https://app.asana.com/0/1/legacy",
                    "completed": False,
                    "due_on": "",
                    "assignee": {},
                    "memberships": [{"project": {"gid": "project-1", "name": "Skylar Launch Plan"}}],
                }
            }
        )
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="project-1",
                max_results=50,
                request_timeout_seconds=30,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({"msg-legacy": (True, True)}),
        )

        payload = service.get_tasks_payload(include_completed=True)

        self.assertEqual([task["asana_task_gid"] for task in payload["tasks"]], ["asana-legacy"])

    def test_tasks_hide_when_source_gmail_message_is_read(self):
        self.store.record_created("msg-read", "thread-1", "important_meeting", "asana-5", target_project_gid="project-1")
        provider = FakeAsanaProvider(
            tasks={
                "asana-5": {
                    "gid": "asana-5",
                    "name": "Meeting follow-up",
                    "notes": "Task notes",
                    "permalink_url": "https://app.asana.com/0/1/5",
                    "completed": False,
                    "due_on": "",
                    "assignee": {},
                    "memberships": [{"project": {"gid": "project-1", "name": "Skylar Launch Plan"}}],
                }
            }
        )
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="project-1",
                max_results=50,
                request_timeout_seconds=30,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({"msg-read": (False, True)}),
        )

        payload = service.get_tasks_payload(include_completed=True)

        self.assertEqual(payload["tasks"], [])

    def test_tasks_hide_when_source_gmail_message_is_not_primary(self):
        self.store.record_created("msg-promo", "thread-1", "important_meeting", "asana-7", target_project_gid="project-1")
        provider = FakeAsanaProvider(
            tasks={
                "asana-7": {
                    "gid": "asana-7",
                    "name": "Promotion-derived task",
                    "notes": "Task notes",
                    "permalink_url": "https://app.asana.com/0/1/7",
                    "completed": False,
                    "due_on": "",
                    "assignee": {},
                    "memberships": [{"project": {"gid": "project-1", "name": "Skylar Launch Plan"}}],
                }
            }
        )
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="project-1",
                max_results=50,
                request_timeout_seconds=30,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider({"msg-promo": (True, False)}),
        )

        payload = service.get_tasks_payload(include_completed=True)

        self.assertEqual(payload["tasks"], [])

    def test_tasks_hide_when_source_gmail_lookup_fails(self):
        self.store.record_created("msg-error", "thread-1", "important_customer_requirement", "asana-6", target_project_gid="project-1")
        provider = FakeAsanaProvider(
            tasks={
                "asana-6": {
                    "gid": "asana-6",
                    "name": "Customer request follow-up",
                    "notes": "Task notes",
                    "permalink_url": "https://app.asana.com/0/1/6",
                    "completed": False,
                    "due_on": "",
                    "assignee": {},
                    "memberships": [{"project": {"gid": "project-1", "name": "Skylar Launch Plan"}}],
                }
            }
        )
        service = self._service(
            asana_settings=AsanaSettings(
                access_token="token",
                project_gid="project-1",
                max_results=50,
                request_timeout_seconds=30,
            ),
            provider=provider,
            gmail_provider=FakeGmailProvider(errors={"msg-error": ConnectorError("gmail metadata unavailable")}),
        )

        payload = service.get_tasks_payload(include_completed=True)

        self.assertEqual(payload["tasks"], [])

    def test_route_parses_include_completed_query_parameter(self):
        task_view_service = StubTaskViewService()
        collector = OutputCollectorService()
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, task_view_service=task_view_service))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with request.urlopen(f"http://127.0.0.1:{server.server_port}/api/tasks?include_completed=true", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()

        self.assertEqual(payload["tasks"], [])
        self.assertEqual(task_view_service.calls, [True])


if __name__ == "__main__":
    unittest.main()
