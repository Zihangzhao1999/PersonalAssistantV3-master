from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_versioning_and_consistency.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import unittest
from datetime import timedelta

from common.bus import get_bus
from common.constants import CHANNEL_MEMORY_UPDATES, DATA_DIR
from common.models import (
    Embedding,
    Entity,
    GraphQuery,
    OrganizationalEvent,
    PerceivedObject,
    Relationship,
    Sentiment,
    StructuredQuery,
    VectorSearchQuery,
)
from common.test_support import reset_runtime_state
from common.utils import utc_now
from memory_layer.api.query_service import QueryService
from memory_layer.pipeline.coordinator import StorageCoordinator
from memory_layer.storage.document_store import DocumentStore
from memory_layer.storage.graph_store import GraphStore
from memory_layer.storage.vector_store import VectorStore


def build_perceived_object(
    *,
    perception_id: str,
    original_event_id: str,
    source_category: str = "project",
    timestamp=None,
    content_preview: str = "Project Orion rollout",
    ttl_days: int | None = None,
    entities: list[Entity] | None = None,
    relationships: list[Relationship] | None = None,
) -> PerceivedObject:
    timestamp = timestamp or utc_now()
    metadata = {}
    if ttl_days is not None:
        metadata["ttl_days"] = ttl_days
    event = OrganizationalEvent(
        event_id=original_event_id,
        event_type="UPDATED",
        source="test",
        source_category=source_category,
        actor="alice@example.com",
        participants=["bob@example.com"],
        content={"subject": content_preview, "body": content_preview},
        timestamp=timestamp,
        metadata=metadata,
    )
    return PerceivedObject(
        perception_id=perception_id,
        original_event_id=original_event_id,
        language="en",
        classification_tags=[source_category],
        entities=entities
        or [
            Entity(text="Acme", type="ORG", confidence=0.98),
            Entity(text="Bob", type="PERSON", confidence=0.91),
        ],
        sentiment=Sentiment(polarity=0.1, urgency=0.4, frustration=0.2, formality=0.7, confidence=0.9),
        relationships=relationships
        or [
            Relationship(
                from_entity="Acme",
                to_entity="Bob",
                relationship_type="assigned_to",
                confidence=0.88,
                evidence=content_preview,
            )
        ],
        embedding=Embedding(vector=[0.1, 0.3, 0.5], model="test", version="1", dimensions=3),
        confidence=0.95,
        processing_time_ms=5,
        timestamp=timestamp,
        content_preview=content_preview,
        source_event=event,
    )


def make_vector_store(path: Path) -> VectorStore:
    store = VectorStore(path=path)
    store._collection = None
    store.records = {}
    return store


class FlakyVectorStore(VectorStore):
    def __init__(self, path: Path):
        super().__init__(path=path)
        self._collection = None
        self.records = {}
        self.fail_next = True

    def apply_projection(self, record):
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("vector projection failed")
        return super().apply_projection(record)


class MemoryVersioningTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()

    def test_document_store_keeps_versions_and_as_of_snapshot(self):
        store = DocumentStore(db_path=DATA_DIR / "memory_versioning.db")
        first_time = utc_now() - timedelta(days=2)
        second_time = first_time + timedelta(days=1)

        first = build_perceived_object(
            perception_id="perc-v1",
            original_event_id="evt-shared",
            timestamp=first_time,
            content_preview="Project Orion initial plan",
        )
        second = build_perceived_object(
            perception_id="perc-v2",
            original_event_id="evt-shared",
            timestamp=second_time,
            content_preview="Project Orion revised plan",
            entities=[
                Entity(text="Acme", type="ORG", confidence=0.98),
                Entity(text="Carol", type="PERSON", confidence=0.92),
            ],
            relationships=[
                Relationship(
                    from_entity="Acme",
                    to_entity="Carol",
                    relationship_type="assigned_to",
                    confidence=0.9,
                    evidence="revised plan",
                )
            ],
        )

        first_record = store.add(first)
        second_record = store.add(second)

        self.assertEqual(first_record["version_number"], 1)
        self.assertEqual(second_record["version_number"], 2)

        current = store.structured_query(StructuredQuery(keywords=["Orion"]))
        self.assertEqual(current.total, 1)
        self.assertEqual(current.results[0]["perception_id"], "perc-v2")
        self.assertEqual(current.results[0]["version_number"], 2)
        self.assertTrue(current.results[0]["is_current"])

        history = store.structured_query(StructuredQuery(keywords=["Orion"], include_history=True))
        self.assertEqual(history.total, 2)

        snapshot = store.structured_query(
            StructuredQuery(
                keywords=["Orion"],
                as_of=first_time + timedelta(hours=12),
            )
        )
        self.assertEqual(snapshot.total, 1)
        self.assertEqual(snapshot.results[0]["perception_id"], "perc-v1")
        self.assertEqual(snapshot.results[0]["version_number"], 1)
        self.assertFalse(snapshot.results[0]["is_expired"])

    def test_structured_query_applies_default_ttl_and_override(self):
        store = DocumentStore(db_path=DATA_DIR / "memory_ttl.db")
        expired_network = build_perceived_object(
            perception_id="perc-network",
            original_event_id="evt-network",
            source_category="network",
            timestamp=utc_now() - timedelta(days=181),
            content_preview="Market trend report",
        )
        expired_override = build_perceived_object(
            perception_id="perc-doc-ttl",
            original_event_id="evt-doc-ttl",
            source_category="document",
            timestamp=utc_now() - timedelta(days=5),
            ttl_days=1,
            content_preview="Internal handbook",
        )

        store.add(expired_network)
        store.add(expired_override)

        default_visible = store.structured_query(StructuredQuery(include_history=True))
        self.assertEqual(default_visible.total, 0)

        expired_visible = store.structured_query(StructuredQuery(include_history=True, include_expired=True))
        self.assertEqual(expired_visible.total, 2)
        self.assertTrue(all(result["is_expired"] for result in expired_visible.results))

    def test_coordinator_reconciles_failed_vector_projection(self):
        document_store = DocumentStore(db_path=DATA_DIR / "memory_consistency.db")
        graph_store = GraphStore(
            path=DATA_DIR / "graph_consistency.json",
            projection_index_path=DATA_DIR / "graph_consistency_index.json",
        )
        vector_store = FlakyVectorStore(path=DATA_DIR / "vector_consistency.json")
        coordinator = StorageCoordinator(
            vector_store=vector_store,
            graph_store=graph_store,
            document_store=document_store,
        )

        perceived = build_perceived_object(
            perception_id="perc-consistency",
            original_event_id="evt-consistency",
            content_preview="Hiring plan for senior engineer",
        )
        coordinator.process_batch([perceived])

        pending = document_store.list_pending_writes()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["vector_status"], "failed")
        self.assertEqual(len(get_bus().channel_history(CHANNEL_MEMORY_UPDATES)), 0)

        repaired = coordinator.reconcile_pending_writes()
        self.assertEqual(len(repaired), 1)
        self.assertEqual(document_store.list_pending_writes(), [])
        self.assertEqual(len(get_bus().channel_history(CHANNEL_MEMORY_UPDATES)), 1)

        query_service = QueryService(
            vector_store=vector_store,
            graph_store=graph_store,
            document_store=document_store,
        )
        results = query_service.vector_search(VectorSearchQuery(query_vector=perceived.embedding.vector, top_k=3))
        self.assertGreaterEqual(len(results.results), 1)

    def test_graph_projection_replaces_old_current_version(self):
        document_store = DocumentStore(db_path=DATA_DIR / "memory_graph.db")
        graph_store = GraphStore(
            path=DATA_DIR / "graph_current.json",
            projection_index_path=DATA_DIR / "graph_current_index.json",
        )
        coordinator = StorageCoordinator(
            vector_store=make_vector_store(DATA_DIR / "vector_graph.json"),
            graph_store=graph_store,
            document_store=document_store,
        )

        first = build_perceived_object(
            perception_id="perc-graph-v1",
            original_event_id="evt-graph",
            timestamp=utc_now() - timedelta(days=1),
            content_preview="Acme assigns Bob",
            relationships=[
                Relationship(
                    from_entity="Acme",
                    to_entity="Bob",
                    relationship_type="assigned_to",
                    confidence=0.88,
                    evidence="Acme assigns Bob",
                )
            ],
        )
        second = build_perceived_object(
            perception_id="perc-graph-v2",
            original_event_id="evt-graph",
            timestamp=utc_now(),
            content_preview="Acme assigns Carol",
            entities=[
                Entity(text="Acme", type="ORG", confidence=0.98),
                Entity(text="Carol", type="PERSON", confidence=0.94),
            ],
            relationships=[
                Relationship(
                    from_entity="Acme",
                    to_entity="Carol",
                    relationship_type="assigned_to",
                    confidence=0.91,
                    evidence="Acme assigns Carol",
                )
            ],
        )

        coordinator.process_batch([first])
        coordinator.process_batch([second])

        response = graph_store.query_by_entity(GraphQuery(entity_text="Acme"))
        related_names = {node.entity_text for node in response.related_entities}
        self.assertIn("Carol", related_names)
        self.assertNotIn("Bob", related_names)


if __name__ == "__main__":
    unittest.main()
