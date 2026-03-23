"""Cursor and incremental-sync management for input integrations."""

from __future__ import annotations

from dataclasses import dataclass, field

from common.utils import parse_datetime
from input_layer.sync_engine.sync_state_store import SyncStateStore


@dataclass
class SyncManager:
    """Read and advance per-integration sync state without leaking connector specifics upward."""
    state_store: SyncStateStore = field(default_factory=SyncStateStore)

    def get_cursor(self, integration_id: str) -> str | None:
        """Return the last committed connector cursor for incremental fetches."""
        state = self.state_store.get(integration_id)
        return state.get("cursor") if state else None

    def filter_records(self, integration_id: str, records: list[dict]) -> list[dict]:
        """Drop records older than the last successful sync timestamp when available."""
        state = self.state_store.get(integration_id)
        if not state or not state.get("last_sync_time"):
            return list(records)
        cutoff = parse_datetime(state["last_sync_time"])
        filtered = []
        for record in records:
            record_time = parse_datetime(
                record.get("updated_at")
                or record.get("modified_time")
                or record.get("timestamp")
                or record.get("created_at")
                or record.get("published_time")
            )
            if record_time >= cutoff:
                filtered.append(record)
        return filtered

    def commit(self, integration_id: str, records: list[dict]) -> None:
        """Advance the stored cursor and last sync timestamp after a successful batch."""
        if not records:
            return
        latest = None
        cursor = None
        for record in records:
            cursor = (
                record.get("message_id")
                or record.get("task_id")
                or record.get("issue_id")
                or record.get("file_id")
                or record.get("contact_id")
                or cursor
            )
            record_time = parse_datetime(
                record.get("updated_at")
                or record.get("modified_time")
                or record.get("timestamp")
                or record.get("created_at")
                or record.get("published_time")
            )
            if latest is None or record_time > latest:
                latest = record_time
        self.state_store.update(integration_id, cursor=cursor, last_sync_time=latest.isoformat() if latest else None)

    def reset_integrations(self, integration_ids: list[str]) -> None:
        """Clear stored sync state for a one-time re-visibility pass on selected sources."""
        for integration_id in integration_ids:
            self.state_store.reset(integration_id)
