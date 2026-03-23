from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_routes.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import unittest

from common.constants import DATA_DIR
from common.models import StructuredQuery
from common.test_support import reset_runtime_state
from memory_layer.api.query_service import QueryService
from memory_layer.api.routes import create_fastapi_app
from memory_layer.pipeline.coordinator import StorageCoordinator
from memory_layer.storage.document_store import DocumentStore
from memory_layer.storage.graph_store import GraphStore
from memory_layer.storage.vector_store import VectorStore
from memory_layer.tests.helpers import build_perceived_object


class MemoryAPITests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        self.document_store = DocumentStore(db_path=DATA_DIR / "memory_api_doc.db")
        self.vector_store = VectorStore(path=DATA_DIR / "memory_api_vector.json")
        self.vector_store._collection = None
        self.vector_store.records = {}
        self.graph_store = GraphStore(
            path=DATA_DIR / "memory_api_graph.json",
            projection_index_path=DATA_DIR / "memory_api_graph_index.json",
        )
        self.coordinator = StorageCoordinator(
            vector_store=self.vector_store,
            graph_store=self.graph_store,
            document_store=self.document_store,
        )

    def test_fastapi_routes_remain_compatible(self):    #测试FastAPI路由是否保持兼容性，即是否正确地创建了FastAPI应用，并且包含预期的路由和功能
        app = create_fastapi_app(
            QueryService(
                vector_store=self.vector_store,
                graph_store=self.graph_store,
                document_store=self.document_store,
            )
        )
        self.assertIsNotNone(app)

        sample = build_perceived_object(perception_id="api-perc", original_event_id="evt-api", content_preview="Strategic ORION memo")
        self.coordinator.process_batch([sample])

        routes = {getattr(route, "path", ""): route.endpoint for route in app.router.routes if hasattr(route, "endpoint")}
        self.assertIn("/health", routes)
        self.assertIn("/search/structured", routes)

        health_payload = routes["/health"]()
        self.assertEqual(health_payload["status"], "ok")

        structured_payload = routes["/search/structured"](StructuredQuery(keywords=["ORION"]).to_dict())
        self.assertGreaterEqual(structured_payload["total"], 1)
        self.assertEqual(structured_payload["results"][0]["perception_id"], "api-perc")


if __name__ == "__main__":
    unittest.main()
