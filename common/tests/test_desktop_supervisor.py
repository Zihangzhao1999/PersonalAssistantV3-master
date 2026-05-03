from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from scripts.desktop_supervisor import apply_desktop_environment


class DesktopSupervisorTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(__file__).resolve().parents[2] / ".tmp-desktop-supervisor-tests"
        root.mkdir(parents=True, exist_ok=True)
        self.temp_dir = root / uuid4().hex
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.user_data_dir = self.temp_dir / "user-data"
        self.resource_root = self.temp_dir / "resources" / "app"
        self.resource_root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self.temp_dir, ignore_errors=True))

    def test_user_setup_automation_flags_override_packaged_safe_defaults(self):
        secrets_dir = self.user_data_dir / "secrets"
        secrets_dir.mkdir(parents=True, exist_ok=True)
        (secrets_dir / "agent-analysis.env").write_text(
            "\n".join(
                [
                    "GMAIL_AUTO_TODO_ENABLED=true",
                    "GMAIL_AUTO_REPLY_ENABLED=true",
                    "GMAIL_AUTO_DOC_ENABLED=true",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        with patch.dict(os.environ, {}, clear=True):
            apply_desktop_environment(self.user_data_dir, self.resource_root)

            self.assertEqual(os.environ["GMAIL_AUTO_TODO_ENABLED"], "true")
            self.assertEqual(os.environ["GMAIL_AUTO_REPLY_ENABLED"], "true")
            self.assertEqual(os.environ["GMAIL_AUTO_DOC_ENABLED"], "true")

    def test_packaged_automation_flags_default_to_false_without_user_setup(self):
        with patch.dict(os.environ, {}, clear=True):
            apply_desktop_environment(self.user_data_dir, self.resource_root)

            self.assertEqual(os.environ["GMAIL_AUTO_TODO_ENABLED"], "false")
            self.assertEqual(os.environ["GMAIL_AUTO_REPLY_ENABLED"], "false")
            self.assertEqual(os.environ["GMAIL_AUTO_DOC_ENABLED"], "false")


if __name__ == "__main__":
    unittest.main()
