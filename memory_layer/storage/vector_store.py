"""Vector projection store for current, searchable Memory-layer snapshots.

The document store keeps the authoritative version history. This store keeps
only the latest active projection for similarity search so vector retrieval
matches the current organizational view instead of returning superseded or
expired records by default.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from common.config import load_memory_layer_settings
from common.constants import DATA_DIR
from common.models import PerceivedObject, VectorSearchResult
from common.utils import cosine_similarity, ensure_directory, parse_datetime, read_json_file, write_json_file


class VectorStore:
    """Persist current vector projections in ChromaDB with JSON fallback."""

    def __init__(self, path: Path | None = None):
        """Initialize the store and prefer ChromaDB when available."""
        settings = load_memory_layer_settings()
        configured_path = Path(path) if path is not None else Path(settings.vector_store_path)
        self.chroma_root = configured_path if not configured_path.suffix else configured_path.parent / "chromadb"
        self.path = configured_path if configured_path.suffix else DATA_DIR / "memory_vector_store.json"
        if path is not None and not configured_path.suffix:
            self.path = configured_path.parent / "memory_vector_store.json"
        self.records = read_json_file(self.path, {})
        self._collection = None
        self.backend = "json-fallback"
        self.initialization_error: str | None = None
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            ensure_directory(self.chroma_root)
            # Keep Chroma's own telemetry disabled, but avoid injecting the
            # built-in posthog sender whose signature is noisy in this env.
            client = chromadb.PersistentClient(
                path=str(self.chroma_root),
                settings=ChromaSettings(
                    anonymized_telemetry=False,
                    chroma_telemetry_impl="common.chroma_telemetry.NoOpChromaTelemetry",
                ),
            )
            self._collection = client.get_or_create_collection(name="perceived_objects")
            self.backend = "chromadb"
        except Exception as exc:
            self._collection = None
            self.backend = "json-fallback"
            self.initialization_error = str(exc)

    def _persist(self) -> None:
        """Persist fallback JSON data when ChromaDB is not active."""
        if self._collection is None:
            write_json_file(self.path, self.records)

    def _build_projection(self, perceived_object: PerceivedObject) -> dict[str, Any] | None:
        """Build the current-version vector record from a perceived object."""
        if not perceived_object.embedding:
            return None
        event = perceived_object.source_event
        return {
            "perception_id": perceived_object.perception_id,
            "original_event_id": perceived_object.original_event_id,
            "version_number": 1,
            "is_current": True,
            "valid_from": perceived_object.timestamp.isoformat(),
            "valid_to": None,
            "expires_at": None,
            "is_expired": False,
            "source": event.source if event else "",
            "source_category": event.source_category if event else "",
            "language": perceived_object.language,
            "timestamp": perceived_object.timestamp.isoformat(),
            "content_preview": perceived_object.content_preview,
            "classification_tags": perceived_object.classification_tags,
            "entity_types": sorted({entity.type for entity in perceived_object.entities}),
            "embedding": perceived_object.embedding.to_dict(),
        }

    def remove_projection(self, original_event_id: str) -> None:
        """Remove the current vector projection for a version lineage key."""
        if self._collection is not None:
            try:
                self._collection.delete(ids=[original_event_id])
            except Exception:
                pass
        if original_event_id in self.records:
            self.records.pop(original_event_id, None)
            self._persist()

    def remove_projections(self, original_event_ids: list[str]) -> int:
        """Remove a batch of current vector projections by lineage key."""
        count = 0
        for original_event_id in {item for item in original_event_ids if item}:
            self.remove_projection(original_event_id)
            count += 1
        return count

    def apply_projection(self, record: dict[str, Any]) -> None:
        """Apply or remove a current projection based on version state flags."""
        embedding = record.get("embedding")
        original_event_id = record.get("original_event_id")
        if not original_event_id:
            return
        if not embedding or record.get("is_expired") or not record.get("is_current", True):
            # Expired and superseded versions must disappear from similarity
            # search even though the full lineage remains in DocumentStore.
            self.remove_projection(original_event_id)
            return

        metadata = {
            "perception_id": record["perception_id"],
            "original_event_id": original_event_id,
            "version_number": int(record.get("version_number", 1)),
            "is_current": 1 if record.get("is_current", True) else 0,
            "expires_at": record.get("expires_at") or "",
            "is_expired": 1 if record.get("is_expired") else 0,
            "source": record.get("source", ""),
            "source_category": record.get("source_category", ""),
            "language": record.get("language", ""),
            "timestamp": record.get("timestamp", ""),
            "content_preview": record.get("content_preview", ""),
            "classification_tags": json.dumps(record.get("classification_tags", []), ensure_ascii=False),
            "entity_types": json.dumps(
                record.get("entity_types") or sorted({entity["type"] for entity in record.get("entities", [])}),
                ensure_ascii=False,
            ),
        }
        if self._collection is not None:
            try:
                self._collection.upsert(
                    ids=[original_event_id],
                    documents=[record.get("content_preview", "")],
                    embeddings=[embedding["vector"]],
                    metadatas=[metadata],
                )
                return
            except Exception:
                pass
        self.records[original_event_id] = {"vector": embedding["vector"], "metadata": metadata}
        self._persist()

    def add(self, perceived_object: PerceivedObject) -> None:
        """Compatibility helper for direct single-object projection writes."""
        record = self._build_projection(perceived_object)
        if record:
            self.apply_projection(record)

    def add_batch(self, perceived_objects: list[PerceivedObject]) -> None:
        """Add a batch of current projections one object at a time."""
        for perceived_object in perceived_objects:
            self.add(perceived_object)

    def similarity_search(self, query_vector: list[float], top_k: int = 10, filter: dict | None = None) -> list[VectorSearchResult]:
        """Search the current vector projection and return ranked matches."""
        if self._collection is not None:
            try:
                response = self._collection.query(query_embeddings=[query_vector], n_results=top_k)
                ids = response.get("ids", [[]])[0]
                distances = response.get("distances", [[]])[0]
                metadatas = response.get("metadatas", [[]])[0]
                results = []
                for _, distance, metadata in zip(ids, distances, metadatas):
                    if filter and any(metadata.get(key) != value for key, value in filter.items()):
                        continue
                    results.append(
                        VectorSearchResult(
                            perception_id=metadata.get("perception_id", ""),
                            similarity_score=round(max(0.0, 1.0 - float(distance)), 6),
                            content_preview=metadata.get("content_preview", ""),
                            timestamp=parse_datetime(metadata.get("timestamp")),
                            entities=[],
                        )
                    )
                if results:
                    return results[:top_k]
            except Exception:
                pass
        scored = []
        for record in self.records.values():
            metadata = record["metadata"]
            if filter and any(metadata.get(key) != value for key, value in filter.items()):
                continue
            similarity = cosine_similarity(query_vector, record["vector"])
            scored.append(
                VectorSearchResult(
                    perception_id=metadata["perception_id"],
                    similarity_score=round(similarity, 6),
                    content_preview=metadata.get("content_preview", ""),
                    timestamp=parse_datetime(metadata["timestamp"]),
                    entities=[],
                )
            )
        scored.sort(key=lambda item: item.similarity_score, reverse=True)
        return scored[:top_k]
