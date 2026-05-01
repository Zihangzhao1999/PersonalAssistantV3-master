from __future__ import annotations

import os
import shutil
import unittest
from uuid import uuid4
from pathlib import Path
from unittest.mock import patch

from common import runtime_env


class RuntimeEnvTests(unittest.TestCase):
    def setUp(self) -> None:
        self._keys = [
            "AGENT_ANALYSIS_SECRETS_DIR",
            "LOCALAPPDATA",
            "GMAIL_CLIENT_SECRET_FILE",
            "GMAIL_TOKEN_FILE",
            "GOOGLE_DRIVE_CLIENT_SECRET_FILE",
            "GOOGLE_DRIVE_TOKEN_FILE",
            "REDIS_URL",
            "INPUT_REDIS_URL",
            "OUTPUT_REDIS_URL",
            "PREFER_REDIS",
            "RSS_FEED_URLS",
        ]
        self._original_env = {key: os.getenv(key) for key in self._keys}
        self._temp_roots: list[Path] = []

    def tearDown(self) -> None:
        for key, value in self._original_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        for temp_root in self._temp_roots:
            shutil.rmtree(temp_root, ignore_errors=True)

    def test_repo_local_env_file_is_loaded_first_and_resolves_relative_paths(self):
        repo_root = self._make_temp_root("repo-secrets-")
        secrets_dir = repo_root / "secrets"
        gmail_dir = secrets_dir / "gmail"
        gmail_dir.mkdir(parents=True, exist_ok=True)
        (gmail_dir / "credentials.json").write_text("{}", encoding="utf-8")
        (gmail_dir / "token.json").write_text("{}", encoding="utf-8")
        (secrets_dir / "agent-analysis.env").write_text(
            "GMAIL_CLIENT_SECRET_FILE=gmail/credentials.json\n"
            "GMAIL_TOKEN_FILE=gmail/token.json\n",
            encoding="utf-8",
        )

        self._clear_runtime_env()
        with patch.object(runtime_env, "repository_root", return_value=repo_root):
            loaded = runtime_env.load_runtime_environment(force=True)

        self.assertEqual(os.environ["GMAIL_CLIENT_SECRET_FILE"], str((gmail_dir / "credentials.json").resolve()))
        self.assertEqual(os.environ["GMAIL_TOKEN_FILE"], str((gmail_dir / "token.json").resolve()))
        self.assertIn(str(secrets_dir / "agent-analysis.env"), loaded)

    def test_repo_local_env_file_handles_utf8_bom(self):
        repo_root = self._make_temp_root("repo-bom-")
        secrets_dir = repo_root / "secrets"
        gmail_dir = secrets_dir / "gmail"
        gmail_dir.mkdir(parents=True, exist_ok=True)
        (gmail_dir / "credentials.json").write_text("{}", encoding="utf-8")
        (gmail_dir / "token.json").write_text("{}", encoding="utf-8")
        (secrets_dir / "agent-analysis.env").write_text(
            "\ufeffGMAIL_CLIENT_SECRET_FILE=gmail/credentials.json\n"
            "GMAIL_TOKEN_FILE=gmail/token.json\n",
            encoding="utf-8",
        )

        self._clear_runtime_env()
        with patch.object(runtime_env, "repository_root", return_value=repo_root):
            runtime_env.load_runtime_environment(force=True)

        self.assertTrue(os.environ["GMAIL_CLIENT_SECRET_FILE"].endswith("credentials.json"))
        self.assertTrue(os.environ["GMAIL_TOKEN_FILE"].endswith("token.json"))

    def test_explicit_secrets_dir_overrides_platform_defaults_when_repo_secrets_are_missing(self):
        temp_root = self._make_temp_root("configured-secrets-")
        repo_root = temp_root / "repo"
        repo_root.mkdir(parents=True, exist_ok=True)
        configured_root = temp_root / "configured-secrets"
        gmail_dir = configured_root / "gmail"
        gmail_dir.mkdir(parents=True, exist_ok=True)
        (configured_root / "agent-analysis.env").write_text(
            "GMAIL_CLIENT_SECRET_FILE=gmail/credentials.json\n"
            "GMAIL_TOKEN_FILE=gmail/token.json\n",
            encoding="utf-8",
        )
        (gmail_dir / "credentials.json").write_text("{}", encoding="utf-8")
        (gmail_dir / "token.json").write_text("{}", encoding="utf-8")

        self._clear_runtime_env()
        os.environ["AGENT_ANALYSIS_SECRETS_DIR"] = str(configured_root)

        with patch.object(runtime_env, "repository_root", return_value=repo_root):
            loaded = runtime_env.load_runtime_environment(force=True)

        self.assertEqual(os.environ["GMAIL_CLIENT_SECRET_FILE"], str((gmail_dir / "credentials.json").resolve()))
        self.assertEqual(os.environ["GMAIL_TOKEN_FILE"], str((gmail_dir / "token.json").resolve()))
        self.assertIn(str(configured_root / "agent-analysis.env"), loaded)

    def test_windows_loader_falls_back_when_repo_secrets_are_missing(self):
        temp_root = self._make_temp_root("windows-loader-")
        repo_root = temp_root / "repo"
        repo_root.mkdir(parents=True, exist_ok=True)
        local_appdata = temp_root / "localappdata"
        secrets_root = local_appdata / "agent-analysis" / "secrets"
        gmail_dir = secrets_root / "gmail"
        gmail_dir.mkdir(parents=True, exist_ok=True)
        (gmail_dir / "credentials.json").write_text("{}", encoding="utf-8")
        (gmail_dir / "token.json").write_text("{}", encoding="utf-8")
        (secrets_root / "load-agent-analysis-secrets.ps1").write_text(
            "$env:GMAIL_CLIENT_SECRET_FILE = 'gmail/credentials.json'\n"
            "$env:GMAIL_TOKEN_FILE = 'gmail/token.json'\n",
            encoding="utf-8",
        )

        self._clear_runtime_env()
        os.environ["LOCALAPPDATA"] = str(local_appdata)

        with patch.object(runtime_env, "repository_root", return_value=repo_root):
            runtime_env.load_runtime_environment(force=True)

        self.assertEqual(os.environ["GMAIL_CLIENT_SECRET_FILE"], str((gmail_dir / "credentials.json").resolve()))
        self.assertEqual(os.environ["GMAIL_TOKEN_FILE"], str((gmail_dir / "token.json").resolve()))

    def test_repo_local_file_env_repairs_broken_existing_paths(self):
        repo_root = self._make_temp_root("repo-reconcile-")
        secrets_dir = repo_root / "secrets"
        gmail_dir = secrets_dir / "gmail"
        gmail_dir.mkdir(parents=True, exist_ok=True)
        credentials_path = gmail_dir / "credentials.json"
        token_path = gmail_dir / "token.json"
        credentials_path.write_text("{}", encoding="utf-8")
        token_path.write_text("{}", encoding="utf-8")
        (secrets_dir / "agent-analysis.env").write_text(
            "GMAIL_CLIENT_SECRET_FILE=gmail/credentials.json\n"
            "GMAIL_TOKEN_FILE=gmail/token.json\n",
            encoding="utf-8",
        )

        self._clear_runtime_env()
        os.environ["GMAIL_CLIENT_SECRET_FILE"] = r"C:\broken\gmail\credentials.json"
        os.environ["GMAIL_TOKEN_FILE"] = r"C:\broken\gmail\token.json"

        with patch.object(runtime_env, "repository_root", return_value=repo_root):
            runtime_env.load_runtime_environment(force=True)
            runtime_env.reconcile_repository_file_env()

        self.assertEqual(os.environ["GMAIL_CLIENT_SECRET_FILE"], str(credentials_path.resolve()))
        self.assertEqual(os.environ["GMAIL_TOKEN_FILE"], str(token_path.resolve()))

    def test_platform_default_secrets_dir_supports_macos_application_support(self):
        fake_home = Path("/Users/tester")

        with patch.object(runtime_env.sys, "platform", "darwin"), patch.object(
            runtime_env.Path, "home", return_value=fake_home
        ):
            path = runtime_env.platform_default_secrets_dir()

        self.assertEqual(
            path,
            fake_home / "Library" / "Application Support" / "agent-analysis" / "secrets",
        )

    def test_iter_runtime_env_sources_prefers_repo_local_before_macos_default(self):
        repo_root = self._make_temp_root("repo-source-order-")
        macos_root = Path("/Users/tester/Library/Application Support/agent-analysis/secrets")

        with patch.object(runtime_env, "repository_root", return_value=repo_root), patch.object(
            runtime_env, "configured_secrets_dir", return_value=None
        ), patch.object(
            runtime_env, "platform_default_secrets_dir", return_value=macos_root
        ), patch.object(
            runtime_env, "windows_localappdata_secrets_dir", return_value=None
        ):
            sources = runtime_env.iter_runtime_env_sources()

        self.assertEqual(sources[0], repo_root / "secrets" / "agent-analysis.env")
        self.assertEqual(sources[1], macos_root / "agent-analysis.env")

    def test_load_standard_env_defaults_uses_project_redis(self):
        for key in ("REDIS_URL", "INPUT_REDIS_URL", "OUTPUT_REDIS_URL", "PREFER_REDIS"):
            os.environ.pop(key, None)

        runtime_env.load_standard_env_defaults()

        self.assertEqual(os.environ["REDIS_URL"], "redis://127.0.0.1:6380/15")
        self.assertEqual(os.environ["INPUT_REDIS_URL"], "redis://127.0.0.1:6380/15")
        self.assertEqual(os.environ["OUTPUT_REDIS_URL"], "redis://127.0.0.1:6380/15")
        self.assertEqual(os.environ["PREFER_REDIS"], "true")

    def test_env_loader_decodes_json_quoted_multiline_values(self):
        repo_root = self._make_temp_root("repo-multiline-env-")
        secrets_dir = repo_root / "secrets"
        secrets_dir.mkdir(parents=True, exist_ok=True)
        (secrets_dir / "agent-analysis.env").write_text(
            'RSS_FEED_URLS="https://example.com/feed.xml\\nhttps://example.org/rss"\n',
            encoding="utf-8",
        )

        self._clear_runtime_env()
        with patch.object(runtime_env, "repository_root", return_value=repo_root):
            runtime_env.load_runtime_environment(force=True)

        self.assertEqual(os.environ["RSS_FEED_URLS"], "https://example.com/feed.xml\nhttps://example.org/rss")

    def _clear_runtime_env(self) -> None:
        for key in self._keys:
            os.environ.pop(key, None)

    def _make_temp_root(self, prefix: str) -> Path:
        temp_parent = runtime_env.repository_root() / ".tmp-runtime-env-tests"
        temp_parent.mkdir(parents=True, exist_ok=True)
        temp_root = temp_parent / f"{prefix}{uuid4().hex}"
        temp_root.mkdir(parents=True, exist_ok=True)
        self._temp_roots.append(temp_root)
        return temp_root


if __name__ == "__main__":
    unittest.main()
