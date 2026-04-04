from __future__ import annotations

from dataclasses import dataclass, field, replace

from common.config import AsanaSettings, GmailSettings, load_gmail_auto_todo_asana_settings, load_gmail_settings
from input_layer.connectors.gmail import GmailConnector
from reasoning_layer.automation.asana_project_resolver import AsanaProjectResolver
from reasoning_layer.automation.asana_task_publisher import AsanaTaskPublisher, AsanaTaskPublisherError
from reasoning_layer.automation.gmail_sender_identity import parse_sender_identity


@dataclass
class SenderFieldBackfillService:
    asana_settings: AsanaSettings = field(default_factory=load_gmail_auto_todo_asana_settings)
    gmail_settings: GmailSettings = field(default_factory=load_gmail_settings)
    asana_publisher: AsanaTaskPublisher | None = None
    gmail_connector: GmailConnector | None = None
    asana_project_resolver: AsanaProjectResolver | None = None
    resolved_asana_project_name: str | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        self.asana_settings = self._resolve_asana_settings(self.asana_settings)
        if self.asana_publisher is None:
            self.asana_publisher = AsanaTaskPublisher(settings=self.asana_settings)
        if self.gmail_connector is None and self.gmail_settings.is_configured:
            self.gmail_connector = GmailConnector(
                client_secret_file=self.gmail_settings.client_secret_file,
                token_file=self.gmail_settings.token_file,
                query=self.gmail_settings.query,
                max_results=self.gmail_settings.max_results,
            )

    def run(self) -> dict[str, int]:
        if self.asana_publisher is None or self.asana_publisher.provider is None:
            raise RuntimeError("asana publisher is not configured for sender backfill")
        if not self.asana_settings.is_configured:
            raise RuntimeError("asana token or project gid is not configured for sender backfill")

        summary = {
            "scanned": 0,
            "eligible": 0,
            "updated": 0,
            "skipped": 0,
            "failed": 0,
            "gmail_fallback_used": 0,
        }
        next_cursor: str | None = None
        provider = self.asana_publisher.provider
        while True:
            task_refs, next_cursor = provider.list_project_task_refs(
                project_gid=self.asana_settings.project_gid,
                cursor=next_cursor,
                limit=100,
            )
            if not task_refs:
                break
            for task_ref in task_refs:
                task_gid = str(task_ref.get("gid", "")).strip()
                if not task_gid:
                    continue
                summary["scanned"] += 1
                task = provider.get_task(task_gid)
                notes = str(task.get("notes", "") or "")
                message_id = self.asana_publisher.extract_gmail_message_id(notes)
                if not message_id:
                    summary["skipped"] += 1
                    continue
                summary["eligible"] += 1
                raw_sender = self.asana_publisher.extract_sender_raw_value(notes)
                used_gmail_fallback = False
                if not raw_sender and self.gmail_connector is not None:
                    try:
                        raw_sender = self.gmail_connector.get_message_sender(message_id)
                        used_gmail_fallback = bool(raw_sender)
                    except Exception:
                        raw_sender = ""
                sender_value = parse_sender_identity(raw_sender).sender_value
                if not sender_value:
                    summary["failed"] += 1
                    continue
                try:
                    self.asana_publisher.sync_sender_field(
                        task_gid=task_gid,
                        sender_value=sender_value,
                    )
                except AsanaTaskPublisherError:
                    summary["failed"] += 1
                    continue
                if used_gmail_fallback:
                    summary["gmail_fallback_used"] += 1
                summary["updated"] += 1
            if not next_cursor:
                break
        return summary

    def _resolve_asana_settings(self, settings: AsanaSettings) -> AsanaSettings:
        if settings.project_gid or not settings.project_name:
            return settings
        resolver = self.asana_project_resolver or AsanaProjectResolver(settings=settings)
        resolved = resolver.resolve()
        self.resolved_asana_project_name = resolved.project_name
        return replace(settings, project_gid=resolved.project_gid, project_name=resolved.project_name)
