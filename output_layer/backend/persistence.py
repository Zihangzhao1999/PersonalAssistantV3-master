"""SQLite persistence for output-layer users, notifications, and feedback records."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Callable, TypeVar

from common.config import load_output_layer_settings
from common.utils import ensure_directory, stable_event_id, utc_now
from output_layer.backend.models.feedback import FeedbackRecord
from output_layer.backend.models.notification import NotificationRecord
from output_layer.backend.models.user import UserPreference

T = TypeVar("T")


class OutputPersistence:
    """Provide durable storage for user-facing output metadata and preferences."""
    def __init__(self, database_path: str | Path | None = None):
        settings = load_output_layer_settings()
        self.database_path = Path(database_path or settings.database_path)
        ensure_directory(self.database_path.parent)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.database_path))
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        """Create the SQLite tables used by the output layer if they do not exist yet."""
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    email TEXT,
                    password_hash TEXT NOT NULL,
                    password_salt TEXT NOT NULL,
                    channels_json TEXT NOT NULL,
                    receive_risks INTEGER NOT NULL DEFAULT 1,
                    receive_tasks INTEGER NOT NULL DEFAULT 1,
                    receive_briefings INTEGER NOT NULL DEFAULT 1,
                    slack_webhook_url TEXT,
                    teams_webhook_url TEXT,
                    mobile_endpoint TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS feedback_records (
                    feedback_id TEXT PRIMARY KEY,
                    user_id TEXT,
                    feedback_type TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    correction TEXT,
                    payload_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    recorded_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    notification_id TEXT PRIMARY KEY,
                    channel TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                """
            )
            connection.commit()

    def _with_schema_retry(self, operation: Callable[[], T]) -> T:
        """Retry one SQLite operation after lazily re-initializing the schema."""
        try:
            return operation()
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            self._initialize()
            return operation()

    def get_user_record(self, user_id: str) -> dict | None:
        def _query() -> dict | None:
            with closing(self._connect()) as connection:
                cursor = connection.cursor()
                cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
                row = cursor.fetchone()
            return dict(row) if row else None

        return self._with_schema_retry(_query)

    def upsert_user(
        self,
        preference: UserPreference,
        *,
        password_hash: str,
        password_salt: str,
    ) -> UserPreference:
        """Insert or update a local user account together with delivery preferences."""
        now = utc_now().isoformat()
        existing = self.get_user_record(preference.user_id)
        created_at = existing.get("created_at", now) if existing else now
        def _upsert() -> None:
            with closing(self._connect()) as connection:
                cursor = connection.cursor()
                cursor.execute(
                    """
                    INSERT INTO users (
                        user_id, email, password_hash, password_salt, channels_json,
                        receive_risks, receive_tasks, receive_briefings,
                        slack_webhook_url, teams_webhook_url, mobile_endpoint,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        email = excluded.email,
                        password_hash = excluded.password_hash,
                        password_salt = excluded.password_salt,
                        channels_json = excluded.channels_json,
                        receive_risks = excluded.receive_risks,
                        receive_tasks = excluded.receive_tasks,
                        receive_briefings = excluded.receive_briefings,
                        slack_webhook_url = excluded.slack_webhook_url,
                        teams_webhook_url = excluded.teams_webhook_url,
                        mobile_endpoint = excluded.mobile_endpoint,
                        updated_at = excluded.updated_at
                    """,
                    (
                        preference.user_id,
                        preference.email,
                        password_hash,
                        password_salt,
                        json.dumps(preference.channels, ensure_ascii=False),
                        int(preference.receive_risks),
                        int(preference.receive_tasks),
                        int(preference.receive_briefings),
                        preference.slack_webhook_url,
                        preference.teams_webhook_url,
                        preference.mobile_endpoint,
                        created_at,
                        now,
                    ),
                )
                connection.commit()

        self._with_schema_retry(_upsert)
        return self.get_user_preference(preference.user_id) or preference

    def update_user_preference(self, user_id: str, updates: dict) -> UserPreference:
        """Apply partial preference updates while preserving credentials and timestamps."""
        existing = self.get_user_record(user_id)
        if existing is None:
            raise KeyError(f"user not found: {user_id}")
        preference = UserPreference.from_dict(
            {
                "user_id": user_id,
                "email": updates.get("email", existing.get("email")),
                "channels": updates.get("channels", json.loads(existing.get("channels_json") or "[]") or ["web"]),
                "receive_risks": updates.get("receive_risks", bool(existing.get("receive_risks", 1))),
                "receive_tasks": updates.get("receive_tasks", bool(existing.get("receive_tasks", 1))),
                "receive_briefings": updates.get("receive_briefings", bool(existing.get("receive_briefings", 1))),
                "slack_webhook_url": updates.get("slack_webhook_url", existing.get("slack_webhook_url")),
                "teams_webhook_url": updates.get("teams_webhook_url", existing.get("teams_webhook_url")),
                "mobile_endpoint": updates.get("mobile_endpoint", existing.get("mobile_endpoint")),
                "created_at": existing.get("created_at", ""),
                "updated_at": existing.get("updated_at", ""),
            }
        )
        return self.upsert_user(
            preference,
            password_hash=existing["password_hash"],
            password_salt=existing["password_salt"],
        )

    def get_user_preference(self, user_id: str) -> UserPreference | None:
        row = self.get_user_record(user_id)
        if row is None:
            return None
        return UserPreference.from_dict(
            {
                "user_id": row["user_id"],
                "email": row["email"],
                "channels": json.loads(row["channels_json"] or "[]") or ["web"],
                "receive_risks": bool(row["receive_risks"]),
                "receive_tasks": bool(row["receive_tasks"]),
                "receive_briefings": bool(row["receive_briefings"]),
                "slack_webhook_url": row["slack_webhook_url"],
                "teams_webhook_url": row["teams_webhook_url"],
                "mobile_endpoint": row["mobile_endpoint"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        )

    def list_user_preferences(self) -> list[UserPreference]:
        def _query() -> list[UserPreference]:
            with closing(self._connect()) as connection:
                cursor = connection.cursor()
                cursor.execute("SELECT * FROM users ORDER BY user_id")
                rows = cursor.fetchall()
            return [self.get_user_preference(row["user_id"]) for row in rows if row]

        return self._with_schema_retry(_query)

    def save_feedback(self, payload: dict) -> dict:
        """Persist one feedback record in a queryable relational store."""
        feedback = FeedbackRecord(
            feedback_id=payload.get("feedback_id", stable_event_id("fb", json.dumps(payload, sort_keys=True, ensure_ascii=False))),
            user_id=payload.get("user_id"),
            feedback_type=payload.get("feedback_type", "general"),
            prompt=payload.get("prompt", ""),
            correction=payload.get("correction"),
            payload=payload.get("payload", payload),
            metadata=payload.get("metadata", {}),
            recorded_at=payload.get("recorded_at", utc_now().isoformat()),
        )
        def _save() -> None:
            with closing(self._connect()) as connection:
                cursor = connection.cursor()
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO feedback_records (
                        feedback_id, user_id, feedback_type, prompt, correction,
                        payload_json, metadata_json, recorded_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        feedback.feedback_id,
                        feedback.user_id,
                        feedback.feedback_type,
                        feedback.prompt,
                        feedback.correction,
                        json.dumps(feedback.payload, ensure_ascii=False),
                        json.dumps(feedback.metadata, ensure_ascii=False),
                        feedback.recorded_at,
                    ),
                )
                connection.commit()

        self._with_schema_retry(_save)
        return feedback.to_dict()

    def list_feedback(self) -> list[dict]:
        def _query() -> list[dict]:
            with closing(self._connect()) as connection:
                cursor = connection.cursor()
                cursor.execute("SELECT * FROM feedback_records ORDER BY recorded_at DESC")
                rows = cursor.fetchall()
            return [
                FeedbackRecord(
                    feedback_id=row["feedback_id"],
                    user_id=row["user_id"],
                    feedback_type=row["feedback_type"],
                    prompt=row["prompt"],
                    correction=row["correction"],
                    payload=json.loads(row["payload_json"] or "{}"),
                    metadata=json.loads(row["metadata_json"] or "{}"),
                    recorded_at=row["recorded_at"],
                ).to_dict()
                for row in rows
            ]

        return self._with_schema_retry(_query)

    def save_notification(self, notification: NotificationRecord) -> dict:
        """Persist one normalized notification or delivery audit record."""
        payload = notification.to_dict()
        def _save() -> None:
            with closing(self._connect()) as connection:
                cursor = connection.cursor()
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO notifications (
                        notification_id, channel, status, payload_json, metadata_json, recorded_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        notification.notification_id,
                        notification.channel,
                        notification.status,
                        json.dumps(notification.payload, ensure_ascii=False),
                        json.dumps(notification.metadata, ensure_ascii=False),
                        notification.recorded_at,
                    ),
                )
                connection.commit()

        self._with_schema_retry(_save)
        return payload

    def list_notifications(self) -> list[dict]:
        """Return notifications in chronological order for stable API semantics."""
        def _query() -> list[dict]:
            with closing(self._connect()) as connection:
                cursor = connection.cursor()
                cursor.execute("SELECT rowid, * FROM notifications ORDER BY recorded_at ASC, rowid ASC")
                rows = cursor.fetchall()
            return [
                NotificationRecord(
                    notification_id=row["notification_id"],
                    channel=row["channel"],
                    status=row["status"],
                    payload=json.loads(row["payload_json"] or "{}"),
                    metadata=json.loads(row["metadata_json"] or "{}"),
                    recorded_at=row["recorded_at"],
                ).to_dict()
                for row in rows
            ]

        return self._with_schema_retry(_query)
