"""In-memory store for document generation drafts — not persisted across restarts."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass
class DocDraft:
    id: str
    email_ref: dict[str, Any]
    matched_docs: list[dict[str, Any]]
    generated_content: str
    created_at: str
    status: str = "pending"  # pending | confirmed | rejected


class GmailAutoDocStore:
    """Thread-safe in-memory store for document draft objects."""

    def __init__(self) -> None:
        self._drafts: dict[str, DocDraft] = {}
        self._lock = threading.RLock()

    def add(self, email_record: dict, matched_docs: list[dict], generated_content: str) -> DocDraft:
        draft = DocDraft(
            id=str(uuid.uuid4()),
            email_ref={
                "message_id": str(email_record.get("message_id", "")).strip(),
                "sender": str(email_record.get("sender", "")).strip(),
                "subject": str(email_record.get("subject", "")).strip(),
                "timestamp": str(email_record.get("timestamp", "")).strip(),
                "thread_id": str(email_record.get("thread_id", "")).strip(),
            },
            matched_docs=list(matched_docs),
            generated_content=generated_content,
            created_at=datetime.now(timezone.utc).isoformat(),
            status="pending",
        )
        with self._lock:
            self._drafts[draft.id] = draft
        return draft

    def get(self, draft_id: str) -> DocDraft | None:
        with self._lock:
            return self._drafts.get(draft_id)

    def list_pending(self) -> list[DocDraft]:
        with self._lock:
            return [d for d in self._drafts.values() if d.status == "pending"]

    def mark_confirmed(self, draft_id: str) -> DocDraft | None:
        with self._lock:
            draft = self._drafts.get(draft_id)
            if draft:
                draft.status = "confirmed"
            return draft

    def mark_rejected(self, draft_id: str) -> DocDraft | None:
        with self._lock:
            draft = self._drafts.get(draft_id)
            if draft:
                draft.status = "rejected"
            return draft

    def remove(self, draft_id: str) -> bool:
        with self._lock:
            if draft_id in self._drafts:
                del self._drafts[draft_id]
                return True
            return False

    def clear_confirmed(self) -> None:
        """Remove all confirmed drafts to free memory."""
        with self._lock:
            self._drafts = {k: v for k, v in self._drafts.items() if v.status != "confirmed"}
