from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_sync_manager.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import os
import unittest

from common.test_support import reset_runtime_state
from input_layer.main import build_default_service
from input_layer.connectors.rss import RSSURLProvider
from input_layer.sync_engine.sync_manager import SyncManager


class SyncManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_runtime_state()
        self._original_env = {
            "RSS_FEED_URLS": os.getenv("RSS_FEED_URLS"),
            "RSS_REQUEST_TIMEOUT_SECONDS": os.getenv("RSS_REQUEST_TIMEOUT_SECONDS"),
            "REDIS_URL": os.getenv("REDIS_URL"),
            "PREFER_REDIS": os.getenv("PREFER_REDIS"),
            "INPUT_REDIS_URL": os.getenv("INPUT_REDIS_URL"),
            "OUTPUT_REDIS_URL": os.getenv("OUTPUT_REDIS_URL"),
            "MEMORY_API_URL": os.getenv("MEMORY_API_URL"),
            "ENABLE_QWEN": os.getenv("ENABLE_QWEN"),
            "DASHSCOPE_MODEL": os.getenv("DASHSCOPE_MODEL"),
        }

    def tearDown(self) -> None:
        for key, value in self._original_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_reset_integrations_only_clears_selected_sync_state(self):
        manager = SyncManager()
        manager.state_store.update("gmail", cursor="gmail-1", last_sync_time="2026-03-20T08:00:00+00:00")
        manager.state_store.update("asana", cursor="task-1", last_sync_time="2026-03-20T09:00:00+00:00")
        manager.state_store.update("google_drive", cursor="file-1", last_sync_time="2026-03-20T10:00:00+00:00")

        manager.reset_integrations(["gmail", "asana"])

        self.assertIsNone(manager.state_store.get("gmail"))
        self.assertIsNone(manager.state_store.get("asana"))
        self.assertIsNotNone(manager.state_store.get("google_drive"))

    def test_build_default_service_uses_configured_rss_feeds(self):
        os.environ["RSS_FEED_URLS"] = "https://example.com/rss.xml, https://example.org/feed.xml"
        os.environ["RSS_REQUEST_TIMEOUT_SECONDS"] = "12"

        service = build_default_service()

        rss_connector = next(connector for connector in service.connectors if connector.name == "rss")
        self.assertIsInstance(rss_connector.feed_provider, RSSURLProvider)
        self.assertEqual(rss_connector.config["feed_urls"], ["https://example.com/rss.xml", "https://example.org/feed.xml"])
        self.assertEqual(rss_connector.feed_provider.timeout_seconds, 12)


if __name__ == "__main__":
    unittest.main()
