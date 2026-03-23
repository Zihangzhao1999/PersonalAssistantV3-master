from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_vector_store.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import unittest
import importlib.util

from common.constants import DATA_DIR
from common.models import VectorSearchQuery
from common.test_support import reset_runtime_state
from memory_layer.api.query_service import QueryService
from memory_layer.storage.document_store import DocumentStore
from memory_layer.storage.graph_store import GraphStore
from memory_layer.storage.vector_store import VectorStore
from memory_layer.tests.helpers import aged_timestamp, build_perceived_object


class VectorStoreTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        self.document_store = DocumentStore(db_path=DATA_DIR / "memory_vector_doc.db")
        self.vector_store = VectorStore(path=DATA_DIR / "memory_vector_records.json")
        self.vector_store._collection = None
        self.vector_store.records = {}
        self.graph_store = GraphStore(
            path=DATA_DIR / "memory_vector_graph.json",
            projection_index_path=DATA_DIR / "memory_vector_graph_index.json",
        )

    def test_similarity_search_indexes_only_current_version(self):
        first = build_perceived_object(
            perception_id="vec-v1",
            original_event_id="evt-vector",
            timestamp=aged_timestamp(2),
            content_preview="Product roadmap v1",
        )
        second = build_perceived_object(
            perception_id="vec-v2",
            original_event_id="evt-vector",
            timestamp=aged_timestamp(1),
            content_preview="Product roadmap v2",
        )

        first_record = self.document_store.add(first)
        second_record = self.document_store.add(second)
        self.vector_store.apply_projection(first_record)
        self.vector_store.apply_projection(second_record)

        query_service = QueryService(
            vector_store=self.vector_store,
            graph_store=self.graph_store,
            document_store=self.document_store,
        )
        response = query_service.vector_search(VectorSearchQuery(query_vector=second.embedding.vector, top_k=5))
        self.assertGreaterEqual(len(response.results), 1)
        self.assertEqual(response.results[0].perception_id, "vec-v2")
        self.assertNotIn("vec-v1", [result.perception_id for result in response.results])

    def test_chromadb_backend_initializes_live_collection_when_available(self):
        if importlib.util.find_spec("chromadb") is None:
            self.skipTest("chromadb is not installed in this environment")
        chroma_store = VectorStore(path=DATA_DIR / "memory_vector_chroma")
        self.assertEqual(chroma_store.backend, "chromadb")
        self.assertIsNotNone(chroma_store._collection)
        self.assertIsNone(chroma_store.initialization_error)

    def test_similarity_search_returns_current_projection_with_chromadb_backend(self):
        if importlib.util.find_spec("chromadb") is None:
            self.skipTest("chromadb is not installed in this environment")
        chroma_store = VectorStore(path=DATA_DIR / "memory_vector_chroma")
        self.assertEqual(chroma_store.backend, "chromadb")

        first = build_perceived_object(
            perception_id="vec-chroma-v1",
            original_event_id="evt-chroma",
            timestamp=aged_timestamp(2),
            content_preview="Alpha launch prep v1",
        )
        second = build_perceived_object(
            perception_id="vec-chroma-v2",
            original_event_id="evt-chroma",
            timestamp=aged_timestamp(1),
            content_preview="Alpha launch prep v2",
        )

        first_record = self.document_store.add(first)
        second_record = self.document_store.add(second)
        chroma_store.apply_projection(first_record)
        chroma_store.apply_projection(second_record)

        query_service = QueryService(
            vector_store=chroma_store,
            graph_store=self.graph_store,
            document_store=self.document_store,
        )
        response = query_service.vector_search(VectorSearchQuery(query_vector=second.embedding.vector, top_k=5))
        self.assertGreaterEqual(len(response.results), 1)
        self.assertEqual(response.results[0].perception_id, "vec-chroma-v2")
        self.assertNotIn("vec-chroma-v1", [result.perception_id for result in response.results])


if __name__ == "__main__":
    unittest.main()
