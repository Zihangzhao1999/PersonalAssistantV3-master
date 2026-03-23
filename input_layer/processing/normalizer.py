"""Connector-specific normalization into the shared organizational event shape."""

from __future__ import annotations

from common.models import NormalizedRecord
from common.utils import parse_datetime, stable_hash


class Normalizer:
    """Translate heterogeneous source payloads into a common normalized record model."""
    def normalize(self, source: str, source_category: str, record: dict) -> NormalizedRecord:
        """Dispatch to the source-specific normalizer while keeping the public API uniform."""
        handler = getattr(self, f"_normalize_{source}", self._normalize_generic)
        return handler(source_category, record)

    def _normalize_gmail(self, source_category: str, record: dict) -> NormalizedRecord:
        """Normalize Gmail messages into the shared email event contract."""
        actor = record.get("sender", "")
        participants = [value for value in [record.get("receiver")] if value]
        content = {
            "subject": record.get("subject", ""),
            "body": record.get("body", ""),
            "thread_id": record.get("thread_id", ""),
            "message_id": record.get("message_id", ""),
        }
        dedupe_key = stable_hash(f"gmail:{content['message_id']}:{content['subject']}:{content['body']}")
        return NormalizedRecord(
            source="gmail",
            source_category=source_category,
            actor=actor,
            participants=participants,
            content=content,
            timestamp=parse_datetime(record.get("timestamp")),
            metadata={"message_id": record.get("message_id", "")},
            event_type="EMAIL_RECEIVED",
            dedupe_key=dedupe_key,
        )

    def _normalize_outlook(self, source_category: str, record: dict) -> NormalizedRecord:
        recipients = record.get("recipients") or []
        if isinstance(recipients, str):
            recipients = [recipients]
        content = {
            "subject": record.get("subject", ""),
            "body": record.get("body", ""),
            "conversation_id": record.get("conversation_id", ""),
            "message_id": record.get("message_id", ""),
        }
        dedupe_key = stable_hash(f"outlook:{content['message_id']}:{content['subject']}:{content['body']}")
        return NormalizedRecord(
            source="outlook",
            source_category=source_category,
            actor=record.get("sender", ""),
            participants=[value for value in recipients if value],
            content=content,
            timestamp=parse_datetime(record.get("timestamp")),
            metadata={"message_id": record.get("message_id", "")},
            event_type="EMAIL_RECEIVED",
            dedupe_key=dedupe_key,
        )

    def _normalize_asana(self, source_category: str, record: dict) -> NormalizedRecord:
        """Normalize Asana task payloads into project/task events."""
        content = {
            "task_name": record.get("task_name", ""),
            "project": record.get("project", ""),
            "status": record.get("status", ""),
            "due_date": record.get("due_date", ""),
            "description": record.get("description", ""),
            "permalink_url": record.get("permalink_url", ""),
        }
        dedupe_key = stable_hash(f"asana:{record.get('task_id')}:{content['status']}:{content['description']}")
        return NormalizedRecord(
            source="asana",
            source_category=source_category,
            actor=record.get("assignee", "unassigned"),
            participants=[value for value in [record.get("project_owner")] if value],
            content=content,
            timestamp=parse_datetime(record.get("updated_at") or record.get("created_at")),
            metadata={"task_id": record.get("task_id", "")},
            event_type="TASK_UPDATED" if content["status"] else "TASK_CREATED",
            dedupe_key=dedupe_key,
        )

    def _normalize_feishu(self, source_category: str, record: dict) -> NormalizedRecord:
        content = {
            "task_name": record.get("task_name", ""),
            "project": record.get("project", ""),
            "status": record.get("status", ""),
            "due_date": record.get("due_date", ""),
            "priority": record.get("priority", ""),
            "description": record.get("description", ""),
        }
        dedupe_key = stable_hash(f"feishu:{record.get('task_id')}:{content['status']}:{content['due_date']}")
        return NormalizedRecord(
            source="feishu",
            source_category=source_category,
            actor=record.get("assignee", "unassigned"),
            participants=[value for value in [record.get("project_owner")] if value],
            content=content,
            timestamp=parse_datetime(record.get("updated_at") or record.get("created_at")),
            metadata={"task_id": record.get("task_id", "")},
            event_type="TASK_UPDATED" if content["status"] else "TASK_CREATED",
            dedupe_key=dedupe_key,
        )

    def _normalize_jira(self, source_category: str, record: dict) -> NormalizedRecord:
        content = {
            "task_name": record.get("summary", ""),
            "project": record.get("project_key", ""),
            "status": record.get("status", ""),
            "due_date": record.get("due_date", ""),
            "issue_type": record.get("issue_type", ""),
            "description": record.get("description", ""),
        }
        dedupe_key = stable_hash(f"jira:{record.get('issue_id')}:{content['status']}:{content['due_date']}")
        return NormalizedRecord(
            source="jira",
            source_category=source_category,
            actor=record.get("assignee", "unassigned"),
            participants=[value for value in [record.get("reporter")] if value],
            content=content,
            timestamp=parse_datetime(record.get("updated_at") or record.get("created_at")),
            metadata={"issue_id": record.get("issue_id", "")},
            event_type="TASK_UPDATED" if content["status"] else "TASK_CREATED",
            dedupe_key=dedupe_key,
        )

    def _normalize_local_docs(self, source_category: str, record: dict) -> NormalizedRecord:
        content = {
            "file_name": record.get("file_name", ""),
            "body": record.get("text", ""),
            "file_type": record.get("file_type", ""),
        }
        dedupe_key = stable_hash(f"document:{record.get('file_id')}:{record.get('modified_time')}")
        return NormalizedRecord(
            source="local_docs",
            source_category=source_category,
            actor=record.get("owner", "local-user"),
            content=content,
            timestamp=parse_datetime(record.get("modified_time")),
            metadata={"file_id": record.get("file_id", "")},
            event_type="DOCUMENT_CREATED",
            dedupe_key=dedupe_key,
        )

    def _normalize_google_drive(self, source_category: str, record: dict) -> NormalizedRecord:
        """Normalize Google Drive files into document update events."""
        content = {
            "file_name": record.get("file_name", ""),
            "body": record.get("text", ""),
            "mime_type": record.get("mime_type", ""),
            "web_view_link": record.get("web_view_link", ""),
            "drive_file_id": record.get("file_id", ""),
        }
        dedupe_key = stable_hash(f"google_drive:{record.get('file_id')}:{record.get('modified_time')}")
        return NormalizedRecord(
            source="google_drive",
            source_category=source_category,
            actor=record.get("owner", "google-drive-user"),
            content=content,
            timestamp=parse_datetime(record.get("modified_time")),
            metadata={"file_id": record.get("file_id", ""), "web_view_link": record.get("web_view_link", "")},
            event_type="DOCUMENT_UPDATED",
            dedupe_key=dedupe_key,
        )

    def _normalize_rss(self, source_category: str, record: dict) -> NormalizedRecord:
        content = {
            "subject": record.get("title", ""),
            "body": record.get("summary", ""),
            "link": record.get("link", ""),
        }
        dedupe_key = stable_hash(f"rss:{record.get('link')}:{record.get('title')}")
        return NormalizedRecord(
            source="rss",
            source_category=source_category,
            actor=record.get("source", "rss"),
            content=content,
            timestamp=parse_datetime(record.get("published_time")),
            metadata={"link": record.get("link", "")},
            event_type="NEWS_MENTIONED",
            dedupe_key=dedupe_key,
        )

    def _normalize_hubspot(self, source_category: str, record: dict) -> NormalizedRecord:
        content = {
            "contact_name": record.get("contact_name", ""),
            "company": record.get("company", ""),
            "deal_stage": record.get("deal_stage", ""),
            "deal_value": record.get("deal_value", ""),
            "activity_type": record.get("activity_type", ""),
        }
        dedupe_key = stable_hash(f"crm:{record.get('contact_id')}:{record.get('timestamp')}:{content['deal_stage']}")
        return NormalizedRecord(
            source="hubspot",
            source_category=source_category,
            actor=record.get("owner", record.get("contact_name", "crm-user")),
            participants=[value for value in [record.get("contact_name")] if value],
            content=content,
            timestamp=parse_datetime(record.get("timestamp")),
            metadata={"contact_id": record.get("contact_id", ""), "deal_id": record.get("deal_id", "")},
            event_type="CLIENT_INTERACTION",
            dedupe_key=dedupe_key,
        )

    def _normalize_generic(self, source_category: str, record: dict) -> NormalizedRecord:
        """Best-effort fallback for sources that do not yet have a dedicated adapter."""
        content = {key: value for key, value in record.items() if key not in {"actor", "participants", "timestamp"}}
        dedupe_key = stable_hash(str(sorted(record.items())))
        return NormalizedRecord(
            source="generic",
            source_category=source_category,
            actor=record.get("actor", "system"),
            participants=list(record.get("participants", [])),
            content=content,
            timestamp=parse_datetime(record.get("timestamp")),
            metadata={},
            event_type="EVENT",
            dedupe_key=dedupe_key,
        )
