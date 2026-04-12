"""Gmail Auto-Document Worker: reads unread emails, matches Drive docs, generates solution drafts."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from common.config import (
    GmailAutoDocSettings,
    GmailSettings,
    GoogleDriveSettings,
    load_gmail_auto_doc_settings,
    load_gmail_settings,
    load_google_drive_settings,
)
from input_layer.connectors.gmail import GmailConnector
from input_layer.connectors.google_drive import GoogleDriveConnector
from reasoning_layer.automation.gmail_auto_doc_store import DocDraft, GmailAutoDocStore
from reasoning_layer.llm.adapter import LLMAdapter


@dataclass
class GmailAutoDocWorker:
    settings: GmailAutoDocSettings = field(default_factory=load_gmail_auto_doc_settings)
    gmail_settings: GmailSettings = field(default_factory=load_gmail_settings)
    drive_settings: GoogleDriveSettings = field(default_factory=load_google_drive_settings)
    llm_adapter: LLMAdapter = field(default_factory=LLMAdapter)
    gmail_connector: GmailConnector | None = None
    drive_connector: GoogleDriveConnector | None = None
    store: GmailAutoDocStore | None = None
    sleep_fn: Callable[[float], None] = time.sleep

    def __post_init__(self) -> None:
        if self.gmail_connector is None:
            self.gmail_connector = GmailConnector(
                client_secret_file=self.gmail_settings.client_secret_file,
                token_file=self.gmail_settings.token_file,
                query=self.settings.query,
                max_results=self.settings.max_results,
            )
        if self.drive_connector is None:
            self.drive_connector = GoogleDriveConnector(
                client_secret_file=self.drive_settings.client_secret_file,
                token_file=self.drive_settings.token_file,
                folder_name=self.drive_settings.folder_name,
            )
        if self.store is None:
            self.store = GmailAutoDocStore()

    def process_once(self) -> dict[str, int]:
        if not self.settings.enabled:
            return {"fetched": 0, "matched": 0, "generated": 0, "skipped": 0}

        try:
            records = self.gmail_connector.fetch_records(cursor=None)
        except Exception as exc:
            print(f"GmailAutoDocWorker: failed to fetch emails: {exc}")
            return {"fetched": 0, "matched": 0, "generated": 0, "skipped": 0}

        summary = {"fetched": len(records), "matched": 0, "generated": 0, "skipped": 0}

        for record in records:
            message_id = str(record.get("message_id", "")).strip()
            if not message_id:
                continue

            # Check if already processed (simple in-memory dedup by message_id)
            # Note: store uses draft_id (uuid), not message_id, so we check by sender+subject combo
            existing_pending = self.store.list_pending()
            is_duplicate = any(
                d.email_ref.get("message_id") == message_id for d in existing_pending
            )
            if is_duplicate:
                summary["skipped"] += 1
                continue

            # Only process customer requirement emails
            if not self._is_customer_requirement(record):
                print(f"[DEBUG] Skipped: {record.get('subject')} | sender={record.get('sender')} receiver={record.get('receiver')}")
                summary["skipped"] += 1
                continue

            # Match relevant Drive documents
            matched_docs = self._match_drive_docs(record)
            summary["matched"] += 1

            # Generate document draft
            try:
                content = self.llm_adapter.generate_document_draft(record, matched_docs)
            except Exception as exc:
                print(f"GmailAutoDocWorker: LLM generation failed for {message_id}: {exc}")
                summary["skipped"] += 1
                continue

            draft = self.store.add(record, matched_docs, content)
            summary["generated"] += 1

            # Submit draft to Output API so it appears in UI
            self._submit_draft_to_api(draft)

        return summary

    def _is_customer_requirement(self, record: dict[str, Any]) -> bool:
        """Determine if an email looks like a customer requirement."""
        sender = str(record.get("sender", "")).lower()
        body = str(record.get("body", "")).lower()
        subject = str(record.get("subject", "")).lower()
        combined = f"{subject} {body}"

        # Check for external sender (not same email as receiver)
        receiver = str(record.get("receiver", ""))
        sender_emails = set(self._extract_emails(sender))
        receiver_emails = set(self._extract_emails(receiver))
        if sender_emails & receiver_emails:
            return False  # Internal email (same sender and receiver)

        # Customer requirement keywords
        customer_keywords = (
            "需求", "功能请求", "报价", "合同", "采购", "上线", "问题升级",
            "need", "request", "requirement", "feature", "pricing",
            "quote", "contract", "procurement", "upgrade", "escalation",
        )
        return any(kw in combined for kw in customer_keywords)

    def _match_drive_docs(self, record: dict[str, Any], top_n: int = 3) -> list[dict[str, Any]]:
        """Find the most relevant Drive documents for the given email."""
        try:
            docs = self.drive_connector.fetch_records(cursor=None)
        except Exception as exc:
            print(f"GmailAutoDocWorker: failed to fetch Drive docs: {exc}")
            return []

        subject = str(record.get("subject", "")).lower()
        body = str(record.get("body", "")).lower()[:2000]
        query_text = f"{subject} {body}"

        # Simple keyword-based scoring
        scored: list[tuple[int, dict[str, Any]]] = []
        for doc in docs:
            doc_text = str(doc.get("text", "")).lower()
            score = self._calculate_relevance(query_text, doc_text)
            if score > 0:
                scored.append((score, doc))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for score, doc in scored[:top_n]:
            results.append({
                "file_id": doc.get("file_id", ""),
                "file_name": doc.get("file_name", ""),
                "web_view_link": doc.get("webViewLink", ""),
                "relevance_score": score,
                "text": doc.get("text", "")[:1000],
            })
        return results

    def _calculate_relevance(self, query: str, document: str) -> int:
        """Simple keyword overlap scoring."""
        query_words = set(query.split())
        doc_words = set(document.split())
        # Filter to meaningful words (length > 2)
        query_words = {w for w in query_words if len(w) > 2}
        doc_words = {w for w in doc_words if len(w) > 2}
        if not query_words:
            return 0
        overlap = len(query_words & doc_words)
        return overlap

    def _extract_emails(self, value: str) -> list[str]:
        return re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2}", value or "")

    def _extract_domain(self, value: str) -> str:
        emails = self._extract_emails(value)
        if not emails:
            return ""
        return emails[0].split("@", 1)[-1].lower()

    def run_forever(self, *, max_iterations: int | None = None) -> None:
        iterations = 0
        while True:
            summary = self.process_once()
            print(
                "GmailAutoDoc cycle completed: "
                f"fetched={summary['fetched']} matched={summary['matched']} "
                f"generated={summary['generated']} skipped={summary['skipped']}"
            )
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                return
            self.sleep_fn(max(1, int(self.settings.interval_minutes)) * 60)

    def _submit_draft_to_api(self, draft: DocDraft) -> None:
        """Submit a generated draft to the Output API for UI display."""
        import json
        try:
            import urllib.request
        except ImportError:
            return

        payload = {
            "id": draft.id,
            "email_ref": draft.email_ref,
            "matched_docs": [
                {
                    "file_id": doc.get("file_id", ""),
                    "file_name": doc.get("file_name", ""),
                    "web_view_link": doc.get("web_view_link", ""),
                }
                for doc in draft.matched_docs
            ],
            "generated_content": draft.generated_content,
            "status": draft.status,
            "created_at": draft.created_at,
        }

        try:
            req = urllib.request.Request(
                "http://127.0.0.1:8002/api/doc-drafts/submit",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as response:
                response.read()
        except Exception as exc:
            print(f"GmailAutoDocWorker: failed to submit draft to API: {exc}")
