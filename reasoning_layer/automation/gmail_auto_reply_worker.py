from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Callable

from common.bus import get_bus
from common.config import GmailAutoReplySettings, GmailSettings, load_gmail_auto_reply_settings, load_gmail_settings
from common.constants import CHANNEL_OUTPUT_MAIL_REPLIES
from common.models import MailReplyDraft
from common.utils import sanitize_text, stable_event_id, utc_now
from input_layer.connectors.gmail import GmailConnector
from reasoning_layer.automation.gmail_sender_identity import parse_sender_identity
from reasoning_layer.llm.adapter import LLMAdapter
from reasoning_layer.llm.qwen_client import QwenClientError

AUTO_REPLY_SKIP_PATTERN = re.compile(r"(no-?reply|do-?not-?reply|mailer-daemon|postmaster)", re.IGNORECASE)


@dataclass
class GmailAutoReplyWorker:
    settings: GmailAutoReplySettings = field(default_factory=load_gmail_auto_reply_settings)
    gmail_settings: GmailSettings = field(default_factory=load_gmail_settings)
    llm_adapter: LLMAdapter = field(default_factory=LLMAdapter)
    gmail_connector: GmailConnector | None = None
    bus: object = field(default_factory=get_bus)
    sleep_fn: Callable[[float], None] = time.sleep

    def __post_init__(self) -> None:
        if self.gmail_connector is None:
            self.gmail_connector = GmailConnector(
                client_secret_file=self.gmail_settings.client_secret_file,
                token_file=self.gmail_settings.token_file,
                query=self.settings.query,
                max_results=self.settings.max_results,
            )

    def process_once(self) -> dict[str, int]:
        records = self.gmail_connector.fetch_records(cursor=None)
        drafts: list[dict] = []
        summary = {"fetched": len(records), "generated": 0, "skipped": 0, "published": 0}
        for record in records:
            sender_identity = parse_sender_identity(str(record.get("sender", "")))
            if not self._is_replyable_sender(sender_identity.email):
                summary["skipped"] += 1
                continue
            drafts.append(self._build_reply_draft(record, sender_identity).to_dict())
            summary["generated"] += 1
        self.bus.publish(CHANNEL_OUTPUT_MAIL_REPLIES, {"drafts": drafts})
        summary["published"] = 1
        return summary

    def run_forever(self, *, max_iterations: int | None = None) -> None:
        iterations = 0
        while True:
            try:
                summary = self.process_once()
                print(
                    "Gmail auto reply cycle completed: "
                    f"fetched={summary['fetched']} generated={summary['generated']} "
                    f"skipped={summary['skipped']} published={summary['published']}"
                )
            except Exception as exc:
                print(f"Gmail auto reply cycle failed: {exc}")
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                return
            self.sleep_fn(max(60, self.settings.interval_minutes * 60))

    def _is_replyable_sender(self, sender_email: str) -> bool:
        normalized = sanitize_text(sender_email).strip().lower()
        if not normalized:
            return False
        if "@" not in normalized:
            return False
        return AUTO_REPLY_SKIP_PATTERN.search(normalized) is None

    def _build_reply_draft(self, record: dict, sender_identity) -> MailReplyDraft:
        subject, body = self._generate_reply_content(record, sender_identity)
        now = utc_now()
        return MailReplyDraft(
            draft_id=stable_event_id("mailreply", str(record.get("message_id", "")).strip()),
            gmail_message_id=str(record.get("message_id", "")).strip(),
            gmail_thread_id=str(record.get("thread_id", "")).strip(),
            sender_name=sender_identity.display_name,
            sender_email=sender_identity.email,
            original_subject=str(record.get("subject", "")).strip(),
            subject=subject,
            body=body,
            source_excerpt=self._source_excerpt(record),
            source_details=self._source_details(record),
            generated_at=now,
            updated_at=now,
        )

    def _generate_reply_content(self, record: dict, sender_identity) -> tuple[str, str]:
        if self.llm_adapter.is_enabled():
            try:
                payload = self.llm_adapter.generate_gmail_reply_draft(record)
                subject = sanitize_text(payload.get("subject", "")).strip()
                body = sanitize_text(payload.get("body", "")).strip()
                if subject and body:
                    return subject, body
            except QwenClientError:
                pass
        return self._fallback_reply_content(record, sender_identity)

    def _fallback_reply_content(self, record: dict, sender_identity) -> tuple[str, str]:
        original_subject = sanitize_text(record.get("subject", "")).strip()
        subject = original_subject if original_subject.lower().startswith("re:") else f"Re: {original_subject or 'Your email'}"
        greeting_target = sender_identity.display_name or sender_identity.email or "there"
        body = (
            f"Hello {greeting_target},\n\n"
            f"Thank you for your email regarding \"{original_subject or 'your message'}\". "
            "I have received it and will review the details shortly.\n\n"
            "Best regards,\n"
            "Skylar"
        )
        return subject, body

    def _source_excerpt(self, record: dict) -> str:
        body = sanitize_text(record.get("body", "")).strip()
        if not body:
            return ""
        excerpt = re.sub(r"\s+", " ", body)
        return excerpt[:400]

    def _source_details(self, record: dict) -> str:
        """Keep the readable Gmail body for operator review without summarizing it."""
        return sanitize_text(record.get("body", "")).strip()
