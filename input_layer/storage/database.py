from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from common.config import load_input_layer_settings
from common.utils import ensure_directory, utc_now


@dataclass
class InputLayerDatabase:
    db_path: Path | None = None

    def __post_init__(self):
        if self.db_path is None:
            settings = load_input_layer_settings()
            database_url = settings.database_url
            if database_url.startswith("sqlite:///"):
                self.db_path = Path(database_url.replace("sqlite:///", "", 1))
            else:
                self.db_path = Path("data/input_layer.db")
        ensure_directory(self.db_path.parent)
        self._init_db()

    def _connect(self):
        return sqlite3.connect(str(self.db_path))

    def _init_db(self) -> None:
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS credentials (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    integration_id TEXT NOT NULL UNIQUE,
                    access_token TEXT,
                    refresh_token TEXT,
                    expires_at TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self._ensure_column(cursor, "credentials", "credential_type", "TEXT")
            self._ensure_column(cursor, "credentials", "credential_ref", "TEXT")
            self._ensure_column(cursor, "credentials", "status", "TEXT")
            self._ensure_column(cursor, "credentials", "last_validated_at", "TEXT")
            self._ensure_column(cursor, "credentials", "last_error", "TEXT")
            self._ensure_column(cursor, "credentials", "updated_at", "TEXT")
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_state (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    integration_id TEXT NOT NULL UNIQUE,
                    cursor TEXT,
                    last_sync_time TEXT
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS raw_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT,
                    raw_data TEXT,
                    error_count INTEGER DEFAULT 0,
                    last_error TEXT,
                    received_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.commit()

    def _ensure_column(self, cursor, table_name: str, column_name: str, definition: str) -> None:
        columns = {
            row[1]
            for row in cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
        }
        if column_name not in columns:
            cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")

    def _ensure_ready(self) -> None:
        self._init_db()

    def upsert_credential(
        self,
        integration_id: str,
        access_token: str | None,
        refresh_token: str | None = None,
        expires_at: str | None = None,
        credential_type: str | None = None,
        credential_ref: str | None = None,
        status: str | None = None,
        last_validated_at: str | None = None,
        last_error: str | None = None,
        updated_at: str | None = None,
    ) -> None:
        self._ensure_ready()
        updated_at = updated_at or utc_now().isoformat()
        with closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO credentials (
                    integration_id, access_token, refresh_token, expires_at, credential_type,
                    credential_ref, status, last_validated_at, last_error, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(integration_id) DO UPDATE SET
                    access_token=excluded.access_token,
                    refresh_token=excluded.refresh_token,
                    expires_at=excluded.expires_at,
                    credential_type=excluded.credential_type,
                    credential_ref=excluded.credential_ref,
                    status=excluded.status,
                    last_validated_at=excluded.last_validated_at,
                    last_error=excluded.last_error,
                    updated_at=excluded.updated_at
                """,
                (
                    integration_id,
                    access_token,
                    refresh_token,
                    expires_at,
                    credential_type,
                    credential_ref,
                    status,
                    last_validated_at,
                    last_error,
                    updated_at,
                ),
            )
            connection.commit()

    def get_credential(self, integration_id: str) -> dict | None:
        self._ensure_ready()
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT integration_id, access_token, refresh_token, expires_at, created_at,
                       credential_type, credential_ref, status, last_validated_at, last_error, updated_at
                FROM credentials
                WHERE integration_id = ?
                """,
                (integration_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "integration_id": row[0],
            "access_token": row[1],
            "refresh_token": row[2],
            "expires_at": row[3],
            "created_at": row[4],
            "credential_type": row[5],
            "credential_ref": row[6],
            "status": row[7],
            "last_validated_at": row[8],
            "last_error": row[9],
            "updated_at": row[10],
        }

    def list_credentials(self) -> list[dict]:
        self._ensure_ready()
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT integration_id, access_token, refresh_token, expires_at, created_at,
                       credential_type, credential_ref, status, last_validated_at, last_error, updated_at
                FROM credentials
                ORDER BY integration_id ASC
                """
            ).fetchall()
        return [
            {
                "integration_id": row[0],
                "access_token": row[1],
                "refresh_token": row[2],
                "expires_at": row[3],
                "created_at": row[4],
                "credential_type": row[5],
                "credential_ref": row[6],
                "status": row[7],
                "last_validated_at": row[8],
                "last_error": row[9],
                "updated_at": row[10],
            }
            for row in rows
        ]

    def upsert_sync_state(self, integration_id: str, cursor: str | None, last_sync_time: str | None) -> None:
        self._ensure_ready()
        with closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO sync_state (integration_id, cursor, last_sync_time)
                VALUES (?, ?, ?)
                ON CONFLICT(integration_id) DO UPDATE SET
                    cursor=excluded.cursor,
                    last_sync_time=excluded.last_sync_time
                """,
                (integration_id, cursor, last_sync_time),
            )
            connection.commit()

    def get_sync_state(self, integration_id: str) -> dict | None:
        self._ensure_ready()
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT integration_id, cursor, last_sync_time FROM sync_state WHERE integration_id = ?",
                (integration_id,),
            ).fetchone()
        if not row:
            return None
        return {"integration_id": row[0], "cursor": row[1], "last_sync_time": row[2]}

    def delete_sync_state(self, integration_id: str) -> None:
        self._ensure_ready()
        with closing(self._connect()) as connection:
            connection.execute(
                "DELETE FROM sync_state WHERE integration_id = ?",
                (integration_id,),
            )
            connection.commit()

    def delete_raw_records_by_source(self, source: str) -> int:
        self._ensure_ready()
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                "DELETE FROM raw_records WHERE source = ?",
                (source,),
            )
            deleted = cursor.rowcount or 0
            connection.commit()
        return deleted
