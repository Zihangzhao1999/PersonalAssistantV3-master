from __future__ import annotations

import json
import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from common.desktop_setup import DesktopSetupStore


class DesktopSetupStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(__file__).resolve().parents[2] / ".tmp-desktop-setup-tests"
        root.mkdir(parents=True, exist_ok=True)
        self.temp_dir = root / uuid4().hex
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self.temp_dir, ignore_errors=True))

    def test_save_config_returns_configured_secret_values_for_local_setup(self):
        with patch.dict(os.environ, {}, clear=True):
            store = DesktopSetupStore(self.temp_dir)
            status = store.save_config(
                {
                    "ASANA_ACCESS_TOKEN": "pat_123456789",
                    "GMAIL_AUTO_TODO_ASANA_PROJECT_NAME": "Skylar Test",
                    "DASHSCOPE_API_KEY": "dashscope_secret",
                    "GOOGLE_DRIVE_FOLDER_NAME": "Skylar Docs",
                }
            )

            self.assertTrue(store.env_file.exists())
            self.assertEqual(status["fields"]["ASANA_ACCESS_TOKEN"]["value"], "pat_123456789")
            self.assertEqual(status["fields"]["DASHSCOPE_API_KEY"]["value"], "dashscope_secret")
            self.assertTrue(status["fields"]["GMAIL_AUTO_TODO_ASANA_PROJECT_NAME"]["configured"])

    def test_save_google_credentials_validates_json_and_writes_default_paths(self):
        payload = {"installed": {"client_id": "abc", "client_secret": "def", "redirect_uris": ["http://127.0.0.1"]}}
        with patch.dict(os.environ, {}, clear=True):
            store = DesktopSetupStore(self.temp_dir)
            status = store.save_google_credentials(json.dumps(payload))

            self.assertTrue(store.credentials_file.exists())
            self.assertTrue(status["google_credentials_configured"])
            env_text = store.env_file.read_text(encoding="utf-8")
            self.assertIn("GMAIL_CLIENT_SECRET_FILE=gmail/credentials.json", env_text)
            self.assertIn("GOOGLE_DRIVE_TOKEN_FILE=gmail/token.json", env_text)

    def test_schema_includes_required_gmail_and_drive_file_scopes(self):
        expected_scopes = [
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/gmail.modify",
            "https://www.googleapis.com/auth/gmail.send",
            "https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/drive.file",
        ]

        with patch.dict(os.environ, {}, clear=True):
            store = DesktopSetupStore(self.temp_dir)
            schema = store.schema()

        self.assertEqual(schema["google_scopes"], expected_scopes)

    def test_schema_removes_asana_project_gid_and_exposes_runtime_env_fields(self):
        expected_keys = {
            "ASANA_ACCESS_TOKEN",
            "GMAIL_AUTO_TODO_ASANA_PROJECT_NAME",
            "ASANA_REQUEST_TIMEOUT_SECONDS",
            "DASHSCOPE_API_KEY",
            "DASHSCOPE_MODEL",
            "GOOGLE_DRIVE_FOLDER_NAME",
            "GMAIL_QUERY",
            "GMAIL_AUTO_TODO_QUERY",
            "GMAIL_AUTO_REPLY_QUERY",
            "GMAIL_AUTO_DOC_QUERY",
            "EXECUTIVE_MEMORY_GMAIL_QUERY",
            "EXECUTIVE_MEMORY_GMAIL_MAX_RESULTS",
            "RSS_FEED_URLS",
            "RSS_REQUEST_TIMEOUT_SECONDS",
        }
        with patch.dict(os.environ, {}, clear=True):
            store = DesktopSetupStore(self.temp_dir)
            schema = store.schema()

        field_by_key = {field["key"]: field for field in schema["fields"]}
        self.assertNotIn("ASANA_PROJECT_GID", field_by_key)
        self.assertTrue(expected_keys.issubset(field_by_key))
        self.assertEqual(field_by_key["RSS_FEED_URLS"]["kind"], "textarea")
        self.assertEqual(field_by_key["ASANA_REQUEST_TIMEOUT_SECONDS"]["value"], "30")
        self.assertEqual(field_by_key["RSS_REQUEST_TIMEOUT_SECONDS"]["value"], "15")
        self.assertEqual(field_by_key["GMAIL_QUERY"]["kind"], "select")
        self.assertEqual(field_by_key["GMAIL_QUERY"]["value"], "in:inbox category:primary is:unread")
        self.assertEqual(
            field_by_key["GMAIL_QUERY"]["options"],
            [
                {"label": "in:inbox category:primary is:unread", "value": "in:inbox category:primary is:unread"},
                {"label": "in:inbox is:unread", "value": "in:inbox is:unread"},
            ],
        )
        for key in ("GMAIL_AUTO_TODO_QUERY", "GMAIL_AUTO_REPLY_QUERY", "GMAIL_AUTO_DOC_QUERY"):
            self.assertEqual(field_by_key[key]["kind"], "select")
            self.assertEqual(field_by_key[key]["options"], field_by_key["GMAIL_QUERY"]["options"])
        self.assertEqual(field_by_key["DASHSCOPE_API_KEY"]["label"], "LLM API Key")
        self.assertEqual(field_by_key["DASHSCOPE_MODEL"]["label"], "LLM Model")
        self.assertEqual(field_by_key["DASHSCOPE_MODEL"]["kind"], "select")
        self.assertEqual(field_by_key["DASHSCOPE_MODEL"]["value"], "qwen-plus")
        self.assertEqual(
            field_by_key["DASHSCOPE_MODEL"]["options"],
            [
                {"label": "qwen-plus", "value": "qwen-plus"},
                {"label": "qwen-turbo", "value": "qwen-turbo"},
                {"label": "qwen-max", "value": "qwen-max"},
            ],
        )
        self.assertEqual(field_by_key["EXECUTIVE_MEMORY_GMAIL_QUERY"]["kind"], "select")
        self.assertEqual(field_by_key["EXECUTIVE_MEMORY_GMAIL_QUERY"]["value"], "in:inbox category:primary")
        self.assertEqual(
            field_by_key["EXECUTIVE_MEMORY_GMAIL_QUERY"]["options"],
            [
                {"label": "in:inbox category:primary", "value": "in:inbox category:primary"},
                {"label": "in:inbox", "value": "in:inbox"},
            ],
        )
        self.assertEqual(field_by_key["EXECUTIVE_MEMORY_GMAIL_MAX_RESULTS"]["kind"], "number")
        self.assertEqual(field_by_key["EXECUTIVE_MEMORY_GMAIL_MAX_RESULTS"]["value"], "100")

    def test_save_config_writes_dashscope_model(self):
        with patch.dict(os.environ, {}, clear=True):
            store = DesktopSetupStore(self.temp_dir)
            status = store.save_config({"DASHSCOPE_MODEL": "qwen-max"})

        self.assertIn("DASHSCOPE_MODEL=qwen-max", store.env_file.read_text(encoding="utf-8"))
        self.assertEqual(status["fields"]["DASHSCOPE_MODEL"]["value"], "qwen-max")

    def test_save_config_preserves_multiline_rss_urls_and_triggers_refresh(self):
        rss_urls = "https://example.com/feed.xml\nhttps://example.org/rss"
        with patch.dict(os.environ, {}, clear=True), patch.object(
            DesktopSetupStore,
            "refresh_pipeline",
            return_value={"status": "completed", "message": "ok"},
        ) as refresh_pipeline:
            store = DesktopSetupStore(self.temp_dir)
            status = store.save_config({"RSS_FEED_URLS": rss_urls}, refresh=True)
            fields = {field["key"]: field for field in store.schema()["fields"]}

        env_text = store.env_file.read_text(encoding="utf-8")
        self.assertIn('RSS_FEED_URLS="https://example.com/feed.xml\\nhttps://example.org/rss"', env_text)
        self.assertEqual(fields["RSS_FEED_URLS"]["value"], rss_urls)
        self.assertEqual(status["refresh_result"]["status"], "completed")
        refresh_pipeline.assert_called_once()

    def test_save_config_default_does_not_trigger_refresh(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(
            DesktopSetupStore,
            "refresh_pipeline",
            return_value={"status": "completed", "message": "ok"},
        ) as refresh_pipeline:
            store = DesktopSetupStore(self.temp_dir)
            status = store.save_config({"GMAIL_QUERY": "in:inbox category:primary newer_than:7d"})

        self.assertIn("GMAIL_QUERY=in:inbox category:primary newer_than:7d", store.env_file.read_text(encoding="utf-8"))
        self.assertNotIn("refresh_result", status)
        refresh_pipeline.assert_not_called()

    def test_save_config_keeps_saved_values_when_refresh_fails(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(
            DesktopSetupStore,
            "refresh_pipeline",
            return_value={"status": "failed", "message": "input failed"},
        ):
            store = DesktopSetupStore(self.temp_dir)
            status = store.save_config({"GMAIL_QUERY": "in:inbox category:primary newer_than:7d"}, refresh=True)

        self.assertIn("GMAIL_QUERY=in:inbox category:primary newer_than:7d", store.env_file.read_text(encoding="utf-8"))
        self.assertEqual(status["refresh_result"]["status"], "failed")

    def test_google_oauth_start_persists_pkce_code_verifier(self):
        payload = {"installed": {"client_id": "abc", "client_secret": "def", "redirect_uris": ["http://127.0.0.1"]}}

        class FakeFlow:
            def __init__(self, **kwargs):
                self.code_verifier = kwargs.get("code_verifier")

            @classmethod
            def from_client_secrets_file(cls, *_args, **kwargs):
                return cls(**kwargs)

            def authorization_url(self, **kwargs):
                self.code_verifier = "test-code-verifier"
                return "https://accounts.example.test/auth", kwargs["state"]

        with patch.dict(os.environ, {}, clear=True), patch("google_auth_oauthlib.flow.Flow", FakeFlow):
            store = DesktopSetupStore(self.temp_dir)
            store.save_google_credentials(json.dumps(payload))
            result = store.build_google_oauth_url("http://127.0.0.1:8002/callback")

            state_payload = json.loads(store.state_file.read_text(encoding="utf-8"))

        self.assertEqual(result["authorization_url"], "https://accounts.example.test/auth")
        self.assertEqual(state_payload["code_verifier"], "test-code-verifier")

    def test_google_oauth_callback_reuses_saved_pkce_code_verifier(self):
        payload = {"installed": {"client_id": "abc", "client_secret": "def", "redirect_uris": ["http://127.0.0.1"]}}

        class FakeCredentials:
            def to_json(self):
                return json.dumps({"token": "token", "scopes": ["scope"]})

        class FakeFlow:
            instances = []

            def __init__(self, **kwargs):
                self.code_verifier = kwargs.get("code_verifier")
                self.credentials = FakeCredentials()
                self.instances.append(self)

            @classmethod
            def from_client_secrets_file(cls, *_args, **kwargs):
                return cls(**kwargs)

            def fetch_token(self, **_kwargs):
                return None

        with patch.dict(os.environ, {}, clear=True), patch("google_auth_oauthlib.flow.Flow", FakeFlow):
            store = DesktopSetupStore(self.temp_dir)
            store.save_google_credentials(json.dumps(payload))
            store.state_file.write_text(
                json.dumps({"state": "state-123", "code_verifier": "saved-code-verifier"}),
                encoding="utf-8",
            )
            store.complete_google_oauth(
                state="state-123",
                code="auth-code",
                redirect_uri="http://127.0.0.1:8002/callback",
            )

        self.assertEqual(FakeFlow.instances[-1].code_verifier, "saved-code-verifier")


if __name__ == "__main__":
    unittest.main()
