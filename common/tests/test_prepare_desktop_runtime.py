from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.prepare_desktop_runtime import (
    chocolatey_tools_redis_server,
    is_chocolatey_bin_shim,
    resolve_redis_server_binary,
)


class PrepareDesktopRuntimeTests(unittest.TestCase):
    def test_chocolatey_bin_redis_server_resolves_to_tools_binary(self):
        shim = Path(r"C:\ProgramData\chocolatey\bin\redis-server.exe")
        expected = Path(r"C:\ProgramData\chocolatey\lib\redis\tools\redis-server.exe")

        self.assertTrue(is_chocolatey_bin_shim(shim))
        self.assertEqual(chocolatey_tools_redis_server(shim), expected)

    def test_resolve_redis_server_binary_prefers_real_chocolatey_tools_binary(self):
        shim = Path(r"C:\ProgramData\chocolatey\bin\redis-server.exe")
        tools = Path(r"C:\ProgramData\chocolatey\lib\redis\tools\redis-server.exe")

        def fake_exists(path: Path) -> bool:
            return path in {shim, tools}

        with patch("scripts.prepare_desktop_runtime.os.name", "nt"), patch.object(Path, "exists", fake_exists):
            self.assertEqual(resolve_redis_server_binary(str(shim)), tools)


if __name__ == "__main__":
    unittest.main()
