from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_perception_service.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import unittest

from common.models import OrganizationalEvent
from common.test_support import reset_runtime_state
from perception_layer.pipeline.processor import PerceptionProcessor


class PerceptionServiceTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        self.processor = PerceptionProcessor()

    def test_processes_all_source_categories(self):
        events = [
            OrganizationalEvent("evt1", "EMAIL_RECEIVED", "gmail", "email", "alice@example.com", ["bob@example.com"], {"subject": "PROJ-1 update", "body": "Please review by 2026-03-25"}, metadata={}),
            OrganizationalEvent("evt2", "TASK_UPDATED", "asana", "project", "bob@example.com", [], {"task_name": "Review roadmap", "project": "PROJ-2"}, metadata={}),
            OrganizationalEvent("evt3", "DOCUMENT_CREATED", "local_docs", "document", "writer@example.com", [], {"file_name": "report.txt", "body": "Research report for Acme"}, metadata={}),
            OrganizationalEvent("evt4", "NEWS_MENTIONED", "rss", "network", "research-feed", [], {"subject": "Market trend", "body": "Customer risk is increasing"}, metadata={}),
            OrganizationalEvent("evt5", "CLIENT_INTERACTION", "hubspot", "crm", "sam@example.com", ["carol@example.com"], {"company": "Acme Corp", "body": "Customer complaint about renewal risk"}, metadata={}),
        ]
        outputs = [self.processor.process(event) for event in events]
        self.assertEqual(len(outputs), 5)
        for output, category in zip(outputs, ["email", "project", "document", "network", "crm"]):
            self.assertIn(category, output.classification_tags)
            self.assertIsNotNone(output.sentiment)
            self.assertEqual(output.embedding.dimensions, 384)
            self.assertTrue(output.entities)


if __name__ == "__main__":
    unittest.main()
