from __future__ import annotations

import re
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from common.config import (
    AsanaSettings,
    GmailAutoTodoSettings,
    GmailSettings,
    load_gmail_auto_todo_asana_settings,
    load_gmail_auto_todo_settings,
    load_gmail_settings,
)
from common.utils import sanitize_text
from input_layer.connectors.gmail import GmailConnector
from reasoning_layer.automation.asana_task_publisher import (
    AsanaTaskPublisher,
    AsanaTaskPublisherError,
    ExistingAsanaTaskMatch,
)
from reasoning_layer.automation.asana_project_resolver import AsanaProjectResolver
from reasoning_layer.automation.gmail_sender_identity import parse_sender_identity
from reasoning_layer.automation.gmail_auto_todo_store import GmailAutoTodoStore
from reasoning_layer.llm.adapter import LLMAdapter
from reasoning_layer.llm.qwen_client import QwenClientError

ALLOWED_CLASSIFICATIONS = {
    "important_customer_requirement",
    "important_meeting",
    "ignore",
}

CUSTOMER_KEYWORDS = (
    "需求",
    "功能请求",
    "报价",
    "合同",
    "采购",
    "上线",
    "问题升级",
    "希望",
    "need",
    "request",
    "requirement",
    "feature",
    "urgent",
    "pricing",
    "quote",
    "contract",
    "procurement",
    "upgrade",
    "escalation",
)

MEETING_KEYWORDS = (
    "meeting",
    "sync",
    "review",
    "demo",
    "call",
    "calendar",
    "invite",
    "会议",
    "评审",
    "讨论",
    "对齐",
    "拜访",
)

TIME_KEYWORDS = (
    "today",
    "tomorrow",
    "next week",
    "am",
    "pm",
    "点",
    "号",
    "日",
    "月",
    "周",
    "星期",
    "时间",
)


@dataclass
class GmailAutoTodoWorker:
    settings: GmailAutoTodoSettings = field(default_factory=load_gmail_auto_todo_settings)
    gmail_settings: GmailSettings = field(default_factory=load_gmail_settings)
    asana_settings: AsanaSettings = field(default_factory=load_gmail_auto_todo_asana_settings)
    llm_adapter: LLMAdapter = field(default_factory=LLMAdapter)
    gmail_connector: GmailConnector | None = None
    asana_publisher: AsanaTaskPublisher | None = None
    store: GmailAutoTodoStore | None = None
    asana_project_resolver: AsanaProjectResolver | None = None
    sleep_fn: Callable[[float], None] = time.sleep
    resolved_asana_project_name: str | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        self.asana_settings = self._resolve_asana_settings(self.asana_settings)
        if self.gmail_connector is None:
            self.gmail_connector = GmailConnector(
                client_secret_file=self.gmail_settings.client_secret_file,
                token_file=self.gmail_settings.token_file,
                query=self.settings.query,
                max_results=self.settings.max_results,
            )
        if self.asana_publisher is None:
            self.asana_publisher = AsanaTaskPublisher(settings=self.asana_settings)
        if self.store is None:
            self.store = GmailAutoTodoStore(
                database_path=self.settings.database_path,
                ignore_ttl_hours=self.settings.ignore_ttl_hours,
            )

    @property
    def target_project_gid(self) -> str:
        return str(self.asana_settings.project_gid or "").strip()

    @property
    def target_project_name_snapshot(self) -> str | None:
        value = str(self.resolved_asana_project_name or self.asana_settings.project_name or "").strip()
        return value or None

    def _resolve_asana_settings(self, settings: AsanaSettings) -> AsanaSettings:
        if settings.project_gid or not settings.project_name:
            return settings
        resolver = self.asana_project_resolver or AsanaProjectResolver(settings=settings)
        resolved = resolver.resolve()
        self.resolved_asana_project_name = resolved.project_name
        return replace(settings, project_gid=resolved.project_gid, project_name=resolved.project_name)

    def process_once(self) -> dict[str, int]:
        self._assert_configured()
        target_project_gid = self.target_project_gid
        target_project_name_snapshot = self.target_project_name_snapshot
        records = self.gmail_connector.fetch_records(cursor=None)
        summary = {"fetched": len(records), "skipped": 0, "created": 0, "ignored": 0, "failed": 0}
        for record in records:
            message_id = str(record.get("message_id", "")).strip()
            thread_id = str(record.get("thread_id", "")).strip()
            if not message_id:
                continue
            existing_record = self.store.get_record(message_id, target_project_gid=target_project_gid)
            if existing_record and existing_record.get("decision_status") == "created":
                self._log_message_result(
                    "skipped_local_created_current_project",
                    message_id,
                    asana_task_gid=str(existing_record.get("asana_task_gid") or "").strip(),
                    target_project_gid=target_project_gid,
                )
                summary["skipped"] += 1
                continue
            if self.store.should_skip(message_id, target_project_gid=target_project_gid):
                self._log_message_result("skipped_ttl", message_id, target_project_gid=target_project_gid)
                summary["skipped"] += 1
                continue

            existing_match = self._find_existing_asana_task(message_id)
            if existing_match is not None:
                recovered_classification = (
                    str(existing_record.get("classification") or "").strip()
                    if existing_record
                    else ""
                ) or existing_match.classification
                self.store.record_created(
                    message_id,
                    thread_id,
                    recovered_classification,
                    existing_match.task_gid,
                    target_project_gid=target_project_gid,
                    target_project_name_snapshot=target_project_name_snapshot,
                )
                sender_value = self._sender_value_from_record(record)
                sender_error = self._sync_sender_field(existing_match.task_gid, sender_value)
                if sender_error:
                    self._log_message_result(
                        "sender_field_sync_failed",
                        message_id,
                        classification=recovered_classification,
                        asana_task_gid=existing_match.task_gid,
                        duplicate_task_gids=list(existing_match.duplicate_task_gids),
                        sender_value=sender_value,
                        error=sender_error,
                        target_project_gid=target_project_gid,
                    )
                else:
                    self._log_message_result(
                        "recovered_from_existing_asana_task_current_project",
                        message_id,
                        asana_task_gid=existing_match.task_gid,
                        classification=recovered_classification,
                        duplicate_task_gids=list(existing_match.duplicate_task_gids),
                        sender_value=sender_value,
                        target_project_gid=target_project_gid,
                    )
                summary["skipped"] += 1
                continue

            decision = self.classify_record(record)
            classification = decision["classification"]
            if classification == "ignore":
                self.store.record_ignored(
                    message_id,
                    thread_id,
                    classification,
                    decision["reason"],
                    target_project_gid=target_project_gid,
                    target_project_name_snapshot=target_project_name_snapshot,
                )
                self._log_message_result(
                    "ignored",
                    message_id,
                    classification=classification,
                    target_project_gid=target_project_gid,
                )
                summary["ignored"] += 1
                continue

            task_notes = self._build_task_notes(record, decision)
            due_on = self._parse_due_on(decision.get("due_hint", ""))
            try:
                task_gid = self.asana_publisher.create_task(
                    title=decision["suggested_title"],
                    notes=task_notes,
                    due_on=due_on,
                    assignee=self.settings.assignee,
                )
            except AsanaTaskPublisherError as exc:
                self.store.record_failed(
                    message_id,
                    thread_id,
                    classification,
                    str(exc),
                    target_project_gid=target_project_gid,
                    target_project_name_snapshot=target_project_name_snapshot,
                )
                self._log_message_result(
                    "failed",
                    message_id,
                    classification=classification,
                    error=str(exc),
                    target_project_gid=target_project_gid,
                )
                summary["failed"] += 1
                continue

            self.store.record_created(
                message_id,
                thread_id,
                classification,
                task_gid,
                target_project_gid=target_project_gid,
                target_project_name_snapshot=target_project_name_snapshot,
            )
            sender_value = self._sender_value_from_record(record)
            sender_error = self._sync_sender_field(task_gid, sender_value)
            if sender_error:
                self._log_message_result(
                    "sender_field_sync_failed",
                    message_id,
                    classification=classification,
                    asana_task_gid=task_gid,
                    sender_value=sender_value,
                    error=sender_error,
                    target_project_gid=target_project_gid,
                )
            else:
                self._log_message_result(
                    "created_new_asana_task_current_project",
                    message_id,
                    classification=classification,
                    asana_task_gid=task_gid,
                    sender_value=sender_value,
                    target_project_gid=target_project_gid,
                )
            summary["created"] += 1
        return summary

    def run_forever(self, *, max_iterations: int | None = None) -> None:
        iterations = 0
        while True:
            try:
                summary = self.process_once()
                print(
                    "Gmail auto todo cycle completed: "
                    f"fetched={summary['fetched']} created={summary['created']} "
                    f"ignored={summary['ignored']} skipped={summary['skipped']} failed={summary['failed']}"
                )
            except Exception as exc:
                print(f"Gmail auto todo cycle failed: {exc}")
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                return
            self.sleep_fn(max(1, int(self.settings.interval_minutes)) * 60)

    def classify_record(self, record: dict[str, Any]) -> dict[str, Any]:
        fallback = self._fallback_decision(record)
        if self.llm_adapter.is_enabled():
            try:
                payload = self.llm_adapter.classify_gmail_for_asana(record)
                return self._normalize_decision(payload, fallback)
            except QwenClientError:
                pass
        return fallback

    def _normalize_decision(self, payload: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
        classification = str(payload.get("classification", "")).strip().lower()
        if classification not in ALLOWED_CLASSIFICATIONS:
            raise QwenClientError(f"unsupported gmail auto-todo classification: {classification}")
        reason = sanitize_text(str(payload.get("reason", "")).strip() or fallback["reason"])
        summary = sanitize_text(str(payload.get("summary", "")).strip() or fallback["summary"])
        due_hint = sanitize_text(str(payload.get("due_hint", "")).strip())
        todo_items = [
            sanitize_text(str(item)).strip()
            for item in payload.get("todo_items", [])
            if str(item).strip()
        ]
        suggested_title = sanitize_text(str(payload.get("suggested_title", "")).strip())
        if classification == "ignore":
            suggested_title = ""
            todo_items = []
            due_hint = ""
        if not suggested_title and classification != "ignore":
            suggested_title = fallback["suggested_title"]
        if not todo_items and classification != "ignore":
            todo_items = list(fallback["todo_items"])
        if not summary:
            summary = fallback["summary"]
        return {
            "classification": classification,
            "reason": reason,
            "summary": summary,
            "suggested_title": suggested_title[:200],
            "todo_items": todo_items[:10],
            "due_hint": due_hint,
        }

    def _fallback_decision(self, record: dict[str, Any]) -> dict[str, Any]:
        subject = sanitize_text(str(record.get("subject", "")).strip())
        body = sanitize_text(str(record.get("body", "")).strip())
        combined = f"{subject}\n{body}".lower()
        due_hint = self._extract_due_hint(subject, body)

        if self._looks_like_important_meeting(combined):
            return {
                "classification": "important_meeting",
                "reason": "Meeting-related language and time signals indicate a high-value meeting follow-up.",
                "summary": self._summarize_text(subject, body),
                "suggested_title": self._build_meeting_title(subject),
                "todo_items": [
                    "Review the meeting purpose, participants, and requested preparation.",
                    "Prepare agenda, materials, and follow-up actions before the meeting.",
                ],
                "due_hint": due_hint,
            }

        if self._looks_like_customer_requirement(record, combined):
            return {
                "classification": "important_customer_requirement",
                "reason": "External customer-style sender and requirement language indicate a customer demand worth tracking.",
                "summary": self._summarize_text(subject, body),
                "suggested_title": self._build_customer_title(subject),
                "todo_items": [
                    "Review the customer request and clarify the requested outcome.",
                    "Confirm owner, response plan, and next communication back to the customer.",
                ],
                "due_hint": due_hint,
            }

        return {
            "classification": "ignore",
            "reason": "The unread email does not match the important customer requirement or important meeting patterns.",
            "summary": self._summarize_text(subject, body),
            "suggested_title": "",
            "todo_items": [],
            "due_hint": "",
        }

    def _looks_like_customer_requirement(self, record: dict[str, Any], combined_text: str) -> bool:
        return self._is_external_sender(record) and any(keyword in combined_text for keyword in CUSTOMER_KEYWORDS)

    def _looks_like_important_meeting(self, combined_text: str) -> bool:
        has_meeting_language = any(keyword in combined_text for keyword in MEETING_KEYWORDS)
        has_time_signal = any(keyword in combined_text for keyword in TIME_KEYWORDS) or bool(
            re.search(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b", combined_text)
        )
        return has_meeting_language and has_time_signal

    def _is_external_sender(self, record: dict[str, Any]) -> bool:
        sender_domain = self._email_domain(str(record.get("sender", "")))
        receiver_domains = {self._email_domain(item) for item in self._extract_emails(str(record.get("receiver", "")))}
        receiver_domains.discard("")
        if not sender_domain:
            return False
        if receiver_domains:
            return sender_domain not in receiver_domains
        return True

    def _build_task_notes(self, record: dict[str, Any], decision: dict[str, Any]) -> str:
        todo_items = decision.get("todo_items", [])
        checklist = "\n".join(f"- {item}" for item in todo_items) if todo_items else "- Review the email and decide next steps."
        return "\n".join(
            [
                f"Email subject: {record.get('subject', '')}",
                f"From: {record.get('sender', '')}",
                f"To: {record.get('receiver', '')}",
                f"Email time: {record.get('timestamp', '')}",
                f"Classification: {decision.get('classification', '')}",
                f"Summary: {decision.get('summary', '')}",
                "",
                "Suggested to-do:",
                checklist,
                "",
                f"Gmail message_id: {record.get('message_id', '')}",
                f"Gmail thread_id: {record.get('thread_id', '')}",
            ]
        ).strip()

    def _parse_due_on(self, due_hint: str) -> str | None:
        normalized = sanitize_text(due_hint).strip()
        if not normalized:
            return None
        try:
            import dateparser

            parsed = dateparser.parse(
                normalized,
                settings={"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": True},
            )
            if parsed is not None:
                return parsed.date().isoformat()
        except Exception:
            pass
        match = re.search(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b", normalized)
        if match:
            year, month, day = match.groups()
            return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
        return None

    def _extract_due_hint(self, subject: str, body: str) -> str:
        combined = f"{subject}\n{body}"
        patterns = (
            r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:\s+\d{1,2}:\d{2}(?:\s?[APMapm]{2})?)?\b",
            r"(?:今天|明天|后天|下周[一二三四五六日天]?|星期[一二三四五六日天])",
        )
        for pattern in patterns:
            match = re.search(pattern, combined)
            if match:
                return match.group(0)
        return ""

    def _summarize_text(self, subject: str, body: str) -> str:
        preferred = subject or body
        cleaned = re.sub(r"\s+", " ", sanitize_text(preferred)).strip()
        return cleaned[:280]

    def _build_customer_title(self, subject: str) -> str:
        title_subject = self._clean_subject(subject)
        return f"Customer request: {title_subject or 'Review unread customer email'}"

    def _build_meeting_title(self, subject: str) -> str:
        title_subject = self._clean_subject(subject)
        return f"Important meeting: {title_subject or 'Review unread meeting email'}"

    def _clean_subject(self, subject: str) -> str:
        cleaned = re.sub(r"^(re|fw|fwd)\s*:\s*", "", sanitize_text(subject), flags=re.IGNORECASE).strip()
        return cleaned[:120]

    def _extract_emails(self, value: str) -> list[str]:
        return re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", value or "")

    def _email_domain(self, value: str) -> str:
        emails = self._extract_emails(value)
        if not emails:
            return ""
        return emails[0].split("@", 1)[-1].lower()

    def _assert_configured(self) -> None:
        if not self.gmail_settings.is_configured:
            raise RuntimeError("gmail oauth files are not configured for the gmail auto todo worker")
        if not str(self.asana_settings.access_token or "").strip():
            raise RuntimeError("asana access token is not configured for the gmail auto todo worker")
        if not str(self.asana_settings.project_name or "").strip():
            raise RuntimeError(
                "gmail auto todo target Asana project name is not configured. "
                "Set GMAIL_AUTO_TODO_ASANA_PROJECT_NAME."
            )
        if not str(self.asana_settings.project_gid or "").strip():
            raise RuntimeError(
                "gmail auto todo target Asana project could not be resolved. "
                "Check GMAIL_AUTO_TODO_ASANA_PROJECT_NAME."
            )

    def _find_existing_asana_task(self, gmail_message_id: str) -> ExistingAsanaTaskMatch | None:
        finder = getattr(self.asana_publisher, "find_existing_task_by_gmail_message_id", None)
        if finder is None:
            return None
        return finder(gmail_message_id)

    def _sender_value_from_record(self, record: dict[str, Any]) -> str:
        parsed_sender = parse_sender_identity(str(record.get("sender", "")))
        return parsed_sender.sender_value

    def _sync_sender_field(self, task_gid: str, sender_value: str) -> str:
        if not sender_value:
            return "sender value is empty"
        syncer = getattr(self.asana_publisher, "sync_sender_field", None)
        if syncer is None:
            return "asana sender field sync is not available"
        try:
            syncer(task_gid=task_gid, sender_value=sender_value)
        except AsanaTaskPublisherError as exc:
            return str(exc)
        return ""

    def _log_message_result(
        self,
        outcome: str,
        gmail_message_id: str,
        *,
        classification: str = "",
        asana_task_gid: str = "",
        error: str = "",
        duplicate_task_gids: list[str] | None = None,
        sender_value: str = "",
        target_project_gid: str = "",
    ) -> None:
        parts = [f"gmail auto todo result={outcome}", f"message_id={gmail_message_id}"]
        if classification:
            parts.append(f"classification={classification}")
        if asana_task_gid:
            parts.append(f"asana_task_gid={asana_task_gid}")
        if target_project_gid:
            parts.append(f"target_project_gid={target_project_gid}")
        if sender_value:
            parts.append(f"sender_value={sender_value!r}")
        if duplicate_task_gids:
            parts.append(f"duplicate_task_gids={duplicate_task_gids}")
        if error:
            parts.append(f"error={error}")
        print(" ".join(parts))
