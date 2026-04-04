from __future__ import annotations

import json
import os
import shutil
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

from common import utils


class UtilsJsonFileTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_parent = Path(__file__).resolve().parents[2] / ".tmp-runtime-env-tests"
        temp_parent.mkdir(parents=True, exist_ok=True)
        self._temp_root = temp_parent / f"utils-tests-{uuid4().hex}"
        self._temp_root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self._temp_root, ignore_errors=True))

    def test_read_json_file_recovers_cp1252_payload_with_trailing_junk(self):
        path = self._temp_root / "briefings.json"
        clean_text = json.dumps({"briefings": [{"title": "Hello"}]}, ensure_ascii=False, indent=2)
        corrupted = clean_text.encode("utf-8") + b"\x80\x99s trailing junk"
        path.write_bytes(corrupted)

        payload = utils.read_json_file(path, {"briefings": []})

        self.assertEqual(payload["briefings"][0]["title"], "Hello")
        repaired = path.read_text(encoding="utf-8")
        self.assertTrue(repaired.strip().endswith("}"))
        self.assertNotIn("trailing junk", repaired)

    def test_write_json_file_is_atomic_and_utf8(self):
        path = self._temp_root / "tasks.json"

        utils.write_json_file(path, {"tasks": [{"title": "测试"}]})

        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["tasks"][0]["title"], "测试")

    def test_write_json_file_falls_back_when_replace_is_locked(self):
        path = self._temp_root / "tasks.json"
        original_replace = os.replace

        def flaky_replace(src, dst):
            raise PermissionError("locked")

        with patch("common.utils.os.replace", side_effect=flaky_replace):
            utils.write_json_file(path, {"tasks": [{"title": "fallback"}]})

        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["tasks"][0]["title"], "fallback")


if __name__ == "__main__":
    unittest.main()
