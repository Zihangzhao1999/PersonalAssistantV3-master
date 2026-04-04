from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_main_runtime.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import io
import json
import shutil
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from common.constants import DATA_DIR
from common.config import GmailSettings
from common.models import OrganizationalEvent
from common.test_support import reset_runtime_state
from input_layer import main as input_main


class FakeInputService:
    def __init__(self, events: list[OrganizationalEvent], connector_runs: list[dict[str, object]], errors: list[dict[str, str]] | None = None):
        self._events = list(events)
        self.last_connector_runs = list(connector_runs)
        self.last_errors = list(errors or [])
        self.sync_calls = 0

    def sync_once(self) -> list[OrganizationalEvent]:
        self.sync_calls += 1
        return list(self._events)


class InputMainRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_runtime_state()
        self._log_roots: list[Path] = []

    def tearDown(self) -> None:
        for log_root in self._log_roots:
            shutil.rmtree(log_root, ignore_errors=True)

    def _prepare_log_dir(self, name: str) -> Path:
        path = DATA_DIR / name
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)
        self._log_roots.append(path)
        return path

    def _build_event(self) -> OrganizationalEvent:
        return OrganizationalEvent(
            event_id="evt_001",
            event_type="EMAIL_RECEIVED",
            source="gmail",
            source_category="email",
            actor="ceo@example.com",
            participants=["ops@example.com"],
            content={"subject": "Budget update", "body": "Please review the new budget."},
            timestamp=datetime(2026, 3, 23, 10, 0, tzinfo=timezone.utc),
            metadata={"message_id": "gmail-001"},
        )

    def test_run_sync_cycle_writes_json_lines_to_stdout_and_log_files(self):
        service = FakeInputService(
            events=[self._build_event()],
            connector_runs=[{"connector": "gmail", "status": "published", "fetched_count": 1, "filtered_count": 1, "published_count": 1, "error": None}],
        )

        temp_path = self._prepare_log_dir("input_main_runtime_cycle")
        with patch.object(input_main, "LOG_DIR", temp_path), patch.object(
            input_main, "EVENTS_LOG_PATH", temp_path / "input_layer.events.jsonl"
        ), patch.object(input_main, "RUNTIME_LOG_PATH", temp_path / "input_layer.log"), patch(
            "sys.stdout", new_callable=io.StringIO
        ) as stdout:
            published_count = input_main._run_sync_cycle(service, cycle_number=1)

        self.assertEqual(published_count, 1)
        output = stdout.getvalue()
        self.assertIn('"event_id": "evt_001"', output)
        self.assertIn("gmail: published (fetched=1, filtered=1, published=1)", output)
        self.assertIn("Input layer published 1 events", output)

        event_lines = (temp_path / "input_layer.events.jsonl").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(event_lines), 1)
        payload = json.loads(event_lines[0])
        self.assertEqual(payload["event_id"], "evt_001")
        self.assertEqual(payload["source"], "gmail")

        runtime_log = (temp_path / "input_layer.log").read_text(encoding="utf-8")
        self.assertIn("input_layer cycle=1 started_at=", runtime_log)
        self.assertIn("gmail: published (fetched=1, filtered=1, published=1)", runtime_log)

    def test_main_oneshot_runs_once_without_sleeping(self):
        service = FakeInputService(
            events=[],
            connector_runs=[{"connector": "rss", "status": "no_new_data", "fetched_count": 0, "filtered_count": 0, "published_count": 0, "error": None}],
        )

        temp_path = self._prepare_log_dir("input_main_runtime_oneshot")
        with patch.object(input_main, "LOG_DIR", temp_path), patch.object(
            input_main, "EVENTS_LOG_PATH", temp_path / "input_layer.events.jsonl"
        ), patch.object(input_main, "RUNTIME_LOG_PATH", temp_path / "input_layer.log"), patch(
            "input_layer.main.load_standard_env_defaults"
        ), patch(
            "input_layer.main._warn_if_conda_python_is_not_active"
        ), patch(
            "input_layer.main.get_input_layer_config",
            return_value=SimpleNamespace(settings=SimpleNamespace(sync_interval_seconds=9)),
        ), patch(
            "input_layer.main.build_default_service",
            return_value=service,
        ), patch(
            "input_layer.main.time.sleep"
        ) as sleep_mock, patch(
            "sys.stdout", new_callable=io.StringIO
        ) as stdout:
            input_main.main(["--oneshot"])

        self.assertEqual(service.sync_calls, 1)
        sleep_mock.assert_not_called()
        self.assertIn("Input layer published 0 events", stdout.getvalue())

    def test_main_defaults_to_loop_and_sleeps_between_cycles(self):
        service = FakeInputService(
            events=[],
            connector_runs=[{"connector": "gmail", "status": "duplicates_only", "fetched_count": 1, "filtered_count": 1, "published_count": 0, "error": None}],
        )

        temp_path = self._prepare_log_dir("input_main_runtime_loop")
        with patch.object(input_main, "LOG_DIR", temp_path), patch.object(
            input_main, "EVENTS_LOG_PATH", temp_path / "input_layer.events.jsonl"
        ), patch.object(input_main, "RUNTIME_LOG_PATH", temp_path / "input_layer.log"), patch(
            "input_layer.main.load_standard_env_defaults"
        ), patch(
            "input_layer.main._warn_if_conda_python_is_not_active"
        ), patch(
            "input_layer.main.get_input_layer_config",
            return_value=SimpleNamespace(settings=SimpleNamespace(sync_interval_seconds=7)),
        ), patch(
            "input_layer.main.build_default_service",
            return_value=service,
        ), patch(
            "input_layer.main.time.sleep",
            side_effect=KeyboardInterrupt,
        ) as sleep_mock, patch(
            "sys.stdout", new_callable=io.StringIO
        ) as stdout:
            input_main.main([])

        self.assertEqual(service.sync_calls, 1)
        sleep_mock.assert_called_once_with(7)
        self.assertIn("input_layer sleeping seconds=7", stdout.getvalue())

    def test_main_logs_effective_gmail_query_once_at_startup(self):
        service = FakeInputService(
            events=[],
            connector_runs=[{"connector": "gmail", "status": "no_new_data", "fetched_count": 0, "filtered_count": 0, "published_count": 0, "error": None}],
        )

        with patch("input_layer.main.load_standard_env_defaults"), patch(
            "input_layer.main._warn_if_conda_python_is_not_active"
        ), patch(
            "input_layer.main.load_gmail_settings",
            return_value=GmailSettings(
                client_secret_file="client.json",
                token_file="token.json",
                query="in:inbox category:primary",
                max_results=20,
            ),
        ), patch(
            "input_layer.main.get_input_layer_config",
            return_value=SimpleNamespace(settings=SimpleNamespace(sync_interval_seconds=9)),
        ), patch(
            "input_layer.main.build_default_service",
            return_value=service,
        ), patch(
            "input_layer.main._append_event_log"
        ), patch(
            "input_layer.main._append_runtime_log"
        ) as append_runtime_log, patch(
            "sys.stdout", new_callable=io.StringIO
        ) as stdout:
            input_main.main(["--oneshot"])

        output = stdout.getvalue()
        self.assertIn("input_layer gmail_query='in:inbox category:primary' max_results=20", output)
        append_runtime_log.assert_any_call("input_layer gmail_query='in:inbox category:primary' max_results=20")


if __name__ == "__main__":
    unittest.main()
