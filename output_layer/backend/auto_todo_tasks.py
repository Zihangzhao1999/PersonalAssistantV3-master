"""Read-only task view service for Gmail->Asana auto-created tasks."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Callable

from common.config import (
    AsanaSettings,
    GmailSettings,
    GmailAutoTodoSettings,
    load_gmail_auto_todo_asana_settings,
    load_gmail_auto_todo_settings,
    load_gmail_settings,
)
from common.utils import parse_datetime, sanitize_text, utc_now
from input_layer.connectors.asana import AsanaAPIProvider
from input_layer.connectors.base import ConnectorError
from input_layer.connectors.gmail import GmailAPIProvider
from reasoning_layer.automation.gmail_sender_identity import parse_sender_identity
from reasoning_layer.automation.asana_project_resolver import AsanaProjectResolutionError, AsanaProjectResolver
from reasoning_layer.automation.gmail_auto_todo_store import GmailAutoTodoStore

_EMPTY_REMINDER_SUMMARY = {
    "overdue": 0,
    "due_soon": 0,
    "high_priority": 0,
    "none": 0,
    "requires_attention": 0,
}


class AutoTodoTaskViewError(RuntimeError):
    """Raised when the automation-backed task view cannot be loaded."""


@dataclass
class AutoTodoTaskViewService:
    """Build the `/api/tasks` payload from Gmail auto-todo state plus live Asana tasks."""

    asana_settings: AsanaSettings = field(default_factory=load_gmail_auto_todo_asana_settings)
    gmail_settings: GmailSettings = field(default_factory=load_gmail_settings)
    gmail_auto_todo_settings: GmailAutoTodoSettings = field(default_factory=load_gmail_auto_todo_settings)
    state_store: GmailAutoTodoStore | None = None
    asana_provider: AsanaAPIProvider | None = None
    gmail_provider: Any | None = None
    asana_project_resolver: AsanaProjectResolver | None = None
    now_fn: Callable[[], Any] = utc_now

    def __post_init__(self) -> None:
        if self.state_store is None:
            self.state_store = GmailAutoTodoStore(
                database_path=self.gmail_auto_todo_settings.database_path,
                ignore_ttl_hours=self.gmail_auto_todo_settings.ignore_ttl_hours,
            )

    def get_tasks_payload(self, *, include_completed: bool = False) -> dict[str, Any]:
        target_project_gid = self._resolve_target_project_gid()
        created_records = self.state_store.list_created_records(
            target_project_gid=target_project_gid,
            include_legacy=True,
        )
        if not created_records:
            return {"tasks": [], "reminder_summary": dict(_EMPTY_REMINDER_SUMMARY)}
        provider = self._get_asana_provider()
        tasks: list[dict[str, Any]] = []

        for record in created_records:
            task_gid = str(record.get("asana_task_gid", "")).strip()
            if not task_gid:
                continue
            task = self._load_task_or_none(provider, task_gid)
            if task is None or not self._belongs_to_project(task, target_project_gid):
                continue
            if not self._is_source_message_unread_and_primary(str(record.get("gmail_message_id") or "").strip()):
                continue
            mapped = self._map_task(task, record)
            if not include_completed and mapped["status"] == "completed":
                continue
            tasks.append(mapped)

        return {
            "tasks": tasks,
            "reminder_summary": self._summarize_reminders(tasks),
        }

    def _resolve_target_project_gid(self) -> str:
        project_gid = str(self.asana_settings.project_gid or "").strip()
        if project_gid:
            return project_gid
        project_name = str(self.asana_settings.project_name or "").strip()
        if not project_name:
            raise AutoTodoTaskViewError(
                "gmail auto todo target Asana project is not configured. "
                "Set GMAIL_AUTO_TODO_ASANA_PROJECT_NAME."
            )
        resolver = self.asana_project_resolver or AsanaProjectResolver(
            settings=self.asana_settings,
            provider=self.asana_provider,
        )
        try:
            resolved = resolver.resolve()
        except AsanaProjectResolutionError as exc:
            raise AutoTodoTaskViewError(str(exc)) from exc
        self.asana_settings = AsanaSettings(
            access_token=self.asana_settings.access_token,
            project_gid=resolved.project_gid,
            max_results=self.asana_settings.max_results,
            request_timeout_seconds=self.asana_settings.request_timeout_seconds,
            project_name=resolved.project_name,
        )
        return resolved.project_gid

    def _get_asana_provider(self) -> AsanaAPIProvider:
        if self.asana_provider is not None:
            return self.asana_provider
        access_token = str(self.asana_settings.access_token or "").strip()
        if not access_token:
            raise AutoTodoTaskViewError("asana access token is not configured for the Gmail auto todo task view")
        self.asana_provider = AsanaAPIProvider(
            access_token=access_token,
            timeout_seconds=self.asana_settings.request_timeout_seconds,
        )
        return self.asana_provider

    def _get_gmail_provider(self) -> Any | None:
        if self.gmail_provider is not None:
            return self.gmail_provider
        if not self.gmail_settings.is_configured:
            return None
        config = {
            "client_secret_file": self.gmail_settings.client_secret_file,
            "token_file": self.gmail_settings.token_file,
            "query": self.gmail_settings.query,
            "max_results": self.gmail_settings.max_results,
        }
        try:
            self.gmail_provider = GmailAPIProvider.from_config(config)
        except ConnectorError:
            return None
        return self.gmail_provider

    def _load_task_or_none(self, provider: AsanaAPIProvider, task_gid: str) -> dict[str, Any] | None:
        try:
            task = provider.get_task(task_gid)
        except ConnectorError as exc:
            message = str(exc)
            if "asana api error 404" in message:
                return None
            raise AutoTodoTaskViewError(f"failed to load Asana task {task_gid}: {message}") from exc
        return task or None

    def _is_source_message_unread_and_primary(self, gmail_message_id: str) -> bool:
        if not gmail_message_id:
            return False
        provider = self._get_gmail_provider()
        if provider is None:
            return False
        try:
            if hasattr(provider, "is_message_unread_and_primary"):
                return bool(provider.is_message_unread_and_primary(gmail_message_id))
            return bool(provider.is_message_unread(gmail_message_id) and provider.is_message_primary(gmail_message_id))
        except ConnectorError:
            return False

    def _belongs_to_project(self, task: dict[str, Any], target_project_gid: str) -> bool:
        memberships = task.get("memberships") or []
        for membership in memberships:
            project = membership.get("project") or {}
            if str(project.get("gid", "")).strip() == target_project_gid:
                return True
        return False

    def _map_task(self, task: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
        status = "completed" if task.get("completed") else "in_progress"
        due_date = str(task.get("due_on") or "").strip()
        due_status, reminder_required, reminder_reason = self._build_reminder_state(due_date, status=status)
        assignee = task.get("assignee") or {}
        classification = sanitize_text(str(record.get("classification") or "")).strip() or "important_customer_requirement"
        return {
            "task_id": str(record.get("asana_task_gid", "")).strip(),
            "title": sanitize_text(str(task.get("name") or "")).strip(),
            "description": sanitize_text(str(task.get("notes") or "")).strip(),
            "sender": self._extract_sender(task),
            "assignee": sanitize_text(str(assignee.get("email") or assignee.get("name") or "")).strip(),
            "due_date": due_date,
            "priority": "high",
            "status": status,
            "classification": classification,
            "asana_task_gid": str(record.get("asana_task_gid", "")).strip(),
            "permalink_url": sanitize_text(str(task.get("permalink_url") or "")).strip(),
            "gmail_message_id": sanitize_text(str(record.get("gmail_message_id") or "")).strip(),
            "gmail_thread_id": sanitize_text(str(record.get("gmail_thread_id") or "")).strip(),
            "due_status": due_status,
            "reminder_required": reminder_required,
            "reminder_reason": reminder_reason,
        }

    def _extract_sender(self, task: dict[str, Any]) -> str:
        custom_fields = task.get("custom_fields") or []
        for field in custom_fields:
            name = sanitize_text(str(field.get("name") or "")).strip()
            if name != "Sender":
                continue
            text_value = sanitize_text(str(field.get("text_value") or "")).strip()
            if text_value:
                return text_value
            display_value = sanitize_text(str(field.get("display_value") or "")).strip()
            if display_value:
                return display_value

        notes = sanitize_text(str(task.get("notes") or ""))
        for line in notes.splitlines():
            if not line.lower().startswith("from:"):
                continue
            raw_sender = line.split(":", 1)[-1].strip()
            return parse_sender_identity(raw_sender).sender_value
        return ""

    def _build_reminder_state(self, due_date: str, *, status: str) -> tuple[str, bool, str]:
        if status == "completed":
            return "none", False, ""
        if due_date:
            now = self.now_fn()
            due_at = parse_datetime(due_date)
            if due_at < now:
                return "overdue", True, "Task is overdue."
            if due_at <= now + timedelta(hours=48):
                return "due_soon", True, "Task is due within 48 hours."
        return "high_priority", True, "High-priority Gmail automation task."

    def _summarize_reminders(self, tasks: list[dict[str, Any]]) -> dict[str, int]:
        summary = dict(_EMPTY_REMINDER_SUMMARY)
        for task in tasks:
            status = str(task.get("due_status") or "none")
            if status not in summary:
                status = "none"
            summary[status] += 1
            if task.get("reminder_required"):
                summary["requires_attention"] += 1
        return summary
