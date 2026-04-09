from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from common.utils import ensure_directory, parse_datetime, utc_now

LEGACY_TARGET_PROJECT_GID = ""


@dataclass
class GmailAutoTodoStore:
    database_path: str | Path
    ignore_ttl_hours: int = 24

    def __post_init__(self) -> None:
        self.path = Path(self.database_path)
        ensure_directory(self.path.parent)
        self._initialize()

    def should_skip(self, gmail_message_id: str, target_project_gid: str | None = None) -> bool:
        record = self.get_record(gmail_message_id, target_project_gid=target_project_gid)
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

    def get_record(self, gmail_message_id: str, target_project_gid: str | None = None) -> dict[str, Any] | None:
        normalized_project_gid = self._normalize_target_project_gid(target_project_gid)
        with self._connect() as connection:
            if target_project_gid is None:
                row = connection.execute(
                    """
                    SELECT gmail_message_id, gmail_thread_id, classification, decision_status,
                           asana_task_gid, processed_at, ignore_until, error_message,
                           target_project_gid, target_project_name_snapshot
                    FROM gmail_auto_todo_state
                    WHERE gmail_message_id = ?
                    ORDER BY CASE WHEN target_project_gid = ? THEN 1 ELSE 0 END,
                             processed_at DESC
                    LIMIT 1
                    """,
                    (gmail_message_id, LEGACY_TARGET_PROJECT_GID),
                ).fetchone()
            else:
                row = connection.execute(
                    """
                    SELECT gmail_message_id, gmail_thread_id, classification, decision_status,
                           asana_task_gid, processed_at, ignore_until, error_message,
                           target_project_gid, target_project_name_snapshot
                    FROM gmail_auto_todo_state
                    WHERE gmail_message_id = ? AND target_project_gid = ?
                    """,
                    (gmail_message_id, normalized_project_gid),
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
            "target_project_gid": row[8],
            "target_project_name_snapshot": row[9],
        }

    def list_created_records(
        self,
        target_project_gid: str | None = None,
        *,
        include_legacy: bool = False,
    ) -> list[dict[str, Any]]:
        where_clause = "WHERE decision_status = 'created' AND COALESCE(asana_task_gid, '') <> ''"
        params: tuple[Any, ...] = ()
        if target_project_gid is not None:
            normalized_project_gid = self._normalize_target_project_gid(target_project_gid)
            if include_legacy:
                where_clause += " AND target_project_gid IN (?, ?)"
                params = (normalized_project_gid, LEGACY_TARGET_PROJECT_GID)
            else:
                where_clause += " AND target_project_gid = ?"
                params = (normalized_project_gid,)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT gmail_message_id, gmail_thread_id, classification, decision_status,
                       asana_task_gid, processed_at, ignore_until, error_message,
                       target_project_gid, target_project_name_snapshot
                FROM gmail_auto_todo_state
                {where_clause}
                ORDER BY processed_at DESC
                """,
                params,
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
                "target_project_gid": row[8],
                "target_project_name_snapshot": row[9],
            }
            for row in rows
        ]

    def list_records(self, target_project_gid: str | None = None) -> list[dict[str, Any]]:
        where_clause = ""
        params: tuple[Any, ...] = ()
        if target_project_gid is not None:
            where_clause = "WHERE target_project_gid = ?"
            params = (self._normalize_target_project_gid(target_project_gid),)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT gmail_message_id, gmail_thread_id, classification, decision_status,
                       asana_task_gid, processed_at, ignore_until, error_message,
                       target_project_gid, target_project_name_snapshot
                FROM gmail_auto_todo_state
                {where_clause}
                ORDER BY processed_at DESC
                """,
                params,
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
                "target_project_gid": row[8],
                "target_project_name_snapshot": row[9],
            }
            for row in rows
        ]

    def record_created(
        self,
        gmail_message_id: str,
        gmail_thread_id: str,
        classification: str,
        asana_task_gid: str,
        *,
        target_project_gid: str | None = None,
        target_project_name_snapshot: str | None = None,
    ) -> None:
        self._upsert(
            gmail_message_id=gmail_message_id,
            gmail_thread_id=gmail_thread_id,
            classification=classification,
            decision_status="created",
            asana_task_gid=asana_task_gid,
            ignore_until=None,
            error_message=None,
            target_project_gid=self._normalize_target_project_gid(target_project_gid),
            target_project_name_snapshot=self._normalize_target_project_name_snapshot(target_project_name_snapshot),
        )

    def record_ignored(
        self,
        gmail_message_id: str,
        gmail_thread_id: str,
        classification: str,
        reason: str,
        *,
        target_project_gid: str | None = None,
        target_project_name_snapshot: str | None = None,
    ) -> None:
        ignore_until = (utc_now() + timedelta(hours=self.ignore_ttl_hours)).isoformat()
        self._upsert(
            gmail_message_id=gmail_message_id,
            gmail_thread_id=gmail_thread_id,
            classification=classification,
            decision_status="ignored",
            asana_task_gid=None,
            ignore_until=ignore_until,
            error_message=reason[:1000] if reason else None,
            target_project_gid=self._normalize_target_project_gid(target_project_gid),
            target_project_name_snapshot=self._normalize_target_project_name_snapshot(target_project_name_snapshot),
        )

    def record_failed(
        self,
        gmail_message_id: str,
        gmail_thread_id: str,
        classification: str,
        error_message: str,
        *,
        target_project_gid: str | None = None,
        target_project_name_snapshot: str | None = None,
    ) -> None:
        self._upsert(
            gmail_message_id=gmail_message_id,
            gmail_thread_id=gmail_thread_id,
            classification=classification,
            decision_status="failed",
            asana_task_gid=None,
            ignore_until=None,
            error_message=error_message[:2000] if error_message else None,
            target_project_gid=self._normalize_target_project_gid(target_project_gid),
            target_project_name_snapshot=self._normalize_target_project_name_snapshot(target_project_name_snapshot),
        )

    def delete_records(self, gmail_message_ids: list[str], target_project_gid: str | None = None) -> int:
        message_ids = sorted({message_id for message_id in gmail_message_ids if message_id})
        if not message_ids:
            return 0
        placeholders = ", ".join("?" for _ in message_ids)
        where_clause = f"gmail_message_id IN ({placeholders})"
        params: list[Any] = list(message_ids)
        if target_project_gid is not None:
            where_clause += " AND target_project_gid = ?"
            params.append(self._normalize_target_project_gid(target_project_gid))
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                f"DELETE FROM gmail_auto_todo_state WHERE {where_clause}",
                params,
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
        target_project_gid: str,
        target_project_name_snapshot: str | None,
    ) -> None:
        processed_at = utc_now().isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO gmail_auto_todo_state (
                    gmail_message_id, gmail_thread_id, classification, decision_status,
                    asana_task_gid, processed_at, ignore_until, error_message,
                    target_project_gid, target_project_name_snapshot
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(gmail_message_id, target_project_gid) DO UPDATE SET
                    gmail_thread_id=excluded.gmail_thread_id,
                    classification=excluded.classification,
                    decision_status=excluded.decision_status,
                    asana_task_gid=excluded.asana_task_gid,
                    processed_at=excluded.processed_at,
                    ignore_until=excluded.ignore_until,
                    error_message=excluded.error_message,
                    target_project_name_snapshot=excluded.target_project_name_snapshot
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
                    target_project_gid,
                    target_project_name_snapshot,
                ),
            )
            connection.commit()

    def _initialize(self) -> None:
        with self._connect() as connection:
            table_exists = connection.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name = 'gmail_auto_todo_state'
                """
            ).fetchone()
            if table_exists is None:
                self._create_table(connection)
                connection.commit()
                return

            columns = {
                str(row[1])
                for row in connection.execute("PRAGMA table_info(gmail_auto_todo_state)").fetchall()
            }
            if "target_project_gid" not in columns:
                self._migrate_legacy_table(connection)
                connection.commit()
                return
            if "target_project_name_snapshot" not in columns:
                connection.execute(
                    """
                    ALTER TABLE gmail_auto_todo_state
                    ADD COLUMN target_project_name_snapshot TEXT
                    """
                )
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.path))

    def _create_table(self, connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS gmail_auto_todo_state (
                gmail_message_id TEXT NOT NULL,
                gmail_thread_id TEXT,
                classification TEXT,
                decision_status TEXT,
                asana_task_gid TEXT,
                processed_at TEXT,
                ignore_until TEXT,
                error_message TEXT,
                target_project_gid TEXT NOT NULL DEFAULT '',
                target_project_name_snapshot TEXT,
                PRIMARY KEY (gmail_message_id, target_project_gid)
            )
            """
        )

    def _migrate_legacy_table(self, connection: sqlite3.Connection) -> None:
        legacy_table_name = "gmail_auto_todo_state_legacy_backup"
        connection.execute(f"DROP TABLE IF EXISTS {legacy_table_name}")
        connection.execute(f"ALTER TABLE gmail_auto_todo_state RENAME TO {legacy_table_name}")
        self._create_table(connection)
        connection.execute(
            f"""
            INSERT INTO gmail_auto_todo_state (
                gmail_message_id, gmail_thread_id, classification, decision_status,
                asana_task_gid, processed_at, ignore_until, error_message,
                target_project_gid, target_project_name_snapshot
            )
            SELECT gmail_message_id, gmail_thread_id, classification, decision_status,
                   asana_task_gid, processed_at, ignore_until, error_message,
                   ?, NULL
            FROM {legacy_table_name}
            """,
            (LEGACY_TARGET_PROJECT_GID,),
        )
        connection.execute(f"DROP TABLE {legacy_table_name}")

    def _normalize_target_project_gid(self, value: str | None) -> str:
        return str(value or "").strip()

    def _normalize_target_project_name_snapshot(self, value: str | None) -> str | None:
        normalized = str(value or "").strip()
        return normalized or None
