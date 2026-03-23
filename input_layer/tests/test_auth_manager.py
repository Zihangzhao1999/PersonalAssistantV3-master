from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_auth_manager.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import json
import shutil
import unittest
from datetime import timedelta
from unittest.mock import patch

from common.constants import DATA_DIR
from common.sample_data import SAMPLE_HUBSPOT_RECORD
from common.test_support import reset_runtime_state
from common.utils import utc_now
from input_layer.auth.auth_manager import AuthManager
from input_layer.auth.providers import AsanaStaticTokenProvider, GmailOAuthProvider, GoogleDriveOAuthProvider
from input_layer.connectors.asana import AsanaConnector
from input_layer.connectors.base import ConnectorError
from input_layer.connectors.gmail import GmailConnector
from input_layer.connectors.google_drive import GoogleDriveConnector
from input_layer.connectors.hubspot import HubSpotConnector
from input_layer.service import InputLayerService


class FakeGmailCredentials:
    def __init__(
        self,
        *,
        token: str,
        refresh_token: str | None,
        expiry,
        valid: bool,
        expired: bool,
        refreshed_token: str | None = None,
        scopes: list[str] | None = None,
    ):
        self.token = token
        self.refresh_token = refresh_token
        self.expiry = expiry
        self.valid = valid
        self.expired = expired
        self.refreshed_token = refreshed_token or token
        self.scopes = scopes or []
        self.refresh_count = 0

    def refresh(self, _request) -> None:
        self.refresh_count += 1
        self.token = self.refreshed_token
        self.valid = True
        self.expired = False
        self.expiry = utc_now() + timedelta(hours=1)

    def to_json(self) -> str:
        return json.dumps(
            {
                "token": self.token,
                "refresh_token": self.refresh_token,
                "expiry": self.expiry.isoformat() if self.expiry else None,
                "scopes": self.scopes,
            }
        )


class AuthManagerTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        self.auth_dir = DATA_DIR / "auth_tests"
        shutil.rmtree(self.auth_dir, ignore_errors=True)
        self.auth_dir.mkdir(parents=True, exist_ok=True)

    def _write_json(self, path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    def test_gmail_valid_token_records_status_without_refresh(self):
        token_file = self.auth_dir / "gmail_token.json"
        client_secret_file = self.auth_dir / "client_secret.json"
        self._write_json(token_file, {"token": "old-token"})
        self._write_json(client_secret_file, {"installed": {"client_id": "cid"}})
        credentials = FakeGmailCredentials(
            token="valid-token",
            refresh_token="refresh-123",
            expiry=utc_now() + timedelta(hours=2),
            valid=True,
            expired=False,
        )
        provider = GmailOAuthProvider()
        manager = AuthManager(providers={"gmail": provider})
        connector = GmailConnector(client_secret_file=str(client_secret_file), token_file=str(token_file))

        with patch.object(GmailOAuthProvider, "_load_credentials", return_value=credentials):
            prepared = manager.prepare_connector(connector)

        record = manager.credential_store.get("gmail")
        self.assertEqual(prepared.config["auth_status"], "valid")
        self.assertEqual(prepared.config["access_token"], "valid-token")
        self.assertEqual(record["status"], "valid")
        self.assertEqual(record["credential_type"], "oauth_refresh")
        self.assertEqual(record["credential_ref"], str(token_file))
        self.assertEqual(credentials.refresh_count, 0)

    def test_gmail_expired_token_refreshes_and_rewrites_file(self):
        token_file = self.auth_dir / "gmail_refresh_token.json"
        client_secret_file = self.auth_dir / "gmail_client_secret.json"
        self._write_json(token_file, {"token": "expired-token"})
        self._write_json(client_secret_file, {"installed": {"client_id": "cid"}})
        credentials = FakeGmailCredentials(
            token="expired-token",
            refresh_token="refresh-123",
            expiry=utc_now() - timedelta(minutes=5),
            valid=False,
            expired=True,
            refreshed_token="fresh-token",
            scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/drive.readonly",
            ],
        )
        provider = GmailOAuthProvider()
        manager = AuthManager(providers={"gmail": provider})
        connector = GmailConnector(client_secret_file=str(client_secret_file), token_file=str(token_file))

        with patch.object(GmailOAuthProvider, "_load_credentials", return_value=credentials), patch.object(
            GmailOAuthProvider,
            "_refresh_credentials",
            side_effect=lambda creds: creds.refresh(None),
        ):
            prepared = manager.prepare_connector(connector)

        record = manager.credential_store.get("gmail")
        file_payload = json.loads(token_file.read_text(encoding="utf-8"))
        self.assertEqual(prepared.config["auth_status"], "refreshed")
        self.assertEqual(prepared.config["access_token"], "fresh-token")
        self.assertEqual(record["status"], "refreshed")
        self.assertEqual(file_payload["token"], "fresh-token")
        self.assertIn("https://www.googleapis.com/auth/drive.readonly", file_payload["scopes"])
        self.assertEqual(credentials.refresh_count, 1)

    def test_gmail_unrefreshable_token_fails_and_records_invalid_status(self):
        token_file = self.auth_dir / "gmail_broken_token.json"
        client_secret_file = self.auth_dir / "gmail_broken_secret.json"
        self._write_json(token_file, {"token": "expired-token"})
        self._write_json(client_secret_file, {"installed": {"client_id": "cid"}})
        credentials = FakeGmailCredentials(
            token="expired-token",
            refresh_token=None,
            expiry=utc_now() - timedelta(minutes=10),
            valid=False,
            expired=True,
        )
        provider = GmailOAuthProvider()
        manager = AuthManager(providers={"gmail": provider})
        connector = GmailConnector(client_secret_file=str(client_secret_file), token_file=str(token_file))

        with patch.object(GmailOAuthProvider, "_load_credentials", return_value=credentials):
            with self.assertRaises(ConnectorError):
                manager.prepare_connector(connector)

        record = manager.credential_store.get("gmail")
        self.assertEqual(record["status"], "invalid")
        self.assertIn("re-import token.json", record["last_error"])

    def test_gmail_token_without_gmail_scope_is_rejected_during_validation(self):
        token_file = self.auth_dir / "gmail_scope_token.json"
        client_secret_file = self.auth_dir / "gmail_scope_secret.json"
        self._write_json(
            token_file,
            {
                "token": "drive-only-token",
                "refresh_token": "refresh-123",
                "scopes": ["https://www.googleapis.com/auth/drive.readonly"],
            },
        )
        self._write_json(client_secret_file, {"installed": {"client_id": "cid"}})
        manager = AuthManager(providers={"gmail": GmailOAuthProvider()})
        connector = GmailConnector(client_secret_file=str(client_secret_file), token_file=str(token_file))

        with self.assertRaises(ConnectorError):
            manager.prepare_connector(connector)

        record = manager.credential_store.get("gmail")
        self.assertEqual(record["status"], "invalid")
        self.assertIn("gmail.readonly", record["last_error"])

    def test_google_drive_oauth_validation_records_state(self):
        client_secret_file = self.auth_dir / "drive-client-secret.json"
        token_file = self.auth_dir / "drive-token.json"
        self._write_json(client_secret_file, {"installed": {"client_id": "cid"}})
        self._write_json(
            token_file,
            {
                "token": "drive-old-token",
                "refresh_token": "refresh-drive-123",
                "scopes": ["https://www.googleapis.com/auth/drive.readonly"],
            },
        )
        credentials = FakeGmailCredentials(
            token="drive-valid-token",
            refresh_token="refresh-drive-123",
            expiry=utc_now() + timedelta(hours=2),
            valid=True,
            expired=False,
        )
        provider = GoogleDriveOAuthProvider()
        manager = AuthManager(providers={"google_drive": provider})
        connector = GoogleDriveConnector(client_secret_file=str(client_secret_file), token_file=str(token_file))

        with patch.object(GoogleDriveOAuthProvider, "_load_credentials", return_value=credentials), patch.object(
            GoogleDriveOAuthProvider,
            "_refresh_credentials",
            side_effect=lambda creds: creds.refresh(None),
        ):
            prepared = manager.prepare_connector(connector)

        record = manager.credential_store.get("google_drive")
        self.assertEqual(prepared.config["auth_status"], "valid")
        self.assertEqual(prepared.config["access_token"], "drive-valid-token")
        self.assertEqual(record["credential_type"], "oauth_refresh")
        self.assertEqual(record["credential_ref"], str(token_file))
        self.assertEqual(credentials.refresh_count, 0)

    def test_asana_remote_validation_uses_ttl_cache(self):
        provider = AsanaStaticTokenProvider()
        manager = AuthManager(providers={"asana": provider})
        connector = AsanaConnector(access_token="asana-secret-token", project_gid="proj-123", request_timeout_seconds=30)
        manager.credential_store.record_status(
            integration_id="asana",
            credential_type="static_token",
            credential_ref="env:ASANA_ACCESS_TOKEN",
            status="valid",
        )

        with patch.object(AsanaStaticTokenProvider, "_validate_remote", side_effect=AssertionError("should not validate remotely")):
            prepared = manager.prepare_connector(connector)

        self.assertEqual(prepared.config["auth_status"], "valid")
        self.assertEqual(prepared.config["auth_context"]["metadata"]["validation"], "cached")

    def test_input_service_skips_connector_with_auth_failure_but_keeps_other_sources(self):
        provider = GmailOAuthProvider()
        manager = AuthManager(providers={"gmail": provider})
        missing_token_connector = GmailConnector(
            client_secret_file=str(self.auth_dir / "missing-client.json"),
            token_file=str(self.auth_dir / "missing-token.json"),
        )
        service = InputLayerService(
            connectors=[
                missing_token_connector,
                HubSpotConnector(records=[SAMPLE_HUBSPOT_RECORD]),
            ],
            auth_manager=manager,
        )

        events = service.sync_once()

        self.assertEqual(len(events), 1)
        self.assertEqual(service.last_errors[0]["connector"], "gmail")
        self.assertEqual(service.last_errors[0]["error"].startswith("gmail client secret file does not exist"), True)


if __name__ == "__main__":
    unittest.main()
