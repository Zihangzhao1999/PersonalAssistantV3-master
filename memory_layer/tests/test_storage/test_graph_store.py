from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_graph_store.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import unittest

import networkx as nx

from common.constants import DATA_DIR
from common.models import Entity, GraphQuery, Relationship
from common.test_support import reset_runtime_state
from memory_layer.storage.document_store import DocumentStore
from memory_layer.storage.graph_store import GraphStore
from memory_layer.tests.helpers import aged_timestamp, build_perceived_object


class GraphStoreTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        self.document_store = DocumentStore(db_path=DATA_DIR / "memory_graph_doc.db")
        self.graph_store = GraphStore(
            path=DATA_DIR / "memory_graph_store.json",
            projection_index_path=DATA_DIR / "memory_graph_projection_index.json",
        )

    def test_uses_networkx_and_replaces_old_projection(self):   #测试graph_store的基础功能，是否使用networkx，以及是否正确替换旧的projection
        self.assertIsInstance(self.graph_store.graph, nx.MultiDiGraph)

        first = build_perceived_object(
            perception_id="graph-v1",
            original_event_id="evt-graph",
            timestamp=aged_timestamp(2),
            content_preview="Acme assigns Bob",
        )
        second = build_perceived_object(
            perception_id="graph-v2",
            original_event_id="evt-graph",
            timestamp=aged_timestamp(1),
            content_preview="Acme assigns Carol",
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
                    evidence="updated assignment",
                )
            ],
        )

        self.graph_store.apply_projection(self.document_store.add(first))
        self.graph_store.apply_projection(self.document_store.add(second))

        response = self.graph_store.query_by_entity(GraphQuery(entity_text="Acme"))
        related = {node.entity_text for node in response.related_entities}
        self.assertIn("Carol", related)
        self.assertNotIn("Bob", related)


if __name__ == "__main__":
    unittest.main()
