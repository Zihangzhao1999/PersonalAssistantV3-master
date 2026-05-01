from __future__ import annotations

import importlib.util
import json
import shutil
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib import request
from uuid import uuid4

if __package__ in {None, ""}:
    bootstrap_path = next(
        (
            candidate / "repo_bootstrap.py"
            for candidate in Path(__file__).resolve().parents
            if (candidate / "repo_bootstrap.py").exists()
        ),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_desktop_setup_api.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.desktop_setup import DesktopSetupStore
from common.test_support import reset_runtime_state
from output_layer.backend.server import create_fastapi_app, create_handler
from output_layer.backend.service import OutputCollectorService
from output_layer.backend.store import OutputStore


class DesktopSetupApiTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        root = Path(__file__).resolve().parents[2] / ".tmp-desktop-setup-api-tests"
        root.mkdir(parents=True, exist_ok=True)
        self.runtime_dir = root / uuid4().hex
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self.runtime_dir, ignore_errors=True))

    def _collector(self) -> OutputCollectorService:
        store = OutputStore(base_dir=self.runtime_dir / "output")
        store.desktop_setup = DesktopSetupStore(self.runtime_dir / "secrets")
        collector = OutputCollectorService(store=store)
        collector.refresh_for_request = Mock(return_value={})
        return collector

    def test_fallback_desktop_setup_config_save_does_not_refresh_outputs(self):
        collector = self._collector()
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            api_request = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/desktop-setup/config",
                data=json.dumps({"GMAIL_QUERY": "in:inbox category:primary newer_than:7d"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(api_request, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()

        self.assertIn("fields", payload)
        collector.refresh_for_request.assert_not_called()

    def test_fastapi_desktop_setup_config_save_does_not_refresh_outputs(self):
        collector = self._collector()
        collector.start_background = Mock()
        collector.stop_background = Mock()
        app = create_fastapi_app(collector)
        self.assertIsNotNone(app)

        route = next(route for route in app.routes if getattr(route, "path", None) == "/api/desktop-setup/config")
        with patch.dict("os.environ", {}, clear=True):
            payload = route.endpoint({"GMAIL_QUERY": "in:inbox category:primary newer_than:7d"})

        self.assertIn("fields", payload)
        collector.refresh_for_request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
