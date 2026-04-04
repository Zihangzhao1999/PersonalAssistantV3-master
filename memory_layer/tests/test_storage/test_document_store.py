from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_document_store.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import unittest
import sqlite3
from unittest.mock import MagicMock, patch

from common.constants import DATA_DIR
from common.models import StructuredQuery
from common.test_support import reset_runtime_state
from memory_layer.storage.document_store import DocumentStore
from memory_layer.tests.helpers import aged_timestamp, build_perceived_object


class DocumentStoreTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        self.store = DocumentStore(db_path=DATA_DIR / "memory_doc_store.db")

    def test_preserves_history_and_current_version(self):   #测试DocumentStore是否正确地保留了历史版本和当前版本的感知对象
        first = build_perceived_object(
            perception_id="doc-v1",
            original_event_id="evt-doc",
            timestamp=aged_timestamp(2),
            content_preview="Quarterly strategy v1",
        )
        second = build_perceived_object(
            perception_id="doc-v2",
            original_event_id="evt-doc",
            timestamp=aged_timestamp(1),
            content_preview="Quarterly strategy v2",
        )

        self.store.add(first)
        self.store.add(second)

        current = self.store.structured_query(StructuredQuery(keywords=["strategy"], limit=10))     #支持结构化查询    
        self.assertEqual(current.total, 1)
        self.assertEqual(current.results[0]["perception_id"], "doc-v2")
        self.assertEqual(current.results[0]["version_number"], 2)

        history = self.store.structured_query(StructuredQuery(keywords=["strategy"], include_history=True, limit=10))
        self.assertEqual(history.total, 2)

    def test_honors_expiry_defaults_and_overrides(self):
        self.store.add(
            build_perceived_object(
                perception_id="net-expired",
                original_event_id="evt-network",
                source_category="network",
                timestamp=aged_timestamp(181),
                content_preview="Network bulletin",
            )
        )
        self.store.add(
            build_perceived_object(
                perception_id="doc-expired",
                original_event_id="evt-document",
                source_category="document",
                timestamp=aged_timestamp(5),
                ttl_days=1,
                content_preview="Temporary document",
            )
        )

        visible = self.store.structured_query(StructuredQuery(include_history=True, include_expired=False, limit=10))
        self.assertEqual(visible.total, 0)

        expired = self.store.structured_query(StructuredQuery(include_history=True, include_expired=True, limit=10))
        self.assertEqual(expired.total, 2)
        self.assertTrue(all(result["is_expired"] for result in expired.results))

    def test_add_treats_duplicate_perception_id_integrity_error_as_existing_record(self):
        sample = build_perceived_object(
            perception_id="dup-perc",
            original_event_id="evt-dup",
            content_preview="Duplicate perception record",
        )
        cursor = MagicMock()
        cursor.fetchone.side_effect = [None, None]

        def execute_side_effect(query, params=()):
            if "INSERT INTO perceived_object_versions" in query:
                raise sqlite3.IntegrityError("UNIQUE constraint failed: perceived_object_versions.perception_id")
            return None

        cursor.execute.side_effect = execute_side_effect
        connection = MagicMock()
        connection.cursor.return_value = cursor
        record = {"perception_id": "dup-perc", "original_event_id": "evt-dup", "version_number": 1}
        write_log = {"write_id": "write-existing"}

        with patch.object(self.store, "_connect", return_value=connection), patch.object(
            self.store, "get_by_perception_id", return_value=record.copy()
        ), patch.object(
            self.store, "get_latest_write_log_for_perception", return_value=write_log
        ):
            result = self.store.add(sample)

        self.assertTrue(result["already_exists"])
        self.assertEqual(result["write_id"], "write-existing")
        connection.commit.assert_not_called()

    def test_purge_source_removes_only_selected_source_records(self):
        gmail_object = build_perceived_object(
            perception_id="gmail-1",
            original_event_id="evt-gmail-1",
            source_category="email",
            content_preview="Promotional email snapshot",
        )
        gmail_object.source_event.source = "gmail"
        rss_object = build_perceived_object(
            perception_id="rss-1",
            original_event_id="evt-rss-1",
            source_category="network",
            content_preview="RSS article snapshot",
        )
        rss_object.source_event.source = "rss"

        self.store.add(gmail_object)
        self.store.add(rss_object)

        summary = self.store.purge_source("gmail")

        self.assertEqual(summary["perception_ids"], ["gmail-1"])
        self.assertEqual(summary["original_event_ids"], ["evt-gmail-1"])
        self.assertEqual(self.store.get_by_perception_id("gmail-1"), None)
        self.assertIsNotNone(self.store.get_by_perception_id("rss-1"))


if __name__ == "__main__":
    unittest.main()
