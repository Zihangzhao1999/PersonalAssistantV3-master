from __future__ import annotations

from dataclasses import dataclass, field

from input_layer.storage.database import InputLayerDatabase


@dataclass
class SyncStateStore:
    database: InputLayerDatabase = field(default_factory=InputLayerDatabase)

    def get(self, integration_id: str) -> dict | None:
        return self.database.get_sync_state(integration_id)

    def update(self, integration_id: str, cursor: str | None, last_sync_time: str | None) -> None:
        self.database.upsert_sync_state(
            integration_id=integration_id,
            cursor=cursor,
            last_sync_time=last_sync_time,
        )

    def reset(self, integration_id: str) -> None:
        self.database.delete_sync_state(integration_id)
