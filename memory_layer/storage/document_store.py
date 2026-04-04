"""SQLite-backed truth store for versioned perceived-object snapshots."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from common.config import load_memory_layer_settings
from common.models import PerceivedObject, StructuredQuery, StructuredResponse
from common.utils import ensure_directory, parse_datetime, utc_now

DEFAULT_TTL_DAYS: dict[str, int | None] = {
    "network": 180,
    "email": 365,
    "project": 365,
    "document": None,
    "crm": None,
}
_UNSET = object()


class DocumentStore:
    """Store append-only versions, current pointers, TTL state, and write-log metadata."""
    def __init__(self, db_path: Path | None = None):
        settings = load_memory_layer_settings()
        self.db_path = db_path or Path(settings.document_store_path)
        ensure_directory(self.db_path.parent)
        self._init_db()

    def _connect(self):
        connection = sqlite3.connect(str(self.db_path))
        connection.row_factory = sqlite3.Row
        return connection

    def _init_db(self) -> None:
        """Create the version, current-pointer, entity, and write-log tables if needed."""
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS perceived_object_versions (
                    perception_id TEXT PRIMARY KEY,
                    original_event_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL,
                    is_current INTEGER NOT NULL DEFAULT 1,
                    valid_from TEXT NOT NULL,
                    valid_to TEXT,
                    expires_at TEXT,
                    is_expired INTEGER NOT NULL DEFAULT 0,
                    source TEXT,
                    source_category TEXT,
                    language TEXT,
                    confidence REAL,
                    processing_time_ms INTEGER,
                    timestamp TEXT,
                    content_preview TEXT,
                    sentiment_json TEXT,
                    entities_json TEXT,
                    relationships_json TEXT,
                    classification_json TEXT,
                    embedding_json TEXT,
                    source_event_json TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS perceived_object_current (
                    original_event_id TEXT PRIMARY KEY,
                    perception_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS entities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    perception_id TEXT NOT NULL,
                    entity_text TEXT,
                    entity_type TEXT,
                    confidence REAL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS memory_write_log (
                    write_id TEXT PRIMARY KEY,
                    perception_id TEXT NOT NULL,
                    original_event_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL,
                    document_status TEXT NOT NULL,
                    vector_status TEXT NOT NULL,
                    graph_status TEXT NOT NULL,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_version_lineage ON perceived_object_versions(original_event_id, version_number)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_version_timestamp ON perceived_object_versions(timestamp)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_version_current ON perceived_object_versions(is_current, is_expired)"
            )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_perception ON entities(perception_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_text ON entities(entity_text)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_type ON entities(entity_type)")
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_write_log_status ON memory_write_log(document_status, vector_status, graph_status)"
            )
            connection.commit()

    def _ttl_days_for(self, perceived_object: PerceivedObject) -> int | None:
        """Resolve TTL from event metadata first and fall back to source-category defaults."""
        event = perceived_object.source_event
        if event:
            raw_ttl = event.metadata.get("ttl_days")
            if raw_ttl not in (None, ""):
                try:
                    return int(raw_ttl)
                except (TypeError, ValueError):
                    pass
            return DEFAULT_TTL_DAYS.get(event.source_category, 365)
        return 365

    def _expires_at_for(self, perceived_object: PerceivedObject) -> datetime | None:
        """Convert the chosen TTL policy into an absolute expiration timestamp."""
        ttl_days = self._ttl_days_for(perceived_object)
        if ttl_days is None:
            return None
        return perceived_object.timestamp + timedelta(days=ttl_days)

    def _current_expired(self, expires_at: str | None, *, now: datetime | None = None) -> bool:
        if not expires_at:
            return False
        return parse_datetime(expires_at) <= (now or utc_now())

    def _refresh_expiry_status(self) -> None:
        """Mark expired versions in-place without deleting historical snapshots."""
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                UPDATE perceived_object_versions
                SET is_expired = 1
                WHERE expires_at IS NOT NULL
                  AND is_expired = 0
                  AND expires_at <= ?
                """,
                (now,),
            )
            connection.commit()

    def _row_to_record(self, row: sqlite3.Row | None, *, as_of: datetime | None = None) -> dict[str, Any] | None:
        if not row:
            return None
        expires_at = row["expires_at"]
        if as_of:
            is_expired = self._current_expired(expires_at, now=as_of)
        else:
            is_expired = bool(row["is_expired"]) or self._current_expired(expires_at)
        return {
            "perception_id": row["perception_id"],
            "original_event_id": row["original_event_id"],
            "version_number": row["version_number"],
            "is_current": bool(row["is_current"]),
            "valid_from": row["valid_from"],
            "valid_to": row["valid_to"],
            "expires_at": expires_at,
            "is_expired": is_expired,
            "source": row["source"],
            "source_category": row["source_category"],
            "language": row["language"],
            "confidence": row["confidence"],
            "processing_time_ms": row["processing_time_ms"],
            "timestamp": row["timestamp"],
            "content_preview": row["content_preview"],
            "sentiment": json.loads(row["sentiment_json"]) if row["sentiment_json"] else {},
            "entities": json.loads(row["entities_json"]) if row["entities_json"] else [],
            "relationships": json.loads(row["relationships_json"]) if row["relationships_json"] else [],
            "classification_tags": json.loads(row["classification_json"]) if row["classification_json"] else [],
            "embedding": json.loads(row["embedding_json"]) if row["embedding_json"] else None,
            "source_event": json.loads(row["source_event_json"]) if row["source_event_json"] else {},
        }

    def _existing_record_for(self, perception_id: str, fallback_write_id: str) -> dict[str, Any]:
        record = self.get_by_perception_id(perception_id)
        if not record:
            raise RuntimeError(f"failed to load existing perceived object {perception_id}")
        existing_log = self.get_latest_write_log_for_perception(perception_id)
        record["write_id"] = existing_log["write_id"] if existing_log else fallback_write_id
        record["already_exists"] = True
        return record

    def add(self, perceived_object: PerceivedObject) -> dict[str, Any]:
        """Append a new versioned snapshot and create a write-log entry for projections."""
        event = perceived_object.source_event
        now = utc_now()
        expires_at = self._expires_at_for(perceived_object)
        write_id = f"write_{uuid.uuid4().hex}"

        try:
            with closing(self._connect()) as connection:
                cursor = connection.cursor()
                cursor.execute(
                    """
                    SELECT perception_id
                    FROM perceived_object_versions
                    WHERE perception_id = ?
                    """,
                    (perceived_object.perception_id,),
                )
                existing_row = cursor.fetchone()
                if existing_row:
                    return self._existing_record_for(perceived_object.perception_id, write_id)

                cursor.execute(
                    """
                    SELECT perception_id, version_number
                    FROM perceived_object_current
                    WHERE original_event_id = ?
                    """,
                    (perceived_object.original_event_id,),
                )
                current_row = cursor.fetchone()
                version_number = (current_row["version_number"] + 1) if current_row else 1

                if current_row:
                    # Closing the previous version here preserves a full lineage while keeping
                    # the separate current-pointer table trivial to query.
                    cursor.execute(
                        """
                        UPDATE perceived_object_versions
                        SET is_current = 0, valid_to = ?
                        WHERE perception_id = ?
                        """,
                        (perceived_object.timestamp.isoformat(), current_row["perception_id"]),
                    )

                cursor.execute(
                    """
                    INSERT INTO perceived_object_versions (
                        perception_id, original_event_id, version_number, is_current, valid_from, valid_to,
                        expires_at, is_expired, source, source_category, language, confidence, processing_time_ms,
                        timestamp, content_preview, sentiment_json, entities_json, relationships_json,
                        classification_json, embedding_json, source_event_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        perceived_object.perception_id,
                        perceived_object.original_event_id,
                        version_number,
                        1,
                        perceived_object.timestamp.isoformat(),
                        None,
                        expires_at.isoformat() if expires_at else None,
                        1 if expires_at and expires_at <= now else 0,
                        event.source if event else "",
                        event.source_category if event else "",
                        perceived_object.language,
                        perceived_object.confidence,
                        perceived_object.processing_time_ms,
                        perceived_object.timestamp.isoformat(),
                        perceived_object.content_preview,
                        json.dumps(perceived_object.sentiment.to_dict() if perceived_object.sentiment else {}),
                        json.dumps([entity.to_dict() for entity in perceived_object.entities]),
                        json.dumps([relationship.to_dict() for relationship in perceived_object.relationships]),
                        json.dumps(perceived_object.classification_tags),
                        json.dumps(perceived_object.embedding.to_dict() if perceived_object.embedding else None),
                        json.dumps(event.to_dict() if event else {}),
                        now.isoformat(),
                    ),
                )
                cursor.execute("DELETE FROM entities WHERE perception_id = ?", (perceived_object.perception_id,))
                for entity in perceived_object.entities:
                    cursor.execute(
                        """
                        INSERT INTO entities (perception_id, entity_text, entity_type, confidence)
                        VALUES (?, ?, ?, ?)
                        """,
                        (perceived_object.perception_id, entity.text, entity.type, entity.confidence),
                    )
                cursor.execute(
                    """
                    INSERT INTO perceived_object_current (original_event_id, perception_id, version_number, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(original_event_id)
                    DO UPDATE SET
                        perception_id = excluded.perception_id,
                        version_number = excluded.version_number,
                        updated_at = excluded.updated_at
                    """,
                    (
                        perceived_object.original_event_id,
                        perceived_object.perception_id,
                        version_number,
                        now.isoformat(),
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO memory_write_log (
                        write_id, perception_id, original_event_id, version_number, document_status,
                        vector_status, graph_status, last_error, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        write_id,
                        perceived_object.perception_id,
                        perceived_object.original_event_id,
                        version_number,
                        "succeeded",
                        "pending",
                        "pending",
                        None,
                        now.isoformat(),
                        now.isoformat(),
                    ),
                )
                connection.commit()
        except sqlite3.IntegrityError as exc:
            if "perceived_object_versions.perception_id" not in str(exc):
                raise
            return self._existing_record_for(perceived_object.perception_id, write_id)

        record = self.get_by_perception_id(perceived_object.perception_id)
        if not record:
            raise RuntimeError(f"failed to load persisted perceived object {perceived_object.perception_id}")
        record["write_id"] = write_id
        record["already_exists"] = False
        return record

    def add_batch(self, perceived_objects: list[PerceivedObject]) -> list[dict[str, Any]]:
        return [self.add(perceived_object) for perceived_object in perceived_objects]

    def purge_source(self, source: str) -> dict[str, Any]:
        """Remove all persisted versions for one source and return affected lineage ids."""
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT perception_id, original_event_id
                FROM perceived_object_versions
                WHERE source = ?
                """,
                (source,),
            )
            rows = cursor.fetchall()
            if not rows:
                return {
                    "source": source,
                    "perception_ids": [],
                    "original_event_ids": [],
                    "deleted_versions": 0,
                    "deleted_current": 0,
                    "deleted_entities": 0,
                    "deleted_write_logs": 0,
                }

            perception_ids = sorted({str(row["perception_id"]) for row in rows if row["perception_id"]})
            original_event_ids = sorted({str(row["original_event_id"]) for row in rows if row["original_event_id"]})

            perception_placeholders = ", ".join("?" for _ in perception_ids)
            original_placeholders = ", ".join("?" for _ in original_event_ids)

            cursor.execute(
                f"DELETE FROM entities WHERE perception_id IN ({perception_placeholders})",
                perception_ids,
            )
            deleted_entities = cursor.rowcount or 0

            cursor.execute(
                f"""
                DELETE FROM memory_write_log
                WHERE perception_id IN ({perception_placeholders})
                   OR original_event_id IN ({original_placeholders})
                """,
                [*perception_ids, *original_event_ids],
            )
            deleted_write_logs = cursor.rowcount or 0

            cursor.execute(
                f"DELETE FROM perceived_object_current WHERE original_event_id IN ({original_placeholders})",
                original_event_ids,
            )
            deleted_current = cursor.rowcount or 0

            cursor.execute(
                "DELETE FROM perceived_object_versions WHERE source = ?",
                (source,),
            )
            deleted_versions = cursor.rowcount or 0
            connection.commit()

        return {
            "source": source,
            "perception_ids": perception_ids,
            "original_event_ids": original_event_ids,
            "deleted_versions": deleted_versions,
            "deleted_current": deleted_current,
            "deleted_entities": deleted_entities,
            "deleted_write_logs": deleted_write_logs,
        }

    def get_by_perception_id(self, perception_id: str) -> dict[str, Any] | None:
        """Return one stored snapshot by its immutable perception identifier."""
        self._refresh_expiry_status()
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT perception_id, original_event_id, version_number, is_current, valid_from, valid_to,
                       expires_at, is_expired, source, source_category, language, confidence, processing_time_ms,
                       timestamp, content_preview, sentiment_json, entities_json, relationships_json,
                       classification_json, embedding_json, source_event_json
                FROM perceived_object_versions
                WHERE perception_id = ?
                """,
                (perception_id,),
            )
            row = cursor.fetchone()
        return self._row_to_record(row)

    def get_perceived_object(self, perception_id: str) -> PerceivedObject | None:
        record = self.get_by_perception_id(perception_id)
        if not record:
            return None
        return PerceivedObject.from_dict(record)

    def get_write_log(self, write_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute("SELECT * FROM memory_write_log WHERE write_id = ?", (write_id,))
            row = cursor.fetchone()
        return dict(row) if row else None

    def get_latest_write_log_for_perception(self, perception_id: str) -> dict[str, Any] | None:
        """Return the latest projection write-log entry for one perception snapshot."""
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT *
                FROM memory_write_log
                WHERE perception_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (perception_id,),
            )
            row = cursor.fetchone()
        return dict(row) if row else None

    def update_write_log(
        self,
        write_id: str,
        *,
        vector_status: str | None = None,
        graph_status: str | None = None,
        last_error: str | None | object = _UNSET,
    ) -> None:
        """Update projection status for a write-log row without overwriting other fields."""
        assignments: list[str] = ["updated_at = ?"]
        params: list[Any] = [utc_now().isoformat()]
        if vector_status is not None:
            assignments.append("vector_status = ?")
            params.append(vector_status)
        if graph_status is not None:
            assignments.append("graph_status = ?")
            params.append(graph_status)
        if last_error is not _UNSET:
            assignments.append("last_error = ?")
            params.append(last_error)
        params.append(write_id)
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                f"UPDATE memory_write_log SET {', '.join(assignments)} WHERE write_id = ?",
                params,
            )
            connection.commit()

    def list_pending_writes(self) -> list[dict[str, Any]]:
        """Return write-log rows whose projections still require reconciliation."""
        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT *
                FROM memory_write_log
                WHERE document_status = 'succeeded'
                  AND (vector_status != 'succeeded' OR graph_status != 'succeeded')
                ORDER BY created_at ASC
                """
            )
            rows = cursor.fetchall()
        return [dict(row) for row in rows]

    def structured_query(self, query: StructuredQuery) -> StructuredResponse:
        """Query the document truth store with current/history/expiry semantics applied."""
        self._refresh_expiry_status()

        clauses = ["1=1"]
        params: list[Any] = []
        as_of = query.as_of

        if as_of:
            as_of_iso = as_of.isoformat()
            clauses.append("v.valid_from <= ?")
            params.append(as_of_iso)
            clauses.append("(v.valid_to IS NULL OR v.valid_to > ?)")
            params.append(as_of_iso)
        elif not query.include_history:
            clauses.append("v.is_current = 1")

        if not query.include_expired:
            if as_of:
                clauses.append("(v.expires_at IS NULL OR v.expires_at > ?)")
                params.append(as_of.isoformat())
            else:
                clauses.append("v.is_expired = 0")

        if query.entity_type:
            clauses.append(
                "EXISTS (SELECT 1 FROM entities e WHERE e.perception_id = v.perception_id AND e.entity_type = ?)"
            )
            params.append(query.entity_type)

        if query.date_from:
            clauses.append("v.timestamp >= ?")
            params.append(query.date_from.isoformat())

        if query.date_to:
            clauses.append("v.timestamp <= ?")
            params.append(query.date_to.isoformat())

        if query.keywords:
            keyword_clauses = []
            for keyword in query.keywords:
                keyword_clauses.append(
                    "(LOWER(v.content_preview) LIKE ? OR EXISTS (SELECT 1 FROM entities e WHERE e.perception_id = v.perception_id AND LOWER(e.entity_text) LIKE ?))"
                )
                term = f"%{keyword.lower()}%"
                params.extend([term, term])
            clauses.append("(" + " OR ".join(keyword_clauses) + ")")

        where_sql = " AND ".join(clauses)

        with closing(self._connect()) as connection:
            cursor = connection.cursor()
            cursor.execute(f"SELECT COUNT(*) FROM perceived_object_versions v WHERE {where_sql}", params)
            total = cursor.fetchone()[0]
            cursor.execute(
                f"""
                SELECT perception_id, original_event_id, version_number, is_current, valid_from, valid_to,
                       expires_at, is_expired, source, source_category, language, confidence, processing_time_ms,
                       timestamp, content_preview, sentiment_json, entities_json, relationships_json,
                       classification_json, embedding_json, source_event_json
                FROM perceived_object_versions v
                WHERE {where_sql}
                ORDER BY timestamp DESC, version_number DESC
                LIMIT ? OFFSET ?
                """,
                params + [query.limit, query.offset],
            )
            rows = cursor.fetchall()

        results = [self._row_to_record(row, as_of=as_of) for row in rows]
        return StructuredResponse(total=total, results=[result for result in results if result], query_time_ms=0)
