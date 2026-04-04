from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from common.utils import ensure_directory, parse_datetime, utc_now


@dataclass
class GmailAutoTodoStore:
    database_path: str | Path
    ignore_ttl_hours: int = 24

    def __post_init__(self) -> None:
        self.path = Path(self.database_path)
        ensure_directory(self.path.parent)
        self._initialize()

    def should_skip(self, gmail_message_id: str) -> bool:
        record = self.get_record(gmail_message_id)
        if not record:
            return False
        status = record.get("decision_status")
        if status == "created":
            return True
        if status == "ignored":
            ignore_until = record.get("ignore_until")
            if ignore_until:
                return parse_datetime(ignore_until) > utc_now()
        return False

    def get_record(self, gmail_message_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT gmail_message_id, gmail_thread_id, classification, decision_status,
                       asana_task_gid, processed_at, ignore_until, error_message
                FROM gmail_auto_todo_state
                WHERE gmail_message_id = ?
                """,
                (gmail_message_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "gmail_message_id": row[0],
            "gmail_thread_id": row[1],
            "classification": row[2],
            "decision_status": row[3],
            "asana_task_gid": row[4],
            "processed_at": row[5],
            "ignore_until": row[6],
            "error_message": row[7],
        }

    def list_created_records(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT gmail_message_id, gmail_thread_id, classification, decision_status,
                       asana_task_gid, processed_at, ignore_until, error_message
                FROM gmail_auto_todo_state
                WHERE decision_status = 'created' AND COALESCE(asana_task_gid, '') <> ''
                ORDER BY processed_at DESC
                """
            ).fetchall()
        return [
            {
                "gmail_message_id": row[0],
                "gmail_thread_id": row[1],
                "classification": row[2],
                "decision_status": row[3],
                "asana_task_gid": row[4],
                "processed_at": row[5],
                "ignore_until": row[6],
                "error_message": row[7],
            }
            for row in rows
        ]

    def list_records(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT gmail_message_id, gmail_thread_id, classification, decision_status,
                       asana_task_gid, processed_at, ignore_until, error_message
                FROM gmail_auto_todo_state
                ORDER BY processed_at DESC
                """
            ).fetchall()
        return [
            {
                "gmail_message_id": row[0],
                "gmail_thread_id": row[1],
                "classification": row[2],
                "decision_status": row[3],
                "asana_task_gid": row[4],
                "processed_at": row[5],
                "ignore_until": row[6],
                "error_message": row[7],
            }
            for row in rows
        ]

    def record_created(self, gmail_message_id: str, gmail_thread_id: str, classification: str, asana_task_gid: str) -> None:
        self._upsert(
            gmail_message_id=gmail_message_id,
            gmail_thread_id=gmail_thread_id,
            classification=classification,
            decision_status="created",
            asana_task_gid=asana_task_gid,
            ignore_until=None,
            error_message=None,
        )

    def record_ignored(self, gmail_message_id: str, gmail_thread_id: str, classification: str, reason: str) -> None:
        ignore_until = (utc_now() + timedelta(hours=self.ignore_ttl_hours)).isoformat()
        self._upsert(
            gmail_message_id=gmail_message_id,
            gmail_thread_id=gmail_thread_id,
            classification=classification,
            decision_status="ignored",
            asana_task_gid=None,
            ignore_until=ignore_until,
            error_message=reason[:1000] if reason else None,
        )

    def record_failed(self, gmail_message_id: str, gmail_thread_id: str, classification: str, error_message: str) -> None:
        self._upsert(
            gmail_message_id=gmail_message_id,
            gmail_thread_id=gmail_thread_id,
            classification=classification,
            decision_status="failed",
            asana_task_gid=None,
            ignore_until=None,
            error_message=error_message[:2000] if error_message else None,
        )

    def delete_records(self, gmail_message_ids: list[str]) -> int:
        message_ids = sorted({message_id for message_id in gmail_message_ids if message_id})
        if not message_ids:
            return 0
        placeholders = ", ".join("?" for _ in message_ids)
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                f"DELETE FROM gmail_auto_todo_state WHERE gmail_message_id IN ({placeholders})",
                message_ids,
            )
            deleted = cursor.rowcount or 0
            connection.commit()
        return deleted

    def _upsert(
        self,
        *,
        gmail_message_id: str,
        gmail_thread_id: str,
        classification: str,
        decision_status: str,
        asana_task_gid: str | None,
        ignore_until: str | None,
        error_message: str | None,
    ) -> None:
        processed_at = utc_now().isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO gmail_auto_todo_state (
                    gmail_message_id, gmail_thread_id, classification, decision_status,
                    asana_task_gid, processed_at, ignore_until, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(gmail_message_id) DO UPDATE SET
                    gmail_thread_id=excluded.gmail_thread_id,
                    classification=excluded.classification,
                    decision_status=excluded.decision_status,
                    asana_task_gid=excluded.asana_task_gid,
                    processed_at=excluded.processed_at,
                    ignore_until=excluded.ignore_until,
                    error_message=excluded.error_message
                """,
                (
                    gmail_message_id,
                    gmail_thread_id,
                    classification,
                    decision_status,
                    asana_task_gid,
                    processed_at,
                    ignore_until,
                    error_message,
                ),
            )
            connection.commit()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS gmail_auto_todo_state (
                    gmail_message_id TEXT PRIMARY KEY,
                    gmail_thread_id TEXT,
                    classification TEXT,
                    decision_status TEXT,
                    asana_task_gid TEXT,
                    processed_at TEXT,
                    ignore_until TEXT,
                    error_message TEXT
                )
                """
            )
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.path))
