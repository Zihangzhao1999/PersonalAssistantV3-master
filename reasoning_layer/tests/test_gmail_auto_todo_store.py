from __future__ import annotations

import importlib.util
import shutil
import sqlite3
import unittest
from pathlib import Path
from uuid import uuid4

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_gmail_auto_todo_store.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from reasoning_layer.automation.gmail_auto_todo_store import GmailAutoTodoStore, LEGACY_TARGET_PROJECT_GID


class GmailAutoTodoStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_parent = Path(__file__).resolve().parents[2] / ".tmp-gmail-auto-todo-store-tests"
        temp_parent.mkdir(parents=True, exist_ok=True)
        self.runtime_dir = temp_parent / f"gmail-auto-todo-store-{uuid4().hex}"
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.database_path = self.runtime_dir / "gmail_auto_todo.db"
        self.addCleanup(lambda: shutil.rmtree(self.runtime_dir, ignore_errors=True))

    def test_migrates_legacy_single_project_schema_without_blocking_new_project(self):
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                CREATE TABLE gmail_auto_todo_state (
                    gmail_message_id TEXT PRIMARY KEY,
                    gmail_thread_id TEXT,
                    classification TEXT,
                    decision_status TEXT,
                    asana_task_gid TEXT,
                    processed_at TEXT,
                    ignore_until TEXT,
                    error_message TEXT
                )
                """
            )
            connection.execute(
                """
                INSERT INTO gmail_auto_todo_state (
                    gmail_message_id, gmail_thread_id, classification, decision_status,
                    asana_task_gid, processed_at, ignore_until, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "msg-legacy",
                    "thread-1",
                    "important_meeting",
                    "created",
                    "asana-legacy",
                    "2026-04-09T00:00:00+00:00",
                    None,
                    None,
                ),
            )
            connection.commit()

        store = GmailAutoTodoStore(self.database_path, ignore_ttl_hours=24)

        legacy_record = store.get_record("msg-legacy", target_project_gid=LEGACY_TARGET_PROJECT_GID)
        current_project_record = store.get_record("msg-legacy", target_project_gid="project-new")

        self.assertEqual(legacy_record["asana_task_gid"], "asana-legacy")
        self.assertIsNone(current_project_record)
        self.assertFalse(store.should_skip("msg-legacy", target_project_gid="project-new"))

    def test_records_are_scoped_per_project_gid(self):
        store = GmailAutoTodoStore(self.database_path, ignore_ttl_hours=24)
        store.record_created(
            "msg-shared",
            "thread-1",
            "important_meeting",
            "asana-old",
            target_project_gid="project-old",
            target_project_name_snapshot="Old Project",
        )
        store.record_created(
            "msg-shared",
            "thread-1",
            "important_meeting",
            "asana-new",
            target_project_gid="project-new",
            target_project_name_snapshot="New Project",
        )

        old_record = store.get_record("msg-shared", target_project_gid="project-old")
        new_record = store.get_record("msg-shared", target_project_gid="project-new")
        created_for_new_project = store.list_created_records(target_project_gid="project-new")

        self.assertEqual(old_record["asana_task_gid"], "asana-old")
        self.assertEqual(new_record["asana_task_gid"], "asana-new")
        self.assertEqual(new_record["target_project_name_snapshot"], "New Project")
        self.assertEqual([record["asana_task_gid"] for record in created_for_new_project], ["asana-new"])


if __name__ == "__main__":
    unittest.main()
