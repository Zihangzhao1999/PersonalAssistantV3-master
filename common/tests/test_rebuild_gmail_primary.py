from __future__ import annotations

import importlib.util
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_rebuild_gmail_primary.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from reasoning_layer.automation.gmail_auto_todo_store import GmailAutoTodoStore

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "rebuild_gmail_primary.py"
SPEC = importlib.util.spec_from_file_location("scripts.rebuild_gmail_primary", SCRIPT_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class FakePrimaryProvider:
    def __init__(self, primary_by_message_id: dict[str, bool]):
        self.primary_by_message_id = primary_by_message_id

    def is_message_primary(self, gmail_message_id: str) -> bool:
        return self.primary_by_message_id[gmail_message_id]


class RebuildGmailPrimaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime_dir = Path(__file__).resolve().parents[2] / ".tmp-gmail-primary-rebuild-tests" / uuid4().hex
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self.runtime_dir, ignore_errors=True))

    def test_validate_primary_queries_requires_category_primary(self):
        with patch.object(
            MODULE,
            "load_gmail_settings",
            return_value=SimpleNamespace(query="in:inbox"),
        ), patch.object(
            MODULE,
            "load_gmail_auto_todo_settings",
            return_value=SimpleNamespace(query="in:inbox category:primary is:unread"),
        ):
            with self.assertRaises(RuntimeError):
                MODULE.validate_primary_queries()

    def test_prune_non_primary_auto_todo_records_deletes_only_non_primary_messages(self):
        settings = SimpleNamespace(
            database_path=str(self.runtime_dir / "gmail_auto_todo.db"),
            ignore_ttl_hours=24,
        )
        store = GmailAutoTodoStore(settings.database_path, ignore_ttl_hours=settings.ignore_ttl_hours)
        store.record_created("msg-primary", "thread-1", "important_meeting", "asana-1")
        store.record_created("msg-promo", "thread-2", "important_meeting", "asana-2")
        store.record_ignored("msg-ignored", "thread-3", "ignore", "promotional")

        with patch.object(MODULE, "load_gmail_auto_todo_settings", return_value=settings):
            summary = MODULE.prune_non_primary_auto_todo_records(
                provider=FakePrimaryProvider(
                    {
                        "msg-primary": True,
                        "msg-promo": False,
                        "msg-ignored": False,
                    }
                )
            )

        remaining_ids = {record["gmail_message_id"] for record in store.list_records()}
        self.assertEqual(summary["deleted_records"], 2)
        self.assertEqual(remaining_ids, {"msg-primary"})


if __name__ == "__main__":
    unittest.main()
