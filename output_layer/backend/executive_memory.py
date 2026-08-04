from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from email.utils import parseaddr
from pathlib import Path
from typing import Any, Callable, TypeVar
from uuid import uuid4

from common.config import load_executive_memory_settings, load_gmail_settings
from common.utils import ensure_directory, sanitize_text, stable_event_id, utc_now
from input_layer.connectors.gmail import GmailConnector
from reasoning_layer.automation.gmail_sender_identity import parse_sender_identity

T = TypeVar("T")


PUBLIC_EMAIL_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "msn.com",
    "yahoo.com",
    "icloud.com",
    "me.com",
    "qq.com",
    "163.com",
    "126.com",
}

EXECUTIVE_TITLE_KEYWORDS = [
    "Chief Executive Officer",
    "Chief Financial Officer",
    "Chief Technology Officer",
    "Chief Operating Officer",
    "Chief Product Officer",
    "Chief Marketing Officer",
    "Co-founder",
    "Co Founder",
    "Founder",
    "President",
    "Director",
    "Head of",
    "CEO",
    "CFO",
    "CTO",
    "COO",
    "CPO",
    "CMO",
    "VP",
    "董事长",
    "首席执行官",
    "首席财务官",
    "首席技术官",
    "首席运营官",
    "总经理",
    "副总裁",
    "总裁",
    "合伙人",
    "创始人",
]

EMAIL_PATTERN = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[A-Za-z]{2,}")
MACHINE_SENDER_PATTERN = re.compile(
    r"(^|[._-])(no-?reply|do-?not-?reply|mailer-daemon|postmaster|notification|notifications)([._-]|@|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ExecutiveCandidate:
    name: str
    email: str
    title: str
    company: str
    domain: str
    source: str
    gmail_message_id: str
    confidence: float
    matched_keywords: list[str]
    rule: str
    source_excerpt: str
    observed_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_executive_candidates(record: dict[str, Any]) -> list[ExecutiveCandidate]:
    """Extract executive candidates from one normalized Gmail record."""
    sender_identity = parse_sender_identity(str(record.get("sender", "")))
    sender_name = sender_identity.display_name
    sender_email = _normalize_email(sender_identity.email)
    if _is_machine_sender(sender_email):
        return []
    subject = sanitize_text(record.get("subject", "")).strip()
    body = sanitize_text(record.get("body", "")).strip()
    text_blob = "\n".join(part for part in [sender_name, subject, body] if part)
    matched_keywords = _matched_title_keywords(text_blob)
    body_candidates = _extract_body_line_candidates(record, body)
    if not sender_email and not body_candidates:
        return []

    domain = _domain_from_email(sender_email)
    title = _extract_title(text_blob, matched_keywords) if matched_keywords else ""
    candidate_name = sender_name or _name_from_text_near_title(body, matched_keywords) or _name_from_email(sender_email)
    candidates: list[ExecutiveCandidate] = []
    if sender_email:
        candidates.append(
            ExecutiveCandidate(
                name=candidate_name,
                email=sender_email,
                title=title,
                company=_infer_company(domain, body),
                domain=domain,
                source="gmail",
                gmail_message_id=sanitize_text(record.get("message_id", "")).strip(),
                confidence=_confidence(candidate_name, sender_email, matched_keywords),
                matched_keywords=matched_keywords,
                rule="sender_with_executive_title_keyword" if matched_keywords else "sender_contact",
                source_excerpt=_source_excerpt(body or subject),
                observed_at=sanitize_text(record.get("timestamp", "")).strip() or utc_now().isoformat(),
            )
        )
    seen = {candidate.email for candidate in candidates if candidate.email}
    for candidate in body_candidates:
        if candidate.email and candidate.email in seen:
            continue
        candidates.append(candidate)
        if candidate.email:
            seen.add(candidate.email)
    return candidates


class ExecutiveMemoryStore:
    """SQLite-backed executive memory with automatic Gmail domain grouping."""

    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path)
        ensure_directory(self.database_path.parent)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.database_path))
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.executescript(
                """
                CREATE TABLE IF NOT EXISTS executives (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    identity_key TEXT NOT NULL,
                    name TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    company TEXT NOT NULL DEFAULT '',
                    domain TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'gmail',
                    gmail_message_id TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    hidden INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    UNIQUE(user_id, identity_key)
                );

                CREATE TABLE IF NOT EXISTS executive_groups (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    group_type TEXT NOT NULL DEFAULT 'manual',
                    domain TEXT NOT NULL DEFAULT '',
                    deleted INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS executive_group_members (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    executive_id TEXT NOT NULL,
                    group_id TEXT NOT NULL,
                    added_by TEXT NOT NULL DEFAULT 'auto',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    removed_at TEXT,
                    UNIQUE(user_id, executive_id, group_id)
                );

                CREATE TABLE IF NOT EXISTS executive_group_overrides (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    executive_id TEXT NOT NULL,
                    group_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(user_id, executive_id, group_id, action)
                );

                CREATE TABLE IF NOT EXISTS executive_sources (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    executive_id TEXT NOT NULL,
                    gmail_message_id TEXT NOT NULL,
                    snippet TEXT NOT NULL DEFAULT '',
                    matched_keywords_json TEXT NOT NULL DEFAULT '[]',
                    rule TEXT NOT NULL DEFAULT '',
                    observed_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, executive_id, gmail_message_id, rule)
                );

                CREATE TABLE IF NOT EXISTS executive_summaries (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    executive_id TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    source_types_json TEXT NOT NULL DEFAULT '[]',
                    model TEXT NOT NULL DEFAULT 'fallback',
                    generated_at TEXT NOT NULL,
                    next_refresh_at TEXT NOT NULL,
                    deleted_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(user_id, executive_id)
                );
                """
            )
            self._migrate_executive_groups_manual_uniqueness(connection)
            self._ensure_executive_summaries_deleted_at(connection)
            cursor.executescript(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_executive_groups_domain_unique
                ON executive_groups(user_id, group_type, domain)
                WHERE group_type = 'domain';
                """
            )
            connection.commit()

    def _migrate_executive_groups_manual_uniqueness(self, connection: sqlite3.Connection) -> None:
        cursor = connection.cursor()
        cursor.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'executive_groups'")
        row = cursor.fetchone()
        if row is None:
            return
        table_sql = " ".join(str(row["sql"] or "").split()).lower()
        if "unique(user_id, group_type, domain)" not in table_sql:
            return
        legacy_table = f"executive_groups_legacy_{uuid4().hex}"
        cursor.execute(f"ALTER TABLE executive_groups RENAME TO {legacy_table}")
        cursor.execute(
            """
            CREATE TABLE executive_groups (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                group_type TEXT NOT NULL DEFAULT 'manual',
                domain TEXT NOT NULL DEFAULT '',
                deleted INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cursor.execute(
            f"""
            INSERT INTO executive_groups (
                id, user_id, name, description, group_type, domain, deleted, created_at, updated_at
            )
            SELECT id, user_id, name, description, group_type, domain, deleted, created_at, updated_at
            FROM {legacy_table}
            """
        )
        cursor.execute(f"DROP TABLE {legacy_table}")

    def _ensure_executive_summaries_deleted_at(self, connection: sqlite3.Connection) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA table_info(executive_summaries)")
        columns = {row["name"] for row in cursor.fetchall()}
        if "deleted_at" not in columns:
            cursor.execute("ALTER TABLE executive_summaries ADD COLUMN deleted_at TEXT NOT NULL DEFAULT ''")

    def _with_schema_retry(self, operation: Callable[[], T]) -> T:
        try:
            return operation()
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            self._initialize()
            return operation()

    def sync_from_gmail(self, user_id: str, *, max_results: int | None = None, query: str | None = None) -> dict[str, Any]:
        gmail_settings = load_gmail_settings()
        memory_settings = load_executive_memory_settings()
        if not gmail_settings.is_configured:
            raise RuntimeError("Gmail OAuth files are not configured; set GMAIL_CLIENT_SECRET_FILE and GMAIL_TOKEN_FILE.")
        connector = GmailConnector(
            client_secret_file=gmail_settings.client_secret_file,
            token_file=gmail_settings.token_file,
            query=query or memory_settings.query,
            max_results=max_results or memory_settings.max_results,
        )
        return self.sync_gmail_records(user_id, connector.fetch_records(cursor=None))

    def sync_gmail_records(self, user_id: str, records: list[dict[str, Any]]) -> dict[str, Any]:
        summary = {
            "scanned": len(records),
            "extracted": 0,
            "created": 0,
            "updated": 0,
            "skipped": 0,
            "groups_created": 0,
            "members_added": 0,
            "errors": [],
        }
        for record in records:
            try:
                sender_email = _normalize_email(parse_sender_identity(str(record.get("sender", ""))).email)
                if _is_machine_sender(sender_email):
                    self._hide_contact_by_email(user_id, sender_email)
                    summary["skipped"] += 1
                    continue
                candidates = extract_executive_candidates(record)
                if not candidates:
                    summary["skipped"] += 1
                    continue
                summary["extracted"] += len(candidates)
                for candidate in candidates:
                    result = self._upsert_candidate(user_id, candidate)
                    summary["created"] += int(result["created"])
                    summary["updated"] += int(not result["created"])
                    summary["groups_created"] += int(result["group_created"])
                    summary["members_added"] += int(result["member_added"])
            except Exception as exc:  # pragma: no cover - defensive per-record isolation
                summary["errors"].append(str(exc))
        return summary

    def list_executives(self, user_id: str, *, search: str = "", group_id: str | None = None) -> dict[str, Any]:
        def _query() -> dict[str, Any]:
            with closing(self._connect()) as connection:
                rows = self._select_executives(connection, user_id, search=search, group_id=group_id)
                return {"executives": [self._executive_payload(connection, dict(row)) for row in rows]}

        return self._with_schema_retry(_query)

    def find_executive_by_email(self, user_id: str, email: str) -> dict[str, Any] | None:
        normalized = _normalize_email(email)
        if not normalized:
            return None
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT * FROM executives
                WHERE user_id = ? AND lower(email) = ? AND hidden = 0
                LIMIT 1
                """,
                (user_id, normalized),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            return self._executive_payload(connection, dict(row))

    def save_manual_contact_from_mail_reply(self, user_id: str, draft: dict[str, Any]) -> dict[str, Any]:
        email = _normalize_email(str(draft.get("sender_email", "")))
        if not email:
            raise ValueError("Mail reply sender email is required.")
        name = sanitize_text(draft.get("sender_name", "")).strip() or _name_from_email(email)
        domain = _domain_from_email(email)
        body = sanitize_text(draft.get("source_details") or draft.get("source_excerpt") or draft.get("body") or "").strip()
        candidate = ExecutiveCandidate(
            name=name,
            email=email,
            title="",
            company=_infer_company(domain, body),
            domain=domain,
            source="mail_reply",
            gmail_message_id=sanitize_text(draft.get("gmail_message_id", "")).strip(),
            confidence=_confidence(name, email, []),
            matched_keywords=[],
            rule="manual_mail_reply_sender",
            source_excerpt=_source_excerpt(body or draft.get("original_subject", "")),
            observed_at=sanitize_text(draft.get("updated_at") or draft.get("generated_at") or "").strip() or utc_now().isoformat(),
        )
        self._upsert_candidate(user_id, candidate, allow_machine=True)
        executive = self.find_executive_by_email(user_id, email)
        if executive is None:
            raise RuntimeError(f"Executive contact was not saved for sender: {email}")
        return executive

    def get_executive(self, user_id: str, executive_id: str) -> dict[str, Any]:
        with closing(self._connect()) as connection:
            row = self._get_executive_row(connection, user_id, executive_id)
            if row is None:
                raise KeyError(f"Executive not found: {executive_id}")
            return self._executive_payload(connection, dict(row), include_sources=True)

    def list_weekly_summaries(
        self,
        user_id: str,
        *,
        summary_generator: Callable[[dict[str, Any]], dict[str, Any] | str | None] | None = None,
    ) -> dict[str, Any]:
        """Return contact memory summaries, regenerating stale entries at most weekly."""

        def _query() -> dict[str, Any]:
            generated = 0
            reused = 0
            with closing(self._connect()) as connection:
                rows = self._select_executives(connection, user_id)
                summaries: list[dict[str, Any]] = []
                for row in rows:
                    executive = self._executive_payload(connection, dict(row), include_sources=True)
                    existing = self._get_summary_row(connection, user_id, executive["id"])
                    existing_payload = dict(existing) if existing is not None else None
                    if (
                        existing_payload is not None
                        and existing_payload.get("deleted_at")
                        and _summary_is_fresh(existing_payload["generated_at"])
                    ):
                        reused += 1
                        continue
                    if existing_payload is None or existing_payload.get("deleted_at") or not _summary_is_fresh(existing_payload["generated_at"]):
                        summary = self._generate_weekly_summary(executive, summary_generator=summary_generator)
                        existing = self._upsert_summary(connection, user_id, executive["id"], summary)
                        generated += 1
                    else:
                        reused += 1
                    summaries.append(self._summary_payload(executive, dict(existing)))
                connection.commit()
            return {"summaries": summaries, "generated": generated, "reused": reused}

        return self._with_schema_retry(_query)

    def delete_weekly_summary(self, user_id: str, summary_id: str) -> None:
        """Hide one generated contact summary until its next weekly refresh window."""
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT id FROM executive_summaries WHERE user_id = ? AND id = ?",
                (user_id, summary_id),
            )
            if cursor.fetchone() is None:
                raise KeyError(f"Executive summary not found: {summary_id}")
            cursor.execute(
                "UPDATE executive_summaries SET deleted_at = ?, updated_at = ? WHERE user_id = ? AND id = ?",
                (now, now, user_id, summary_id),
            )
            connection.commit()

    def update_executive(self, user_id: str, executive_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        allowed = {"name", "email", "title", "company", "domain", "notes"}
        now = utc_now().isoformat()
        fields = {key: sanitize_text(value).strip() for key, value in updates.items() if key in allowed}
        if not fields:
            return self.get_executive(user_id, executive_id)
        assignments = ", ".join(f"{field} = ?" for field in fields)
        values = list(fields.values())
        values.extend([now, user_id, executive_id])
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            if self._get_executive_row(connection, user_id, executive_id) is None:
                raise KeyError(f"Executive not found: {executive_id}")
            cursor.execute(
                f"UPDATE executives SET {assignments}, updated_at = ? WHERE user_id = ? AND id = ?",
                values,
            )
            connection.commit()
        return self.get_executive(user_id, executive_id)

    def hide_executive(self, user_id: str, executive_id: str) -> None:
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            if self._get_executive_row(connection, user_id, executive_id) is None:
                raise KeyError(f"Executive not found: {executive_id}")
            cursor.execute(
                "UPDATE executives SET hidden = 1, updated_at = ? WHERE user_id = ? AND id = ?",
                (now, user_id, executive_id),
            )
            cursor.execute(
                "UPDATE executive_group_members SET removed_at = ?, updated_at = ? WHERE user_id = ? AND executive_id = ? AND removed_at IS NULL",
                (now, now, user_id, executive_id),
            )
            connection.commit()

    def list_groups(self, user_id: str) -> dict[str, Any]:
        def _query() -> dict[str, Any]:
            with closing(self._connect()) as connection:
                cursor = connection.cursor()
                cursor.execute(
                    """
                    SELECT * FROM executive_groups
                    WHERE user_id = ? AND deleted = 0
                    ORDER BY group_type = 'domain' DESC, lower(name)
                    """,
                    (user_id,),
                )
                groups = [self._group_payload(connection, dict(row)) for row in cursor.fetchall()]
                return {"groups": groups}

        return self._with_schema_retry(_query)

    def get_group(self, user_id: str, group_id: str) -> dict[str, Any]:
        with closing(self._connect()) as connection:
            row = self._get_group_row(connection, user_id, group_id)
            if row is None:
                raise KeyError(f"Executive group not found: {group_id}")
            return self._group_payload(connection, dict(row))

    def create_group(self, user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = sanitize_text(payload.get("name", "")).strip()
        if not name:
            raise ValueError("Executive group name is required.")
        now = utc_now().isoformat()
        group_id = stable_event_id("execgrp", f"{user_id}:manual:{name.casefold()}:{uuid4().hex}")
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            self._ensure_group_name_available(connection, user_id, name)
            cursor.execute(
                """
                INSERT INTO executive_groups (
                    id, user_id, name, description, group_type, domain, deleted, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, '', 0, ?, ?)
                """,
                (
                    group_id,
                    user_id,
                    name,
                    sanitize_text(payload.get("description", "")).strip(),
                    sanitize_text(payload.get("group_type", "manual")).strip() or "manual",
                    now,
                    now,
                ),
            )
            connection.commit()
        return self.get_group(user_id, group_id)

    def update_group(self, user_id: str, group_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        fields = {
            key: sanitize_text(updates.get(key, "")).strip()
            for key in ("name", "description")
            if key in updates
        }
        if "name" in fields and not fields["name"]:
            raise ValueError("Executive group name is required.")
        if not fields:
            return self.get_group(user_id, group_id)
        now = utc_now().isoformat()
        assignments = ", ".join(f"{field} = ?" for field in fields)
        values = list(fields.values())
        values.extend([now, user_id, group_id])
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            if self._get_group_row(connection, user_id, group_id) is None:
                raise KeyError(f"Executive group not found: {group_id}")
            if "name" in fields:
                self._ensure_group_name_available(connection, user_id, fields["name"], exclude_group_id=group_id)
            cursor.execute(
                f"UPDATE executive_groups SET {assignments}, updated_at = ? WHERE user_id = ? AND id = ?",
                values,
            )
            connection.commit()
        return self.get_group(user_id, group_id)

    def delete_group(self, user_id: str, group_id: str) -> None:
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            if self._get_group_row(connection, user_id, group_id) is None:
                raise KeyError(f"Executive group not found: {group_id}")
            cursor.execute(
                "UPDATE executive_groups SET deleted = 1, updated_at = ? WHERE user_id = ? AND id = ?",
                (now, user_id, group_id),
            )
            cursor.execute(
                "UPDATE executive_group_members SET removed_at = ?, updated_at = ? WHERE user_id = ? AND group_id = ? AND removed_at IS NULL",
                (now, now, user_id, group_id),
            )
            connection.commit()

    def add_member(self, user_id: str, group_id: str, executive_id: str, *, added_by: str = "manual") -> dict[str, Any]:
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            if self._get_group_row(connection, user_id, group_id) is None:
                raise KeyError(f"Executive group not found: {group_id}")
            if self._get_executive_row(connection, user_id, executive_id) is None:
                raise KeyError(f"Executive not found: {executive_id}")
            member_added = self._add_member(connection, user_id, group_id, executive_id, added_by=added_by)
            if added_by == "manual":
                cursor.execute(
                    """
                    DELETE FROM executive_group_overrides
                    WHERE user_id = ? AND group_id = ? AND executive_id = ? AND action = 'blocked_auto_add'
                    """,
                    (user_id, group_id, executive_id),
                )
            connection.commit()
        return {"member_added": member_added, "group": self.get_group(user_id, group_id)}

    def remove_member(self, user_id: str, group_id: str, executive_id: str, *, removed_by: str = "manual") -> None:
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            if self._get_group_row(connection, user_id, group_id) is None:
                raise KeyError(f"Executive group not found: {group_id}")
            if self._get_executive_row(connection, user_id, executive_id) is None:
                raise KeyError(f"Executive not found: {executive_id}")
            cursor.execute(
                """
                UPDATE executive_group_members
                SET removed_at = ?, updated_at = ?
                WHERE user_id = ? AND group_id = ? AND executive_id = ? AND removed_at IS NULL
                """,
                (now, now, user_id, group_id, executive_id),
            )
            if removed_by == "manual":
                override_id = stable_event_id("execovr", f"{user_id}:{group_id}:{executive_id}:blocked_auto_add")
                cursor.execute(
                    """
                    INSERT INTO executive_group_overrides (
                        id, user_id, executive_id, group_id, action, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 'blocked_auto_add', ?, ?)
                    ON CONFLICT(user_id, executive_id, group_id, action) DO UPDATE SET
                        updated_at = excluded.updated_at
                    """,
                    (override_id, user_id, executive_id, group_id, now, now),
                )
            connection.commit()

    def _upsert_candidate(self, user_id: str, candidate: ExecutiveCandidate, *, allow_machine: bool = False) -> dict[str, bool]:
        if not allow_machine and _is_machine_sender(candidate.email):
            self._hide_contact_by_email(user_id, candidate.email)
            return {"created": False, "group_created": False, "member_added": False}
        identity_key = _identity_key(candidate)
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT * FROM executives WHERE user_id = ? AND identity_key = ?",
                (user_id, identity_key),
            )
            existing = cursor.fetchone()
            created = existing is None
            if existing is None:
                executive_id = stable_event_id("exec", f"{user_id}:{identity_key}")
                cursor.execute(
                    """
                    INSERT INTO executives (
                        id, user_id, identity_key, name, email, title, company, domain,
                        source, gmail_message_id, confidence, notes, hidden,
                        created_at, updated_at, last_seen_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 0, ?, ?, ?)
                    """,
                    (
                        executive_id,
                        user_id,
                        identity_key,
                        candidate.name,
                        candidate.email,
                        candidate.title,
                        candidate.company,
                        candidate.domain,
                        candidate.source,
                        candidate.gmail_message_id,
                        candidate.confidence,
                        now,
                        now,
                        candidate.observed_at,
                    ),
                )
            else:
                executive_id = existing["id"]
                cursor.execute(
                    """
                    UPDATE executives SET
                        name = CASE WHEN ? != '' THEN ? ELSE name END,
                        email = CASE WHEN ? != '' THEN ? ELSE email END,
                        title = CASE WHEN ? != '' THEN ? ELSE title END,
                        company = CASE WHEN ? != '' THEN ? ELSE company END,
                        domain = CASE WHEN ? != '' THEN ? ELSE domain END,
                        source = ?,
                        gmail_message_id = ?,
                        confidence = max(confidence, ?),
                        updated_at = ?,
                        last_seen_at = ?
                    WHERE user_id = ? AND id = ?
                    """,
                    (
                        candidate.name,
                        candidate.name,
                        candidate.email,
                        candidate.email,
                        candidate.title,
                        candidate.title,
                        candidate.company,
                        candidate.company,
                        candidate.domain,
                        candidate.domain,
                        candidate.source,
                        candidate.gmail_message_id,
                        candidate.confidence,
                        now,
                        candidate.observed_at,
                        user_id,
                        executive_id,
                    ),
                )
            source_id = stable_event_id("execsrc", f"{user_id}:{executive_id}:{candidate.gmail_message_id}:{candidate.rule}")
            cursor.execute(
                """
                INSERT INTO executive_sources (
                    id, user_id, executive_id, gmail_message_id, snippet,
                    matched_keywords_json, rule, observed_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, executive_id, gmail_message_id, rule) DO UPDATE SET
                    snippet = excluded.snippet,
                    matched_keywords_json = excluded.matched_keywords_json,
                    observed_at = excluded.observed_at
                """,
                (
                    source_id,
                    user_id,
                    executive_id,
                    candidate.gmail_message_id,
                    candidate.source_excerpt,
                    json.dumps(candidate.matched_keywords, ensure_ascii=False),
                    candidate.rule,
                    candidate.observed_at,
                    now,
                ),
            )
            group_created = False
            member_added = False
            if candidate.domain and candidate.domain not in PUBLIC_EMAIL_DOMAINS:
                group_id, group_created = self._ensure_domain_group(connection, user_id, candidate.domain)
                if group_id:
                    member_added = self._add_member(connection, user_id, group_id, executive_id, added_by="auto")
            connection.commit()
        return {"created": created, "group_created": group_created, "member_added": member_added}

    def _ensure_domain_group(self, connection: sqlite3.Connection, user_id: str, domain: str) -> tuple[str, bool]:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT * FROM executive_groups WHERE user_id = ? AND group_type = 'domain' AND domain = ?",
            (user_id, domain),
        )
        existing = cursor.fetchone()
        if existing:
            if existing["deleted"]:
                return "", False
            return existing["id"], False
        if self._find_active_group_by_normalized_name(connection, user_id, self._normalize_group_name(domain)) is not None:
            return "", False
        now = utc_now().isoformat()
        group_id = stable_event_id("execgrp", f"{user_id}:domain:{domain}")
        cursor.execute(
            """
            INSERT INTO executive_groups (
                id, user_id, name, description, group_type, domain, deleted, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'domain', ?, 0, ?, ?)
            """,
            (
                group_id,
                user_id,
                domain,
                f"Auto-created from Gmail senders at {domain}.",
                domain,
                now,
                now,
            ),
        )
        return group_id, True

    @staticmethod
    def _normalize_group_name(name: str) -> str:
        return sanitize_text(name).strip().casefold()

    def _ensure_group_name_available(
        self,
        connection: sqlite3.Connection,
        user_id: str,
        name: str,
        *,
        exclude_group_id: str | None = None,
    ) -> None:
        normalized = self._normalize_group_name(name)
        if self._find_active_group_by_normalized_name(connection, user_id, normalized, exclude_group_id=exclude_group_id) is not None:
            raise ValueError("Executive group name already exists.")

    def _find_active_group_by_normalized_name(
        self,
        connection: sqlite3.Connection,
        user_id: str,
        normalized_name: str,
        *,
        exclude_group_id: str | None = None,
    ) -> sqlite3.Row | None:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT * FROM executive_groups WHERE user_id = ? AND deleted = 0",
            (user_id,),
        )
        for row in cursor.fetchall():
            if exclude_group_id and row["id"] == exclude_group_id:
                continue
            if self._normalize_group_name(row["name"]) == normalized_name:
                return row
        return None

    def _add_member(self, connection: sqlite3.Connection, user_id: str, group_id: str, executive_id: str, *, added_by: str) -> bool:
        cursor = connection.cursor()
        if added_by == "auto":
            cursor.execute(
                """
                SELECT 1 FROM executive_group_overrides
                WHERE user_id = ? AND group_id = ? AND executive_id = ? AND action = 'blocked_auto_add'
                """,
                (user_id, group_id, executive_id),
            )
            if cursor.fetchone():
                return False
        now = utc_now().isoformat()
        cursor.execute(
            """
            SELECT removed_at FROM executive_group_members
            WHERE user_id = ? AND group_id = ? AND executive_id = ?
            """,
            (user_id, group_id, executive_id),
        )
        existing = cursor.fetchone()
        member_id = stable_event_id("execmem", f"{user_id}:{group_id}:{executive_id}")
        cursor.execute(
            """
            INSERT INTO executive_group_members (
                id, user_id, executive_id, group_id, added_by, created_at, updated_at, removed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
            ON CONFLICT(user_id, executive_id, group_id) DO UPDATE SET
                added_by = excluded.added_by,
                updated_at = excluded.updated_at,
                removed_at = NULL
            """,
            (member_id, user_id, executive_id, group_id, added_by, now, now),
        )
        return existing is None or existing["removed_at"] is not None

    def _select_executives(
        self,
        connection: sqlite3.Connection,
        user_id: str,
        *,
        search: str = "",
        group_id: str | None = None,
    ) -> list[sqlite3.Row]:
        cursor = connection.cursor()
        params: list[Any] = [user_id]
        clauses = ["e.user_id = ?", "e.hidden = 0"]
        clauses.extend(_machine_sender_sql_exclusions("e.email"))
        if search:
            token = f"%{search.casefold()}%"
            clauses.append(
                "(lower(e.name) LIKE ? OR lower(e.email) LIKE ? OR lower(e.company) LIKE ? OR lower(e.domain) LIKE ? OR lower(e.title) LIKE ?)"
            )
            params.extend([token, token, token, token, token])
        join = ""
        if group_id:
            join = "JOIN executive_group_members gm ON gm.executive_id = e.id AND gm.user_id = e.user_id AND gm.removed_at IS NULL"
            clauses.append("gm.group_id = ?")
            params.append(group_id)
        cursor.execute(
            f"""
            SELECT DISTINCT e.* FROM executives e
            {join}
            WHERE {' AND '.join(clauses)}
            ORDER BY e.last_seen_at DESC, lower(e.name)
            """,
            params,
        )
        return cursor.fetchall()

    def _executive_payload(self, connection: sqlite3.Connection, row: dict[str, Any], *, include_sources: bool = False) -> dict[str, Any]:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT g.id, g.name, g.group_type, g.domain, gm.added_by
            FROM executive_group_members gm
            JOIN executive_groups g ON g.id = gm.group_id AND g.user_id = gm.user_id
            WHERE gm.user_id = ? AND gm.executive_id = ? AND gm.removed_at IS NULL AND g.deleted = 0
            ORDER BY g.group_type = 'domain' DESC, lower(g.name)
            """,
            (row["user_id"], row["id"]),
        )
        payload = {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "title": row["title"],
            "company": row["company"],
            "domain": row["domain"],
            "source": row["source"],
            "sourceMessageId": row["gmail_message_id"],
            "gmailMessageId": row["gmail_message_id"],
            "confidence": row["confidence"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
            "lastSeenAt": row["last_seen_at"],
            "notes": row["notes"],
            "groups": [dict(group) for group in cursor.fetchall()],
        }
        if include_sources:
            cursor.execute(
                """
                SELECT gmail_message_id, snippet, matched_keywords_json, rule, observed_at
                FROM executive_sources
                WHERE user_id = ? AND executive_id = ?
                ORDER BY observed_at DESC
                LIMIT 20
                """,
                (row["user_id"], row["id"]),
            )
            payload["sources"] = [
                {
                    "gmailMessageId": source["gmail_message_id"],
                    "snippet": source["snippet"],
                    "matchedKeywords": json.loads(source["matched_keywords_json"] or "[]"),
                    "rule": source["rule"],
                    "observedAt": source["observed_at"],
                }
                for source in cursor.fetchall()
            ]
        return payload

    def _group_payload(self, connection: sqlite3.Connection, row: dict[str, Any]) -> dict[str, Any]:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT e.*
            FROM executive_group_members gm
            JOIN executives e ON e.id = gm.executive_id AND e.user_id = gm.user_id
            WHERE gm.user_id = ? AND gm.group_id = ? AND gm.removed_at IS NULL AND e.hidden = 0
                AND lower(e.email) NOT LIKE 'noreply@%'
                AND lower(e.email) NOT LIKE 'no-reply@%'
                AND lower(e.email) NOT LIKE 'do-not-reply@%'
                AND lower(e.email) NOT LIKE 'notification@%'
                AND lower(e.email) NOT LIKE 'notifications@%'
                AND lower(e.email) NOT LIKE 'postmaster@%'
                AND lower(e.email) NOT LIKE '%mailer-daemon%'
            ORDER BY lower(e.name), lower(e.email)
            """,
            (row["user_id"], row["id"]),
        )
        members = [self._executive_payload(connection, dict(member)) for member in cursor.fetchall()]
        cursor.execute(
            """
            SELECT COUNT(*) AS count FROM executive_group_overrides
            WHERE user_id = ? AND group_id = ? AND action = 'blocked_auto_add'
            """,
            (row["user_id"], row["id"]),
        )
        suppressed = cursor.fetchone()["count"]
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "group_type": row["group_type"],
            "domain": row["domain"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
            "members": members,
            "member_count": len(members),
            "suppressed_member_count": suppressed,
        }

    def _get_executive_row(self, connection: sqlite3.Connection, user_id: str, executive_id: str) -> sqlite3.Row | None:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT * FROM executives WHERE user_id = ? AND id = ? AND hidden = 0",
            (user_id, executive_id),
        )
        return cursor.fetchone()

    def _get_summary_row(self, connection: sqlite3.Connection, user_id: str, executive_id: str) -> sqlite3.Row | None:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT * FROM executive_summaries
            WHERE user_id = ? AND executive_id = ?
            """,
            (user_id, executive_id),
        )
        return cursor.fetchone()

    def _generate_weekly_summary(
        self,
        executive: dict[str, Any],
        *,
        summary_generator: Callable[[dict[str, Any]], dict[str, Any] | str | None] | None = None,
    ) -> dict[str, Any]:
        if summary_generator is not None:
            try:
                generated = summary_generator(executive)
                if isinstance(generated, dict) and sanitize_text(generated.get("summary", "")).strip():
                    return {
                        "summary": sanitize_text(generated.get("summary", "")).strip(),
                        "source_types": _summary_source_types(generated.get("source_types") or ["gmail"]),
                        "model": sanitize_text(generated.get("model", "")).strip() or "llm",
                    }
                if isinstance(generated, str) and sanitize_text(generated).strip():
                    return {
                        "summary": sanitize_text(generated).strip(),
                        "source_types": ["gmail"],
                        "model": "llm",
                    }
            except Exception:
                # Summary generation must never break the relationship memory page.
                pass
        return {
            "summary": _fallback_weekly_summary(executive),
            "source_types": ["gmail"],
            "model": "fallback",
        }

    def _upsert_summary(
        self,
        connection: sqlite3.Connection,
        user_id: str,
        executive_id: str,
        summary: dict[str, Any],
    ) -> sqlite3.Row:
        cursor = connection.cursor()
        now_dt = utc_now()
        now = now_dt.isoformat()
        next_refresh = (now_dt + timedelta(days=7)).isoformat()
        summary_id = stable_event_id("execsum", f"{user_id}:{executive_id}")
        cursor.execute(
            """
            INSERT INTO executive_summaries (
                id, user_id, executive_id, summary, source_types_json, model,
                generated_at, next_refresh_at, deleted_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, executive_id) DO UPDATE SET
                summary = excluded.summary,
                source_types_json = excluded.source_types_json,
                model = excluded.model,
                generated_at = excluded.generated_at,
                next_refresh_at = excluded.next_refresh_at,
                deleted_at = '',
                updated_at = excluded.updated_at
            """,
            (
                summary_id,
                user_id,
                executive_id,
                sanitize_text(summary.get("summary", "")).strip(),
                json.dumps(_summary_source_types(summary.get("source_types") or []), ensure_ascii=False),
                sanitize_text(summary.get("model", "")).strip() or "fallback",
                now,
                next_refresh,
                "",
                now,
                now,
            ),
        )
        row = self._get_summary_row(connection, user_id, executive_id)
        if row is None:  # pragma: no cover - SQLite conflict safety
            raise RuntimeError(f"Executive summary was not saved: {executive_id}")
        return row

    def _summary_payload(self, executive: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "executiveId": executive["id"],
            "name": executive.get("name", ""),
            "email": executive.get("email", ""),
            "summary": row["summary"],
            "sourceTypes": _summary_source_types(json.loads(row["source_types_json"] or "[]")),
            "model": row["model"],
            "generatedAt": row["generated_at"],
            "nextRefreshAt": row["next_refresh_at"],
        }

    def _get_group_row(self, connection: sqlite3.Connection, user_id: str, group_id: str) -> sqlite3.Row | None:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT * FROM executive_groups WHERE user_id = ? AND id = ? AND deleted = 0",
            (user_id, group_id),
        )
        return cursor.fetchone()

    def _hide_contact_by_email(self, user_id: str, email: str) -> None:
        normalized = _normalize_email(email)
        if not normalized:
            return
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                UPDATE executives
                SET hidden = 1, updated_at = ?
                WHERE user_id = ? AND lower(email) = ?
                """,
                (now, user_id, normalized),
            )
            connection.commit()


def _normalize_email(value: str) -> str:
    parsed_name, parsed_email = parseaddr(sanitize_text(value).strip())
    return sanitize_text(parsed_email or value).strip().lower() if (parsed_email or value) else ""


def _domain_from_email(email: str) -> str:
    if "@" not in email:
        return ""
    return email.rsplit("@", 1)[-1].strip().lower()


def _name_from_email(email: str) -> str:
    if "@" not in email:
        return ""
    local_part = email.split("@", 1)[0]
    return " ".join(part.capitalize() for part in re.split(r"[._-]+", local_part) if part)


def _matched_title_keywords(text: str) -> list[str]:
    normalized = sanitize_text(text)
    matches: list[str] = []
    for keyword in EXECUTIVE_TITLE_KEYWORDS:
        if re.search(rf"(?<![A-Za-z]){re.escape(keyword)}(?![A-Za-z])", normalized, re.IGNORECASE):
            matches.append(keyword)
    return list(dict.fromkeys(matches))


def _extract_title(text: str, matched_keywords: list[str]) -> str:
    lines = [sanitize_text(line).strip(" -\t") for line in text.splitlines() if sanitize_text(line).strip()]
    for line in lines:
        if any(keyword.casefold() in line.casefold() for keyword in matched_keywords):
            return line[:160]
    return matched_keywords[0] if matched_keywords else ""


def _name_from_text_near_title(body: str, matched_keywords: list[str]) -> str:
    if not body:
        return ""
    lines = [sanitize_text(line).strip() for line in body.splitlines() if sanitize_text(line).strip()]
    for index, line in enumerate(lines):
        if not any(keyword.casefold() in line.casefold() for keyword in matched_keywords):
            continue
        for neighbor in [line, lines[index - 1] if index > 0 else ""]:
            name_match = re.search(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})\b", neighbor)
            if name_match:
                return name_match.group(1)
            zh_match = re.search(r"([\u4e00-\u9fff]{2,6})", neighbor)
            if zh_match and zh_match.group(1) not in matched_keywords:
                return zh_match.group(1)
    return ""


def _infer_company(domain: str, body: str) -> str:
    if domain and domain not in PUBLIC_EMAIL_DOMAINS:
        label = domain.split(".", 1)[0]
        return label.replace("-", " ").title()
    for pattern in (r"(?:Company|公司)[:：]\s*([^\n\r]{2,80})", r"([A-Z][A-Za-z0-9& .-]{2,60})\s+(?:Corp|Inc|Ltd|LLC|公司)"):
        match = re.search(pattern, body)
        if match:
            return sanitize_text(match.group(1)).strip()
    return ""


def _confidence(name: str, email: str, matched_keywords: list[str]) -> float:
    if name and email and matched_keywords:
        return 0.9
    if email and matched_keywords:
        return 0.75
    if name and email:
        return 0.55
    if email:
        return 0.4
    if name and matched_keywords:
        return 0.6
    return 0.35


def _source_excerpt(value: str) -> str:
    return re.sub(r"\s+", " ", sanitize_text(value)).strip()[:500]


def _identity_key(candidate: ExecutiveCandidate) -> str:
    if candidate.email:
        return f"email:{candidate.email.casefold()}"
    return f"name-domain:{candidate.name.casefold()}:{(candidate.domain or candidate.company).casefold()}"


def _is_machine_sender(email: str) -> bool:
    normalized = _normalize_email(email)
    if not normalized:
        return False
    local_part = normalized.split("@", 1)[0]
    return bool(MACHINE_SENDER_PATTERN.search(normalized) or MACHINE_SENDER_PATTERN.search(local_part))


def _machine_sender_sql_exclusions(column: str) -> list[str]:
    lowered = f"lower({column})"
    return [
        f"{lowered} NOT LIKE 'noreply@%'",
        f"{lowered} NOT LIKE 'no-reply@%'",
        f"{lowered} NOT LIKE 'do-not-reply@%'",
        f"{lowered} NOT LIKE 'notification@%'",
        f"{lowered} NOT LIKE 'notifications@%'",
        f"{lowered} NOT LIKE 'postmaster@%'",
        f"{lowered} NOT LIKE '%mailer-daemon%'",
    ]


def _summary_is_fresh(generated_at: str) -> bool:
    generated = _parse_iso_datetime(generated_at)
    if generated is None:
        return False
    return utc_now() - generated < timedelta(days=7)


def _parse_iso_datetime(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _summary_source_types(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    normalized: list[str] = []
    for value in values:
        text = sanitize_text(value).strip()
        if text != "gmail":
            continue
        if text and text not in normalized:
            normalized.append(text)
    return normalized or ["gmail"]


def _fallback_weekly_summary(executive: dict[str, Any]) -> str:
    name = sanitize_text(executive.get("name", "")).strip() or "(unknown contact)"
    email = sanitize_text(executive.get("email", "")).strip() or "no saved email"
    company_context = sanitize_text(executive.get("company", "") or executive.get("domain", "")).strip()
    groups = executive.get("groups") or []
    group_names = ", ".join(sanitize_text(group.get("name", "")).strip() for group in groups if group.get("name")) or "Ungrouped"
    sources = executive.get("sources") or []
    snippets = [
        sanitize_text(source.get("snippet", "")).strip()
        for source in sources[:5]
        if sanitize_text(source.get("snippet", "")).strip()
    ]
    latest_signal = sanitize_text(executive.get("lastSeenAt", "")).strip()
    parts = [
        f"{name} ({email}) is currently tracked in {group_names}.",
    ]
    if company_context:
        parts.append(f"Company/domain context: {company_context}.")
    if latest_signal:
        parts.append(f"Latest Gmail signal: {latest_signal}.")
    if snippets:
        parts.append("Recent Gmail context: " + " / ".join(snippets[:3]))
    else:
        parts.append("Recent Gmail context: no stored source snippets yet.")
    return "\n".join(parts)


def _extract_body_line_candidates(record: dict[str, Any], body: str) -> list[ExecutiveCandidate]:
    candidates: list[ExecutiveCandidate] = []
    message_id = sanitize_text(record.get("message_id", "")).strip()
    observed_at = sanitize_text(record.get("timestamp", "")).strip() or utc_now().isoformat()
    for line in [sanitize_text(item).strip() for item in body.splitlines() if sanitize_text(item).strip()]:
        matched_keywords = _matched_title_keywords(line)
        if not matched_keywords or "@" not in line:
            continue
        for email_match in EMAIL_PATTERN.finditer(line):
            email = _normalize_email(email_match.group(0))
            if not email or _is_machine_sender(email):
                continue
            domain = _domain_from_email(email)
            prefix = line[: email_match.start()].strip(" <,;:-")
            name = _clean_name_candidate(_last_name_like_segment(prefix), matched_keywords) or _name_from_email(email)
            candidates.append(
                ExecutiveCandidate(
                    name=name,
                    email=email,
                    title=_extract_title(line, matched_keywords),
                    company=_infer_company(domain, body),
                    domain=domain,
                    source="gmail",
                    gmail_message_id=message_id,
                    confidence=_confidence(name, email, matched_keywords),
                    matched_keywords=matched_keywords,
                    rule="body_signature_with_executive_title_keyword",
                    source_excerpt=_source_excerpt(line),
                    observed_at=observed_at,
                )
            )
    return candidates


def _clean_name_candidate(value: str, matched_keywords: list[str]) -> str:
    cleaned = sanitize_text(value).strip(" ,;-")
    for keyword in matched_keywords:
        cleaned = re.sub(re.escape(keyword), "", cleaned, flags=re.IGNORECASE).strip(" ,;-")
    return cleaned


def _last_name_like_segment(value: str) -> str:
    cleaned = sanitize_text(value)
    cleaned = re.sub(r"(?i).*\b(with|contact|from|by|to|cc)\b", "", cleaned).strip(" ,;:-")
    match = re.search(r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})\s*(?:,|$)", cleaned)
    if match:
        return match.group(1)
    zh_match = re.search(r"([\u4e00-\u9fff]{2,6})\s*(?:,|，|$)", cleaned)
    return zh_match.group(1) if zh_match else cleaned[-80:].strip(" ,;:-")
