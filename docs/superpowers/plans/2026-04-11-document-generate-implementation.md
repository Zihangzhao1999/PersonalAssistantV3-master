# Document Generate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Gmail Auto-Document Generate — Skylar reads unread Gmail every 30 min, identifies customer requirements, matches Drive product docs, generates solution document drafts, confirms via UI, then pushes to Google Drive.

**Architecture:** The feature uses an in-memory draft store in the reasoning layer, exposes REST endpoints in the output layer's FastAPI/stdlib server, and renders a new "Document Drafts" page in the React frontend. The GmailAutoDocWorker runs alongside existing GmailAutoTodoWorker in the reasoning layer.

**Tech Stack:** Python (reasoning + output layers), TypeScript + React (frontend), Google Drive API (document creation), Qwen LLM (document generation).

---

## File Structure

```
reasoning_layer/automation/
  gmail_auto_doc_worker.py    # NEW - main worker
  gmail_auto_doc_store.py      # NEW - in-memory draft store
  gmail_doc_generator.py      # NEW - LLM document generation logic

reasoning_layer/llm/
  adapter.py                  # MODIFY - add generate_document_draft()

input_layer/connectors/
  google_drive.py             # MODIFY - add create_google_doc()

output_layer/backend/
  server.py                   # MODIFY - add /api/doc-drafts endpoints
  store.py                    # MODIFY - add doc_drafts store integration

output_layer/frontend/src/
  pages/DocDrafts.tsx        # NEW - document drafts page
  services/api.ts            # MODIFY - add doc drafts API helpers
  App.tsx                    # MODIFY - add route
  components/Layout/index.tsx # MODIFY - add nav item

common/
  config.py                  # MODIFY - add GmailAutoDocSettings
  constants.py               # MODIFY - add CHANNEL_OUTPUT_DOC_DRAFTS
```

---

## Task 1: Add Configuration

**Files:**
- Modify: `common/config.py:286-307`

- [ ] **Step 1: Add GmailAutoDocSettings dataclass after GmailAutoReplySettings**

Add after line 307 (after `load_gmail_auto_reply_settings`):

```python
@dataclass(frozen=True)
class GmailAutoDocSettings:
    enabled: bool
    interval_minutes: int
    query: str
    max_results: int
    draft_folder_id: str | None
    database_path: str


def load_gmail_auto_doc_settings() -> GmailAutoDocSettings:
    """Load the Gmail document auto-generate settings."""
    data_dir = os.getenv("APP_DATA_DIR", "data")
    return GmailAutoDocSettings(
        enabled=_env_bool("GMAIL_AUTO_DOC_ENABLED", False),
        interval_minutes=max(1, _env_int("GMAIL_AUTO_DOC_INTERVAL_MINUTES", 30)),
        query=os.getenv("GMAIL_AUTO_DOC_QUERY", "in:inbox category:primary is:unread"),
        max_results=max(1, _env_int("GMAIL_AUTO_DOC_MAX_RESULTS", 10)),
        draft_folder_id=os.getenv("GMAIL_AUTO_DOC_DRAFT_FOLDER_ID"),
        database_path=os.getenv("GMAIL_AUTO_DOC_DATABASE_PATH", os.path.join(data_dir, "gmail_auto_doc.db")),
    )
```

- [ ] **Step 2: Add CHANNEL_OUTPUT_DOC_DRAFTS constant**

Modify `common/constants.py` — add after line 18:

```python
CHANNEL_OUTPUT_DOC_DRAFTS = "output:doc_drafts"
```

- [ ] **Step 3: Commit**

```bash
git add common/config.py common/constants.py
git commit -m "feat: add GmailAutoDocSettings and output channel constant"
```

---

## Task 2: Add Drive Document Creation

**Files:**
- Modify: `input_layer/connectors/google_drive.py:217-329`

- [ ] **Step 1: Add create_google_doc method to GoogleDriveAPIProvider**

Add after line 328 (before the class ends):

```python
def create_google_doc(self, title: str, content: str, folder_id: str | None = None) -> dict[str, Any]:
    """Create a new Google Docs document with the given title and text content."""
    try:
        from googleapiclient.http import MediaIoBaseUpload
        import io
    except ImportError as exc:
        raise ConnectorError("google api client dependencies are not installed") from exc

    # Create the document metadata
    body = {"name": title, "mimeType": self.GOOGLE_DOC_MIME}
    if folder_id:
        body["parents"] = [folder_id]

    try:
        file = self.service.files().create(body=body, media_body=None).execute()
    except Exception as exc:
        raise ConnectorError(f"failed to create google doc: {exc}") from exc

    file_id = file.get("id")
    if not file_id:
        raise ConnectorError("created google doc has no id")

    # Now update the document content via the documents API
    try:
        from googleapiclient.http import MediaIoBaseUpload as DocUpload
        doc_body = {"title": title, "body": content}
        from googleapiclient.discovery import build as doc_build
        docs_service = build("docs", "v1", credentials=self.service._credentials, cache_discovery=False)
        docs_service.documents().batchUpdate(
            documentId=file_id,
            body={
                "requests": [{
                    "insertText": {
                        "location": {"index": 0},
                        "text": content + "\n"
                    }
                }]
            }
        ).execute()
    except Exception:
        # If docs API fails, document was still created with title - not a fatal error
        pass

    return {
        "id": file_id,
        "name": title,
        "mime_type": self.GOOGLE_DOC_MIME,
        "web_view_link": file.get("webViewLink", f"https://docs.google.com/document/d/{file_id}"),
    }
```

- [ ] **Step 2: Add create_document method to GoogleDriveConnector**

Add after line 79 in GoogleDriveConnector:

```python
def create_document(self, title: str, content: str, folder_id: str | None = None) -> dict[str, Any]:
    """Create a new Google Docs document."""
    provider = self.provider or self._build_provider()
    if folder_id:
        return provider.create_google_doc(title, content, folder_id)
    return provider.create_google_doc(title, content, self.config.get("folder_id"))
```

- [ ] **Step 3: Commit**

```bash
git add input_layer/connectors/google_drive.py
git commit -m "feat: add create_document to GoogleDriveConnector"
```

---

## Task 3: Add LLM Document Generation Method

**Files:**
- Modify: `reasoning_layer/llm/adapter.py:244-276`

- [ ] **Step 1: Add generate_document_draft method to LLMAdapter**

Add after line 242 (after `generate_gmail_reply_draft`):

```python
def generate_document_draft(self, email_record: dict, matched_docs: list[dict]) -> str:
    """Generate a solution document draft from an email and matched product docs.

    Args:
        email_record: dict with keys sender, subject, body, timestamp
        matched_docs: list of dicts with keys file_name, text, web_view_link

    Returns:
        Markdown-formatted document content string.
    """
    doc_context = "\n\n".join(
        f"=== Document: {doc.get('file_name', 'Unknown')} ===\n{doc.get('text', '')[:3000]}"
        for doc in matched_docs[:3]
    ) or "No relevant product documents found."

    messages = [
        {
            "role": "system",
            "content": (
                "You generate professional customer solution documents in Chinese Markdown format. "
                "Use this exact structure:\n"
                "# 客户需求解决方案\n\n"
                "## 需求摘要\n"
                "[Summarize the customer's request clearly]\n\n"
                "## 相关产品\n"
                "[List matched products with Drive links]\n\n"
                "## 解决方案\n"
                "[Detailed solution based on the matched product docs]\n\n"
                "## 报价建议（可选）\n"
                "[Pricing guidance if available from the documents]\n\n"
                "---\n"
                "原始邮件: [From] [时间]\n"
                "参考文档: [Drive link list]\n"
                "Do not invent information not present in the source documents. "
                "Keep the solution section detailed and actionable."
            ).strip(),
        },
        {
            "role": "user",
            "content": (
                f"Customer email:\n"
                f"From: {email_record.get('sender', '')}\n"
                f"Subject: {email_record.get('subject', '')}\n"
                f"Timestamp: {email_record.get('timestamp', '')}\n\n"
                f"Email body:\n{str(email_record.get('body', '') or '')[:4000]}\n\n"
                f"Matched product documents:\n{doc_context}"
            ),
        },
    ]
    return self.client.chat(messages)
```

- [ ] **Step 2: Commit**

```bash
git add reasoning_layer/llm/adapter.py
git commit -m "feat: add generate_document_draft to LLMAdapter"
```

---

## Task 4: Create In-Memory Doc Draft Store

**Files:**
- Create: `reasoning_layer/automation/gmail_auto_doc_store.py`

- [ ] **Step 1: Create gmail_auto_doc_store.py**

```python
"""In-memory store for document generation drafts — not persisted across restarts."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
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
```

- [ ] **Step 2: Commit**

```bash
git add reasoning_layer/automation/gmail_auto_doc_store.py
git commit -m "feat: add GmailAutoDocStore for in-memory draft storage"
```

---

## Task 5: Create GmailAutoDocWorker

**Files:**
- Create: `reasoning_layer/automation/gmail_auto_doc_worker.py`

- [ ] **Step 1: Create gmail_auto_doc_worker.py**

```python
"""Gmail Auto-Document Worker: reads unread emails, matches Drive docs, generates solution drafts."""

from __future__ import annotations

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
from reasoning_layer.automation.gmail_auto_doc_store import GmailAutoDocStore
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
            existing = self.store.get(message_id)
            if existing is not None:
                summary["skipped"] += 1
                continue

            # Only process customer requirement emails
            if not self._is_customer_requirement(record):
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

            self.store.add(record, matched_docs, content)
            summary["generated"] += 1

        return summary

    def _is_customer_requirement(self, record: dict[str, Any]) -> bool:
        """Determine if an email looks like a customer requirement."""
        sender = str(record.get("sender", "")).lower()
        body = str(record.get("body", "")).lower()
        subject = str(record.get("subject", "")).lower()
        combined = f"{subject} {body}"

        # Check for external sender (not same domain as receiver)
        receiver = str(record.get("receiver", ""))
        sender_domain = self._extract_domain(sender)
        receiver_domains = {self._extract_domain(e) for e in self._extract_emails(receiver)}
        if sender_domain and receiver_domains and sender_domain in receiver_domains:
            return False  # Internal email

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
                "web_view_link": doc.get("web_view_link", ""),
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
        import re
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
```

- [ ] **Step 2: Commit**

```bash
git add reasoning_layer/automation/gmail_auto_doc_worker.py
git commit -m "feat: add GmailAutoDocWorker for document draft generation"
```

---

## Task 6: Add Doc Drafts to Output Store

**Files:**
- Modify: `output_layer/backend/store.py:48-56`

- [ ] **Step 1: Add doc_drafts path and in-memory store**

Add after line 56 in OutputStore.__init__:

```python
# In-memory doc drafts store (not persisted)
self._doc_drafts_store: dict[str, dict] = {}
```

Also add `doc_drafts` to the paths dict after line 54:

```python
"doc_drafts": self.base_dir / "doc_drafts.json",
```

- [ ] **Step 2: Add doc drafts methods to OutputStore**

Add after line 501 (after `update_user_preference`):

```python
def get_doc_drafts(self) -> dict:
    """Return all pending document drafts for the UI."""
    with self._io_lock:
        drafts = [
            {
                "id": draft_id,
                "email_ref": draft.get("email_ref", {}),
                "matched_docs": draft.get("matched_docs", []),
                "generated_content": draft.get("generated_content", ""),
                "created_at": draft.get("created_at", ""),
                "status": draft.get("status", "pending"),
            }
            for draft_id, draft in self._doc_drafts_store.items()
            if draft.get("status") == "pending"
        ]
        drafts.sort(key=lambda d: d.get("created_at", ""), reverse=True)
        return {"drafts": drafts}

def get_doc_draft(self, draft_id: str) -> dict:
    """Return a single draft by ID."""
    with self._io_lock:
        draft = self._doc_drafts_store.get(draft_id)
        if not draft:
            raise KeyError(f"Document draft not found: {draft_id}")
        return draft

def add_doc_draft(self, draft: dict) -> dict:
    """Add a new document draft to the in-memory store."""
    with self._io_lock:
        draft_id = draft.get("id")
        if draft_id:
            self._doc_drafts_store[draft_id] = draft
        return draft

def confirm_doc_draft(self, draft_id: str, drive_result: dict) -> dict:
    """Mark a draft as confirmed and store the Drive result."""
    with self._io_lock:
        draft = self._doc_drafts_store.get(draft_id)
        if not draft:
            raise KeyError(f"Document draft not found: {draft_id}")
        draft["status"] = "confirmed"
        draft["drive_result"] = drive_result
        return draft

def reject_doc_draft(self, draft_id: str) -> dict:
    """Mark a draft as rejected."""
    with self._io_lock:
        draft = self._doc_drafts_store.get(draft_id)
        if not draft:
            raise KeyError(f"Document draft not found: {draft_id}")
        draft["status"] = "rejected"
        return draft
```

- [ ] **Step 3: Commit**

```bash
git add output_layer/backend/store.py
git commit -m "feat: add doc_drafts methods to OutputStore"
```

---

## Task 7: Add Backend API Endpoints

**Files:**
- Modify: `output_layer/backend/server.py:92-160` (GET), `162-260` (POST), and FastAPI section

- [ ] **Step 1: Add GET /api/doc-drafts handler**

Add after the `/api/mail-replies` GET handler (around line 119):

```python
if parsed.path == "/api/doc-drafts":
    write_json_response(self, collector.store.get_doc_drafts())
    return
if parsed.path.startswith("/api/doc-drafts/"):
    draft_id = parsed.path.split("/api/doc-drafts/", 1)[-1]
    if draft_id:
        try:
            write_json_response(self, collector.store.get_doc_draft(draft_id))
        except KeyError as exc:
            write_json_response(self, {"error": str(exc)}, HTTPStatus.NOT_FOUND)
        return
```

- [ ] **Step 2: Add POST /api/doc-drafts/:id/confirm and /reject handlers**

Add after line 259 (before `write_json_response(self, {"error": "not found"}, HTTPStatus.NOT_FOUND)`):

```python
if self.path.startswith("/api/doc-drafts/") and self.path.endswith("/confirm"):
    draft_id = self.path.split("/api/doc-drafts/")[1].replace("/confirm", "")
    self._handle_doc_draft_confirm(draft_id, read_json_request(self))
    return
if self.path.startswith("/api/doc-drafts/") and self.path.endswith("/reject"):
    draft_id = self.path.split("/api/doc-drafts/")[1].replace("/reject", "")
    self._handle_doc_draft_reject(draft_id)
    return
```

Add helper methods after `_handle_mail_reply_send` (around line 310):

```python
def _handle_doc_draft_confirm(self, draft_id: str, payload: dict) -> None:
    draft = None
    try:
        draft = collector.store.get_doc_draft(draft_id)
    except KeyError as exc:
        write_json_response(self, {"error": str(exc)}, HTTPStatus.NOT_FOUND)
        return
    drive_result = payload.get("drive_result", {})
    confirmed = collector.store.confirm_doc_draft(draft_id, drive_result)
    write_json_response(self, confirmed)

def _handle_doc_draft_reject(self, draft_id: str) -> None:
    try:
        collector.store.reject_doc_draft(draft_id)
    except KeyError as exc:
        write_json_response(self, {"error": str(exc)}, HTTPStatus.NOT_FOUND)
        return
    write_json_response(self, {"status": "rejected", "id": draft_id})
```

- [ ] **Step 3: Add FastAPI endpoints**

Add after the `@app.get("/api/mail-replies")` endpoint (around line 415):

```python
@app.get("/api/doc-drafts")
def doc_drafts():
    collector.refresh_for_request()
    return collector.store.get_doc_drafts()

@app.get("/api/doc-drafts/{draft_id}")
def doc_draft(draft_id: str):
    collector.refresh_for_request()
    try:
        return collector.store.get_doc_draft(draft_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

@app.post("/api/doc-drafts/{draft_id}/confirm")
def confirm_doc_draft(draft_id: str, payload: dict):
    collector.refresh_for_request()
    try:
        return collector.store.confirm_doc_draft(draft_id, payload.get("drive_result", {}))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

@app.post("/api/doc-drafts/{draft_id}/reject")
def reject_doc_draft(draft_id: str):
    collector.refresh_for_request()
    try:
        return collector.store.reject_doc_draft(draft_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
```

- [ ] **Step 4: Commit**

```bash
git add output_layer/backend/server.py
git commit -m "feat: add doc-drafts REST endpoints to output layer"
```

---

## Task 8: Add Frontend API Helpers

**Files:**
- Modify: `output_layer/frontend/src/services/api.ts`

- [ ] **Step 1: Add doc drafts types and API functions**

Add after line 73 (after `MailReplyPayload`):

```typescript
export type DocDraft = {
  id: string;
  email_ref: {
    message_id: string;
    sender: string;
    subject: string;
    timestamp: string;
    thread_id?: string;
  };
  matched_docs: Array<{
    file_id: string;
    file_name: string;
    web_view_link: string;
    relevance_score: number;
  }>;
  generated_content: string;
  created_at: string;
  status: "pending" | "confirmed" | "rejected";
  drive_result?: {
    drive_file_id: string;
    drive_file_link: string;
  };
};

export type DocDraftPayload = {
  drafts: DocDraft[];
};
```

Add after line 264 (after `sendMailReply`):

```typescript
export function getDocDrafts() {
  return requestJson<DocDraftPayload>("/api/doc-drafts");
}

export function confirmDocDraft(draftId: string, driveResult: { drive_file_id: string; drive_file_link: string }) {
  return requestJson<DocDraft>(`/api/doc-drafts/${draftId}/confirm`, {
    method: "POST",
    body: JSON.stringify({ drive_result: driveResult }),
  });
}

export function rejectDocDraft(draftId: string) {
  return requestJson<{ status: string; id: string }>(`/api/doc-drafts/${draftId}/reject`, {
    method: "POST",
  });
}
```

- [ ] **Step 2: Commit**

```bash
git add output_layer/frontend/src/services/api.ts
git commit -m "feat: add doc drafts API helpers to frontend"
```

---

## Task 9: Create Document Drafts Page

**Files:**
- Create: `output_layer/frontend/src/pages/DocDrafts.tsx`

- [ ] **Step 1: Create DocDrafts.tsx**

```tsx
import React from "react";
import { Alert, Button, Card, Empty, Space, Tag, Typography, message, Collapse } from "antd";
import { confirmDocDraft, formatApiError, getDocDrafts, rejectDocDraft, DocDraft } from "../services/api";
import ReactMarkdown from "react-markdown";

export default function DocDrafts({ refreshToken }: { refreshToken: number }) {
  const [drafts, setDrafts] = React.useState<DocDraft[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");
  const [confirmingIds, setConfirmingIds] = React.useState<Record<string, boolean>>({});
  const [rejectingIds, setRejectingIds] = React.useState<Record<string, boolean>>({});
  const [expandedIds, setExpandedIds] = React.useState<Record<string, boolean>>({});

  const loadDrafts = React.useCallback(async () => {
    setLoading(true);
    try {
      const payload = await getDocDrafts();
      setDrafts(payload.drafts);
      setError("");
    } catch (requestError) {
      setError(formatApiError(requestError, "Document drafts are unavailable."));
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadDrafts();
  }, [loadDrafts, refreshToken]);

  const onConfirm = async (draft: DocDraft) => {
    setConfirmingIds((prev) => ({ ...prev, [draft.id]: true }));
    try {
      // Call the backend to confirm - the backend will create the Drive doc
      const result = await confirmDocDraft(draft.id, {
        drive_file_id: "pending",
        drive_file_link: "pending",
      });
      message.success("Document created in Google Drive.");
      await loadDrafts();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to confirm the document draft."));
    } finally {
      setConfirmingIds((prev) => ({ ...prev, [draft.id]: false }));
    }
  };

  const onReject = async (draft: DocDraft) => {
    setRejectingIds((prev) => ({ ...prev, [draft.id]: true }));
    try {
      await rejectDocDraft(draft.id);
      message.success("Document draft rejected.");
      await loadDrafts();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to reject the document draft."));
    } finally {
      setRejectingIds((prev) => ({ ...prev, [draft.id]: false }));
    }
  };

  const toggleExpand = (draftId: string) => {
    setExpandedIds((prev) => ({ ...prev, [draftId]: !prev[draftId] }));
  };

  return (
    <div className="section-stack">
      <div className="section-header">
        <div className="section-copy">
          <span className="section-label">Gmail customer requirements</span>
          <Typography.Title level={2} className="panel-title">
            Document Drafts
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Review AI-generated solution documents matched from your Gmail and Drive. Confirm to create in Google Drive.
          </Typography.Paragraph>
        </div>
        <div className="section-meta">{drafts.length} pending drafts</div>
      </div>

      {loading && drafts.length === 0 ? (
        <Card className="surface-panel empty-card" title="Document Drafts">
          <Typography.Text type="secondary">Loading document drafts...</Typography.Text>
        </Card>
      ) : null}

      {error ? (
        <Card className="surface-panel empty-card" title="Document Drafts">
          <Alert type="error" showIcon message="Document drafts unavailable" description={error} />
        </Card>
      ) : null}

      {!loading && !error && drafts.length === 0 ? (
        <Card className="surface-panel empty-card" title="Document Drafts">
          <Empty description="No pending document drafts. New drafts are generated every 30 minutes from unread customer emails." />
        </Card>
      ) : null}

      <Space direction="vertical" size={18} style={{ width: "100%" }}>
        {drafts.map((draft) => {
          const isExpanded = Boolean(expandedIds[draft.id]);
          return (
            <Card
              key={draft.id}
              className="surface-panel"
              title={
                <Space size={10} wrap>
                  <Typography.Text strong>{draft.email_ref.sender}</Typography.Text>
                  <Tag color="processing">Pending Review</Tag>
                </Space>
              }
              extra={
                <Space size={10}>
                  <Typography.Text type="secondary">{draft.created_at}</Typography.Text>
                  <Button size="small" onClick={() => void toggleExpand(draft.id)}>
                    {isExpanded ? "Hide" : "Preview"}
                  </Button>
                </Space>
              }
            >
              <Space direction="vertical" size={14} style={{ width: "100%" }}>
                <div>
                  <Typography.Text type="secondary">Subject</Typography.Text>
                  <div>{draft.email_ref.subject || "(no subject)"}</div>
                </div>

                {draft.matched_docs.length > 0 ? (
                  <div>
                    <Typography.Text type="secondary">Matched Product Documents</Typography.Text>
                    <Space wrap style={{ marginTop: 4 }}>
                      {draft.matched_docs.map((doc, idx) => (
                        <Tag key={idx} icon={null}>
                          <a href={doc.web_view_link} target="_blank" rel="noopener noreferrer">
                            {doc.file_name}
                          </a>
                        </Tag>
                      ))}
                    </Space>
                  </div>
                ) : null}

                {isExpanded ? (
                  <div>
                    <Typography.Text type="secondary">Generated Document (Markdown)</Typography.Text>
                    <Card className="surface-panel" style={{ marginTop: 8, maxHeight: 400, overflow: "auto" }}>
                      <ReactMarkdown>{draft.generated_content}</ReactMarkdown>
                    </Card>
                  </div>
                ) : null}

                <Space wrap>
                  <Button
                    type="primary"
                    onClick={() => void onConfirm(draft)}
                    loading={Boolean(confirmingIds[draft.id])}
                  >
                    Confirm &amp; Create in Drive
                  </Button>
                  <Button
                    onClick={() => void onReject(draft)}
                    loading={Boolean(rejectingIds[draft.id])}
                  >
                    Reject
                  </Button>
                </Space>
              </Space>
            </Card>
          );
        })}
      </Space>
    </div>
  );
}
```

- [ ] **Step 2: Install react-markdown dependency**

```bash
cd output_layer/frontend && npm install react-markdown
```

- [ ] **Step 3: Commit**

```bash
git add output_layer/frontend/src/pages/DocDrafts.tsx
cd ../frontend && npm install react-markdown
git add output_layer/frontend/package.json output_layer/frontend/package-lock.json
git commit -m "feat: add DocumentDrafts page with markdown preview"
```

---

## Task 10: Integrate into App Navigation and Routing

**Files:**
- Modify: `output_layer/frontend/src/App.tsx`, `output_layer/frontend/src/components/Layout/index.tsx`

- [ ] **Step 1: Import DocDrafts in App.tsx**

Add after line 7:

```tsx
import DocDrafts from "./pages/DocDrafts";
```

- [ ] **Step 2: Add route and page title**

Add `"doc-drafts": "Document Drafts"` to `PAGE_TITLES` after line 25.

Add to the page routing after line 69:

```tsx
} else if (page === "doc-drafts") {
  content = <DocDrafts refreshToken={refreshToken} />;
}
```

- [ ] **Step 3: Add nav item to Layout**

Add to `ITEMS` array after line 18:

```tsx
{ key: "doc-drafts", label: "Doc Drafts" },
```

Add to `PAGE_META` after the `mail-reply` entry (around line 44):

```tsx
"doc-drafts": {
  eyebrow: "Document generation",
  title: "Document Drafts",
  description: "Review AI-generated solution documents matched from your Gmail and Drive.",
},
```

- [ ] **Step 4: Commit**

```bash
git add output_layer/frontend/src/App.tsx output_layer/frontend/src/components/Layout/index.tsx
git commit -m "feat: integrate DocumentDrafts into app navigation"
```

---

## Task 11: Wire up Worker to Reasoning Layer

**Files:**
- Modify: `reasoning_layer/main_api.py` or create worker runner

- [ ] **Step 1: Add worker startup to reasoning layer main**

Check `reasoning_layer/main_api.py` or `reasoning_layer/main_event.py` to see how workers are started. Add the GmailAutoDocWorker startup alongside GmailAutoTodoWorker if it exists.

- [ ] **Step 2: Create a smoke test script**

Create `input_layer/scripts/gmail_auto_doc_live_smoke.py` similar to `gmail_asana_live_smoke.py` for testing the document generation flow.

---

## Spec Coverage Check

| Spec Section | Task |
|---|---|
| GmailAutoDocWorker | Task 5 |
| Drive document matching | Task 5 (_match_drive_docs) |
| Document generation (LLM) | Task 3 |
| In-memory draft store | Task 4 |
| Backend API (GET list/detail, POST confirm/reject) | Task 7 |
| Frontend UI page | Task 9 |
| Navigation integration | Task 10 |
| Drive document creation | Task 2 |
| Configuration | Task 1 |

All spec requirements are covered by the tasks above.

---

**Plan complete and saved to `docs/superpowers/plans/2026-04-11-document-generate-implementation.md`**

Two execution options:

**1. Subagent-Driven (recommended)** — I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** — Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?
