"""Storage coordinator that treats DocumentStore as the source of truth."""

from __future__ import annotations

from dataclasses import dataclass, field

from common.bus import get_bus
from common.constants import CHANNEL_MEMORY_UPDATES
from common.models import PerceivedObject

from memory_layer.storage.cache import Cache
from memory_layer.storage.document_store import DocumentStore
from memory_layer.storage.graph_store import GraphStore
from memory_layer.storage.vector_store import VectorStore


@dataclass
class StorageCoordinator:
    """Persist snapshots first, then project them into vector and graph views."""
    vector_store: VectorStore = field(default_factory=VectorStore)
    graph_store: GraphStore = field(default_factory=GraphStore)
    document_store: DocumentStore = field(default_factory=DocumentStore)
    cache: Cache = field(default_factory=Cache)

    def __post_init__(self):
        """Resolve the shared bus lazily so tests can substitute runtime settings first."""
        self.bus = get_bus()

    def _publish_success(self, record: dict) -> None:
        """Publish memory updates only after all current projections have succeeded."""
        self.bus.publish(
            CHANNEL_MEMORY_UPDATES,
            {
                "perception_id": record["perception_id"],
                "original_event_id": record["original_event_id"],
                "version_number": record["version_number"],
            },
        )

    def _project_record(self, record: dict) -> bool:
        """Project one document snapshot into vector and graph stores with write-log updates."""
        write_id = record["write_id"]
        success = True

        try:
            self.vector_store.apply_projection(record)
            self.document_store.update_write_log(write_id, vector_status="succeeded")
        except Exception as exc:
            success = False
            self.document_store.update_write_log(write_id, vector_status="failed", last_error=str(exc))

        try:
            self.graph_store.apply_projection(record)
            self.document_store.update_write_log(write_id, graph_status="succeeded")
        except Exception as exc:
            success = False
            self.document_store.update_write_log(write_id, graph_status="failed", last_error=str(exc))

        if success:
            self.document_store.update_write_log(write_id, last_error=None)
            self._publish_success(record)
        return success

    def process_batch(self, perceived_objects: list[PerceivedObject]) -> None:
        """Persist a batch and clear cached query results only when something changed."""
        if not perceived_objects:
            return
        wrote_any = False
        for perceived_object in perceived_objects:
            record = self.document_store.add(perceived_object)
            wrote_any = True
            # Replayed events stay idempotent: the historical snapshot already exists,
            # so projections and cache invalidation can be skipped.
            if record.get("already_exists"):
                continue
            self._project_record(record)
        if wrote_any:
            self.cache.clear_pattern("query:")

    def reconcile_pending_writes(self) -> list[dict]:
        """Replay failed projections from the document truth source until they succeed."""
        repaired: list[dict] = []
        for write_entry in self.document_store.list_pending_writes():
            record = self.document_store.get_by_perception_id(write_entry["perception_id"])
            if not record:
                continue
            record["write_id"] = write_entry["write_id"]
            if self._project_record(record):
                repaired.append(record)
        if repaired:
            self.cache.clear_pattern("query:")
        return repaired
