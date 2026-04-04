from __future__ import annotations

import importlib.util
import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "main_gmail_asana.py"
SPEC = importlib.util.spec_from_file_location("reasoning_layer.main_gmail_asana", SCRIPT_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class RecordingWorker:
    def __init__(self, settings):
        self.settings = settings
        self.asana_settings = SimpleNamespace(project_gid="override-project")
        self.resolved_asana_project_name = "Skylar Launch Plan"

    def run_forever(self):
        return None


class MainGmailAsanaTests(unittest.TestCase):
    def test_main_logs_target_project_gid(self):
        settings = SimpleNamespace(enabled=True, interval_minutes=30, query="in:inbox is:unread")
        with patch.object(MODULE, "load_standard_env_defaults"), patch.object(
            MODULE, "load_gmail_auto_todo_settings", return_value=settings
        ), patch.object(
            MODULE, "GmailAutoTodoWorker", RecordingWorker
        ), patch(
            "sys.stdout", new_callable=io.StringIO
        ) as stdout:
            MODULE.main()

        output = stdout.getvalue()
        self.assertIn("target_project_gid='override-project'", output)
        self.assertIn("resolved_from_name='Skylar Launch Plan'", output)

    def test_main_returns_early_when_disabled(self):
        settings = SimpleNamespace(enabled=False, interval_minutes=30, query="in:inbox is:unread")
        with patch.object(MODULE, "load_standard_env_defaults"), patch.object(
            MODULE, "load_gmail_auto_todo_settings", return_value=settings
        ), patch.object(
            MODULE, "GmailAutoTodoWorker"
        ) as worker_mock, patch(
            "sys.stdout", new_callable=io.StringIO
        ) as stdout:
            MODULE.main()

        worker_mock.assert_not_called()
        self.assertIn("disabled", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
