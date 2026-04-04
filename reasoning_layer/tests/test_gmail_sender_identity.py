from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_gmail_sender_identity.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from reasoning_layer.automation.gmail_sender_identity import parse_sender_identity


class GmailSenderIdentityTests(unittest.TestCase):
    def test_parse_sender_identity_prefers_display_name(self):
        parsed = parse_sender_identity("Alice Chen <alice@example.com>")

        self.assertEqual(parsed.display_name, "Alice Chen")
        self.assertEqual(parsed.email, "alice@example.com")
        self.assertEqual(parsed.sender_value, "Alice Chen")

    def test_parse_sender_identity_falls_back_to_email(self):
        parsed = parse_sender_identity("alice@example.com")

        self.assertEqual(parsed.display_name, "")
        self.assertEqual(parsed.email, "alice@example.com")
        self.assertEqual(parsed.sender_value, "alice@example.com")


if __name__ == "__main__":
    unittest.main()
