from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_local_runtime.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import os
import unittest
from unittest.mock import patch

from common.constants import DATA_DIR
from common.local_runtime import bootstrap_gmail_secrets


class LocalRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._original_env = {
            "GMAIL_CLIENT_SECRET_FILE": os.getenv("GMAIL_CLIENT_SECRET_FILE"),
            "GMAIL_TOKEN_FILE": os.getenv("GMAIL_TOKEN_FILE"),
        }

    def tearDown(self) -> None:
        for key, value in self._original_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_bootstrap_gmail_secrets_prefers_repo_secret_paths(self):
        repo_secret_root = DATA_DIR / "local_runtime_repo_secrets" / "gmail"
        platform_secret_root = DATA_DIR / "local_runtime_platform_secrets" / "gmail"
        gmail_secret_dir = repo_secret_root
        gmail_secret_dir.mkdir(parents=True, exist_ok=True)
        credentials_path = gmail_secret_dir / "credentials.json"
        token_path = gmail_secret_dir / "token.json"
        credentials_path.write_text("{}", encoding="utf-8")
        token_path.write_text("{}", encoding="utf-8")

        platform_secret_root.mkdir(parents=True, exist_ok=True)
        (platform_secret_root / "credentials.json").write_text("{}", encoding="utf-8")
        (platform_secret_root / "token.json").write_text("{}", encoding="utf-8")

        os.environ.pop("GMAIL_CLIENT_SECRET_FILE", None)
        os.environ.pop("GMAIL_TOKEN_FILE", None)

        with patch("common.local_runtime.repository_secrets_dir", return_value=repo_secret_root.parent), patch(
            "common.local_runtime.platform_default_secrets_dir", return_value=platform_secret_root.parent
        ):
            bootstrap_gmail_secrets()

        self.assertEqual(os.environ["GMAIL_CLIENT_SECRET_FILE"], str(credentials_path))
        self.assertEqual(os.environ["GMAIL_TOKEN_FILE"], str(token_path))

    def test_bootstrap_gmail_secrets_does_not_override_existing_env(self):
        gmail_secret_dir = DATA_DIR / "local_runtime_repo_override" / "gmail"
        gmail_secret_dir.mkdir(parents=True, exist_ok=True)
        (gmail_secret_dir / "credentials.json").write_text("{}", encoding="utf-8")
        (gmail_secret_dir / "token.json").write_text("{}", encoding="utf-8")

        os.environ["GMAIL_CLIENT_SECRET_FILE"] = "custom-credentials.json"
        os.environ["GMAIL_TOKEN_FILE"] = "custom-token.json"

        with patch("common.local_runtime.repository_secrets_dir", return_value=gmail_secret_dir.parent), patch(
            "common.local_runtime.platform_default_secrets_dir", return_value=None
        ):
            bootstrap_gmail_secrets()

        self.assertEqual(os.environ["GMAIL_CLIENT_SECRET_FILE"], "custom-credentials.json")
        self.assertEqual(os.environ["GMAIL_TOKEN_FILE"], "custom-token.json")


if __name__ == "__main__":
    unittest.main()
