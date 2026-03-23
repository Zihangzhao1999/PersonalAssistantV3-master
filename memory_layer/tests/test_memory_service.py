from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_memory_service.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import unittest

from common.bus import get_bus
from common.models import GraphQuery, OrganizationalEvent, StructuredQuery, VectorSearchQuery
from common.test_support import reset_runtime_state
from memory_layer.api.query_service import QueryService
from memory_layer.service import MemoryWriterService
from perception_layer.pipeline.processor import PerceptionProcessor


class MemoryServiceTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        self.processor = PerceptionProcessor()

    def test_memory_storage_and_queries(self):
        event = OrganizationalEvent(
            "evt1",
            "EMAIL_RECEIVED",
            "gmail",
            "email",
            "alice@example.com",
            ["bob@example.com"],
            {"subject": "PROJ-123 delay", "body": "Please review the PROJ-123 issue by 2026-03-25"},
            metadata={},
        )
        perceived = self.processor.process(event)
        get_bus().append("stream:perceived_objects", perceived.to_dict())

        writer = MemoryWriterService()
        stored = writer.process_available()
        self.assertEqual(len(stored), 1)
        self.assertTrue(get_bus().channel_history("memory:updates"))

        query_service = QueryService()
        structured = query_service.structured_query(StructuredQuery(keywords=["PROJ-123"], limit=10))
        self.assertGreaterEqual(structured.total, 1)

        vector = query_service.vector_search(VectorSearchQuery(query_vector=perceived.embedding.vector, top_k=5))
        self.assertGreaterEqual(len(vector.results), 1)

        graph = query_service.graph_query(GraphQuery(entity_text="PROJ-123"))
        self.assertIsNotNone(graph.center_entity)


if __name__ == "__main__":
    unittest.main()
