from __future__ import annotations

import importlib.util
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common.config import AsanaSettings, GmailAutoTodoSettings

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "gmail_asana_live_smoke.py"
SPEC = importlib.util.spec_from_file_location("input_layer.scripts.gmail_asana_live_smoke", SCRIPT_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class RecordingWorker:
    last_kwargs: dict | None = None

    def __init__(self, **kwargs):
        RecordingWorker.last_kwargs = kwargs
        self.settings = kwargs["settings"]
        self.gmail_settings = SimpleNamespace(is_configured=True)
        self.asana_settings = kwargs.get("asana_settings", SimpleNamespace(is_configured=True))
        self.resolved_asana_project_name = kwargs.get("resolved_asana_project_name")
        self.gmail_connector = SimpleNamespace(fetch_records=lambda cursor=None: [])


class GmailAsanaLiveSmokeTests(unittest.TestCase):
    def test_build_worker_dry_run_injects_ephemeral_store(self):
        fake_settings = GmailAutoTodoSettings(
            enabled=False,
            interval_minutes=30,
            query="old-query",
            max_results=5,
            assignee=None,
            database_path="data/gmail_auto_todo.db",
            ignore_ttl_hours=24,
        )
        fake_asana_settings = AsanaSettings(
            access_token="token",
            project_gid="env-project",
            max_results=50,
            request_timeout_seconds=30,
        )
        with patch.object(MODULE, "load_gmail_auto_todo_settings", return_value=fake_settings), patch.object(
            MODULE, "load_gmail_auto_todo_asana_settings", return_value=fake_asana_settings
        ), patch.object(
            MODULE, "GmailAutoTodoWorker", RecordingWorker
        ):
            worker = MODULE.build_worker(
                query="in:inbox is:unread",
                max_results=20,
                live_write=False,
                asana_project_gid=None,
                asana_project_name=None,
            )

        self.assertIsInstance(worker, RecordingWorker)
        self.assertEqual(worker.settings.query, "in:inbox is:unread")
        self.assertEqual(worker.settings.max_results, 20)
        self.assertTrue(worker.settings.enabled)
        self.assertEqual(worker.asana_settings.project_gid, "env-project")
        self.assertIsInstance(RecordingWorker.last_kwargs["store"], MODULE._DryRunStore)

    def test_build_worker_allows_project_gid_override(self):
        fake_settings = GmailAutoTodoSettings(
            enabled=False,
            interval_minutes=30,
            query="old-query",
            max_results=5,
            assignee=None,
            database_path="data/gmail_auto_todo.db",
            ignore_ttl_hours=24,
        )
        fake_asana_settings = AsanaSettings(
            access_token="token",
            project_gid="env-project",
            max_results=50,
            request_timeout_seconds=30,
        )
        with patch.object(MODULE, "load_gmail_auto_todo_settings", return_value=fake_settings), patch.object(
            MODULE, "load_gmail_auto_todo_asana_settings", return_value=fake_asana_settings
        ), patch.object(
            MODULE, "GmailAutoTodoWorker", RecordingWorker
        ):
            worker = MODULE.build_worker(
                query="in:inbox is:unread",
                max_results=20,
                live_write=True,
                asana_project_gid="override-project",
                asana_project_name=None,
            )

        self.assertEqual(worker.asana_settings.project_gid, "override-project")
        self.assertNotIn("store", RecordingWorker.last_kwargs)

    def test_build_worker_prefers_gmail_auto_todo_project_override_over_default_asana_project(self):
        fake_settings = GmailAutoTodoSettings(
            enabled=False,
            interval_minutes=30,
            query="old-query",
            max_results=5,
            assignee=None,
            database_path="data/gmail_auto_todo.db",
            ignore_ttl_hours=24,
        )
        fake_asana_settings = AsanaSettings(
            access_token="token",
            project_gid="gmail-auto-todo-project",
            max_results=50,
            request_timeout_seconds=30,
        )
        with patch.object(MODULE, "load_gmail_auto_todo_settings", return_value=fake_settings), patch.object(
            MODULE, "load_gmail_auto_todo_asana_settings", return_value=fake_asana_settings
        ), patch.object(
            MODULE, "GmailAutoTodoWorker", RecordingWorker
        ):
            worker = MODULE.build_worker(
                query="in:inbox is:unread",
                max_results=20,
                live_write=False,
                asana_project_gid=None,
                asana_project_name=None,
            )

        self.assertEqual(worker.asana_settings.project_gid, "gmail-auto-todo-project")

    def test_build_worker_allows_project_name_override(self):
        fake_settings = GmailAutoTodoSettings(
            enabled=False,
            interval_minutes=30,
            query="old-query",
            max_results=5,
            assignee=None,
            database_path="data/gmail_auto_todo.db",
            ignore_ttl_hours=24,
        )
        fake_asana_settings = AsanaSettings(
            access_token="token",
            project_gid=None,
            max_results=50,
            request_timeout_seconds=30,
            project_name="env-project",
        )
        with patch.object(MODULE, "load_gmail_auto_todo_settings", return_value=fake_settings), patch.object(
            MODULE, "load_gmail_auto_todo_asana_settings", return_value=fake_asana_settings
        ), patch.object(
            MODULE, "GmailAutoTodoWorker", RecordingWorker
        ):
            worker = MODULE.build_worker(
                query="in:inbox is:unread",
                max_results=20,
                live_write=False,
                asana_project_gid=None,
                asana_project_name="Skylar Launch Plan",
            )

        self.assertEqual(worker.asana_settings.project_name, "Skylar Launch Plan")
        self.assertIsNone(worker.asana_settings.project_gid)

    def test_main_defaults_to_dry_run(self):
        fake_worker = SimpleNamespace(
            gmail_settings=SimpleNamespace(is_configured=True),
            asana_settings=SimpleNamespace(is_configured=True),
        )
        payload = {
            "mode": "dry-run",
            "target_asana_project_gid": "env-project",
            "fetched": 2,
            "created_candidate_count": 1,
            "ignored_count": 1,
            "candidates": [],
        }
        with patch.object(MODULE, "configure_utf8_io"), patch.object(MODULE, "load_standard_env_defaults"), patch.object(
            MODULE, "bootstrap_gmail_secrets"
        ), patch.object(
            MODULE, "build_worker", return_value=fake_worker
        ) as build_worker_mock, patch.object(
            MODULE, "run_dry_run", return_value=payload
        ) as dry_run_mock, patch.object(
            MODULE, "run_live_write"
        ) as live_run_mock, patch.object(
            MODULE, "print_result"
        ) as print_mock:
            exit_code = MODULE.main([])

        self.assertEqual(exit_code, 0)
        build_worker_mock.assert_called_once_with(
            query="in:inbox is:unread",
            max_results=20,
            live_write=False,
            asana_project_gid=None,
            asana_project_name=None,
        )
        dry_run_mock.assert_called_once_with(fake_worker)
        live_run_mock.assert_not_called()
        print_mock.assert_called_once_with(payload, json_output=False)

    def test_main_live_write_uses_live_path(self):
        fake_worker = SimpleNamespace(
            gmail_settings=SimpleNamespace(is_configured=True),
            asana_settings=SimpleNamespace(is_configured=True),
        )
        payload = {
            "mode": "live-write",
            "target_asana_project_gid": "override-project",
            "fetched": 3,
            "created": 1,
            "ignored": 1,
            "failed": 0,
            "skipped": 1,
        }
        with patch.object(MODULE, "configure_utf8_io"), patch.object(MODULE, "load_standard_env_defaults"), patch.object(
            MODULE, "bootstrap_gmail_secrets"
        ), patch.object(
            MODULE, "build_worker", return_value=fake_worker
        ) as build_worker_mock, patch.object(
            MODULE, "run_dry_run"
        ) as dry_run_mock, patch.object(
            MODULE, "run_live_write", return_value=payload
        ) as live_run_mock, patch.object(
            MODULE, "print_result"
        ):
            exit_code = MODULE.main(
                ["--live-write", "--query", "label:important", "--max-results", "8", "--asana-project-gid", "override-project"]
            )

        self.assertEqual(exit_code, 0)
        build_worker_mock.assert_called_once_with(
            query="label:important",
            max_results=8,
            live_write=True,
            asana_project_gid="override-project",
            asana_project_name=None,
        )
        dry_run_mock.assert_not_called()
        live_run_mock.assert_called_once_with(fake_worker)

    def test_main_supports_project_name_override(self):
        fake_worker = SimpleNamespace(
            gmail_settings=SimpleNamespace(is_configured=True),
            asana_settings=SimpleNamespace(is_configured=True),
        )
        payload = {
            "mode": "dry-run",
            "target_asana_project_gid": "resolved-project",
            "resolved_asana_project_name": "Skylar Launch Plan",
            "fetched": 2,
            "created_candidate_count": 1,
            "ignored_count": 1,
            "candidates": [],
        }
        with patch.object(MODULE, "configure_utf8_io"), patch.object(MODULE, "load_standard_env_defaults"), patch.object(
            MODULE, "bootstrap_gmail_secrets"
        ), patch.object(
            MODULE, "build_worker", return_value=fake_worker
        ) as build_worker_mock, patch.object(
            MODULE, "run_dry_run", return_value=payload
        ), patch.object(
            MODULE, "print_result"
        ):
            exit_code = MODULE.main(["--asana-project-name", "Skylar Launch Plan"])

        self.assertEqual(exit_code, 0)
        build_worker_mock.assert_called_once_with(
            query="in:inbox is:unread",
            max_results=20,
            live_write=False,
            asana_project_gid=None,
            asana_project_name="Skylar Launch Plan",
        )

    def test_main_json_output_is_parseable(self):
        fake_worker = SimpleNamespace(
            gmail_settings=SimpleNamespace(is_configured=True),
            asana_settings=SimpleNamespace(is_configured=True),
        )
        payload = {
            "mode": "dry-run",
            "query": "in:inbox is:unread",
            "max_results": 20,
            "target_asana_project_gid": "env-project",
            "resolved_asana_project_name": "Skylar Launch Plan",
            "fetched": 2,
            "created_candidate_count": 1,
            "ignored_count": 1,
            "candidates": [{"message_id": "msg-1", "classification": "important_meeting"}],
        }
        with patch.object(MODULE, "configure_utf8_io"), patch.object(MODULE, "load_standard_env_defaults"), patch.object(
            MODULE, "bootstrap_gmail_secrets"
        ), patch.object(
            MODULE, "build_worker", return_value=fake_worker
        ), patch.object(
            MODULE, "run_dry_run", return_value=payload
        ), patch(
            "sys.stdout", new_callable=io.StringIO
        ) as stdout:
            exit_code = MODULE.main(["--json"])

        self.assertEqual(exit_code, 0)
        parsed = json.loads(stdout.getvalue())
        self.assertEqual(parsed["mode"], "dry-run")
        self.assertEqual(parsed["fetched"], 2)
        self.assertEqual(parsed["target_asana_project_gid"], "env-project")
        self.assertEqual(parsed["resolved_asana_project_name"], "Skylar Launch Plan")


if __name__ == "__main__":
    unittest.main()
