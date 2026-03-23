"""Credential-provider implementations for Gmail, Google Drive, and Asana."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib import error, request

from common.config import load_input_layer_settings
from common.utils import parse_datetime, sanitize_text, utc_now
from input_layer.connectors.base import ConnectorError

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


@dataclass
class AuthContext:
    """Normalized auth result that can be persisted and copied into connector config."""
    integration_id: str
    credential_type: str
    credential_ref: str | None
    access_token: str | None = None
    refresh_token: str | None = None
    expires_at: str | None = None
    status: str = "valid"
    last_validated_at: str = field(default_factory=lambda: utc_now().isoformat())
    last_error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_record(self) -> dict[str, Any]:
        """Serialize the auth context into the credential index shape."""
        payload = asdict(self)
        payload["updated_at"] = utc_now().isoformat()
        return payload


class BaseCredentialProvider:
    """Abstract adapter that hides source-specific credential handling behind one interface."""
    credential_type = "unknown"

    def __init__(self):
        self.settings = load_input_layer_settings()

    def is_configured(self, connector) -> bool:
        raise NotImplementedError

    def prepare(self, connector, existing_record: dict[str, Any] | None = None) -> AuthContext:
        raise NotImplementedError

    def _recently_validated(self, existing_record: dict[str, Any] | None) -> bool:
        """Skip remote checks when a previously validated credential is still fresh enough."""
        if not existing_record or existing_record.get("status") not in {"valid", "refreshed"}:
            return False
        last_validated = existing_record.get("last_validated_at")
        if not last_validated:
            return False
        validated_at = parse_datetime(last_validated)
        age_seconds = (utc_now() - validated_at).total_seconds()
        return age_seconds <= self.settings.auth_validation_ttl_seconds


class GmailOAuthProvider(BaseCredentialProvider):
    """Manage imported Gmail OAuth credentials, including token refresh and file write-back."""
    credential_type = "oauth_refresh"

    def is_configured(self, connector) -> bool:
        return bool(connector.config.get("client_secret_file") and connector.config.get("token_file"))

    def prepare(self, connector, existing_record: dict[str, Any] | None = None) -> AuthContext:
        """Load Gmail OAuth files, refresh when required, and return a normalized auth context."""
        client_secret_file = Path(str(connector.config.get("client_secret_file", "")))
        token_file = Path(str(connector.config.get("token_file", "")))
        if not client_secret_file.exists():
            raise ConnectorError(f"gmail client secret file does not exist: {client_secret_file}")
        if not token_file.exists():
            raise ConnectorError(f"gmail token file does not exist: {token_file}")
        self._ensure_gmail_scope(token_file)

        credentials = self._load_credentials(token_file, connector)
        refresh_margin = max(0, self.settings.gmail_token_refresh_margin_seconds)
        should_refresh = False
        expiry_iso = None

        expiry = getattr(credentials, "expiry", None)
        if expiry is not None:
            expiry_dt = parse_datetime(expiry)
            expiry_iso = expiry_dt.isoformat()
            should_refresh = expiry_dt <= utc_now() if getattr(credentials, "expired", False) else (
                expiry_dt - utc_now()
            ).total_seconds() <= refresh_margin

        if getattr(credentials, "valid", False) and not should_refresh:
            connector.config["access_token"] = getattr(credentials, "token", None)
            connector.config["refresh_token"] = getattr(credentials, "refresh_token", None)
            connector.config["expires_at"] = expiry_iso
            return AuthContext(
                integration_id=connector.name,
                credential_type=self.credential_type,
                credential_ref=str(token_file),
                access_token=getattr(credentials, "token", None),
                refresh_token=getattr(credentials, "refresh_token", None),
                expires_at=expiry_iso,
                status="valid",
                metadata={"client_secret_file": str(client_secret_file)},
            )

        refresh_token = getattr(credentials, "refresh_token", None)
        if not refresh_token:
            raise ConnectorError("gmail token is invalid or expired; please re-import token.json")

        # Gmail remains file-authoritative, so a successful refresh must be written
        # back to disk before the connector continues with the new access token.
        self._refresh_credentials(credentials)
        self._write_credentials(token_file, credentials)

        refreshed_expiry = getattr(credentials, "expiry", None)
        refreshed_expiry_iso = parse_datetime(refreshed_expiry).isoformat() if refreshed_expiry else None
        connector.config["access_token"] = getattr(credentials, "token", None)
        connector.config["refresh_token"] = getattr(credentials, "refresh_token", refresh_token)
        connector.config["expires_at"] = refreshed_expiry_iso
        return AuthContext(
            integration_id=connector.name,
            credential_type=self.credential_type,
            credential_ref=str(token_file),
            access_token=getattr(credentials, "token", None),
            refresh_token=getattr(credentials, "refresh_token", refresh_token),
            expires_at=refreshed_expiry_iso,
            status="refreshed",
            metadata={"client_secret_file": str(client_secret_file)},
        )

    def _load_credentials(self, token_file: Path, connector):
        try:
            from google.oauth2.credentials import Credentials
        except ImportError as exc:
            raise ConnectorError("gmail auth dependencies are not installed") from exc
        try:
            return Credentials.from_authorized_user_file(str(token_file), self._resolve_scopes(token_file, connector.SCOPES))
        except Exception as exc:
            raise ConnectorError(f"failed to load gmail token file: {exc}") from exc

    def _refresh_credentials(self, credentials) -> None:
        try:
            from google.auth.transport.requests import Request
        except ImportError as exc:
            raise ConnectorError("gmail auth dependencies are not installed") from exc
        try:
            credentials.refresh(Request())
        except Exception as exc:
            raise ConnectorError(f"failed to refresh gmail token: {exc}") from exc

    def _write_credentials(self, token_file: Path, credentials) -> None:
        try:
            token_file.write_text(credentials.to_json(), encoding="utf-8")
        except Exception as exc:
            raise ConnectorError(f"failed to update gmail token file: {exc}") from exc

    def _resolve_scopes(self, token_file: Path, default_scopes: list[str]) -> list[str]:
        try:
            payload = json.loads(token_file.read_text(encoding="utf-8"))
        except Exception:
            return list(default_scopes)
        scopes = payload.get("scopes")
        if isinstance(scopes, list) and scopes:
            return [str(scope) for scope in scopes]
        return list(default_scopes)

    def _ensure_gmail_scope(self, token_file: Path) -> None:
        try:
            payload = json.loads(token_file.read_text(encoding="utf-8"))
        except Exception:
            return
        scopes = payload.get("scopes")
        if scopes and GMAIL_READONLY_SCOPE not in scopes:
            raise ConnectorError(
                "gmail token does not include gmail.readonly; please re-import the shared token.json with both Gmail and Google Drive readonly scopes"
            )


class GoogleDriveOAuthProvider(BaseCredentialProvider):
    """Reuse the shared Google OAuth token for Drive access and enforce Drive scope presence."""
    credential_type = "oauth_refresh"
    scopes = ["https://www.googleapis.com/auth/drive.readonly"]

    def is_configured(self, connector) -> bool:
        return bool(connector.config.get("client_secret_file") and connector.config.get("token_file"))

    def prepare(self, connector, existing_record: dict[str, Any] | None = None) -> AuthContext:
        """Load the shared OAuth token, verify Drive scope, and refresh when needed."""
        client_secret_file = Path(str(connector.config.get("client_secret_file", "")))
        token_file = Path(str(connector.config.get("token_file", "")))
        if not client_secret_file.exists():
            raise ConnectorError(f"google drive client secret file does not exist: {client_secret_file}")
        if not token_file.exists():
            raise ConnectorError(f"google drive token file does not exist: {token_file}")

        self._ensure_drive_scope(token_file)
        credentials = self._load_credentials(token_file)
        expiry_iso = None
        should_refresh = False
        expiry = getattr(credentials, "expiry", None)
        if expiry is not None:
            expiry_dt = parse_datetime(expiry)
            expiry_iso = expiry_dt.isoformat()
            should_refresh = expiry_dt <= utc_now() if getattr(credentials, "expired", False) else (
                expiry_dt - utc_now()
            ).total_seconds() <= self.settings.gmail_token_refresh_margin_seconds

        status = "valid"
        if not getattr(credentials, "valid", False) or should_refresh:
            if not getattr(credentials, "refresh_token", None):
                raise ConnectorError(
                    "google drive token is invalid or expired; please re-import the shared token.json with Google Drive readonly scope"
                )
            self._refresh_credentials(credentials)
            self._write_credentials(token_file, credentials)
            refreshed_expiry = getattr(credentials, "expiry", None)
            expiry_iso = parse_datetime(refreshed_expiry).isoformat() if refreshed_expiry else None
            status = "refreshed"

        connector.config["access_token"] = getattr(credentials, "token", None)
        connector.config["refresh_token"] = getattr(credentials, "refresh_token", None)
        connector.config["expires_at"] = expiry_iso
        return AuthContext(
            integration_id=connector.name,
            credential_type=self.credential_type,
            credential_ref=str(token_file),
            access_token=getattr(credentials, "token", None),
            refresh_token=getattr(credentials, "refresh_token", None),
            expires_at=expiry_iso,
            status=status,
            metadata={"client_secret_file": str(client_secret_file)},
        )

    def _load_credentials(self, token_file: Path):
        try:
            from google.oauth2.credentials import Credentials
        except ImportError as exc:
            raise ConnectorError("google drive auth dependencies are not installed") from exc
        try:
            return Credentials.from_authorized_user_file(str(token_file), self.scopes)
        except Exception as exc:
            raise ConnectorError(f"failed to load google drive token file: {exc}") from exc

    def _refresh_credentials(self, credentials) -> None:
        try:
            from google.auth.transport.requests import Request
        except ImportError as exc:
            raise ConnectorError("google drive auth dependencies are not installed") from exc
        try:
            credentials.refresh(Request())
        except Exception as exc:
            raise ConnectorError(f"failed to validate google drive credentials: {exc}") from exc

    def _write_credentials(self, token_file: Path, credentials) -> None:
        try:
            token_file.write_text(credentials.to_json(), encoding="utf-8")
        except Exception as exc:
            raise ConnectorError(f"failed to update google drive token file: {exc}") from exc

    def _ensure_drive_scope(self, token_file: Path) -> None:
        try:
            payload = json.loads(token_file.read_text(encoding="utf-8"))
        except Exception:
            return
        scopes = payload.get("scopes")
        if scopes and self.scopes[0] not in scopes:
            raise ConnectorError(
                "google drive token does not include drive.readonly; please re-import the shared token.json with both Gmail and Google Drive readonly scopes"
            )


class AsanaStaticTokenProvider(BaseCredentialProvider):
    """Validate a static Asana PAT while keeping the token itself outside the database."""
    credential_type = "static_token"
    validation_endpoint = "https://app.asana.com/api/1.0/users/me"

    def is_configured(self, connector) -> bool:
        return bool(connector.config.get("access_token"))

    def prepare(self, connector, existing_record: dict[str, Any] | None = None) -> AuthContext:
        """Validate the configured PAT and return a normalized auth context."""
        access_token = sanitize_text(str(connector.config.get("access_token", ""))).strip()
        if not access_token:
            raise ConnectorError("asana access token is not configured")

        metadata: dict[str, Any] = {"token_hint": self._mask_token(access_token)}
        status = "valid"
        last_error = None

        if self.settings.auth_validate_remote and not self._recently_validated(existing_record):
            metadata["profile"] = self._validate_remote(
                access_token,
                timeout_seconds=int(connector.config.get("request_timeout_seconds", 30)),
            )
        elif self._recently_validated(existing_record):
            metadata["validation"] = "cached"
        else:
            metadata["validation"] = "skipped"

        connector.config["auth_validated_at"] = utc_now().isoformat()
        return AuthContext(
            integration_id=connector.name,
            credential_type=self.credential_type,
            credential_ref="env:ASANA_ACCESS_TOKEN",
            status=status,
            last_error=last_error,
            metadata=metadata,
        )

    def _mask_token(self, token: str) -> str:
        token = token.strip()
        if len(token) <= 8:
            return "*" * len(token)
        return f"{token[:4]}...{token[-4:]}"

    def _validate_remote(self, access_token: str, timeout_seconds: int) -> dict[str, Any]:
        req = request.Request(
            self.validation_endpoint,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with request.urlopen(req, timeout=timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.reason
            try:
                payload = json.loads(exc.read().decode("utf-8"))
                errors = payload.get("errors") or []
                message = "; ".join(item.get("message", "") for item in errors if item.get("message"))
                if message:
                    detail = message
            except Exception:
                pass
            raise ConnectorError(f"asana auth validation failed: {exc.code} {detail}") from exc
        except error.URLError as exc:
            raise ConnectorError(f"asana auth validation failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise ConnectorError("asana auth validation timed out") from exc
        except json.JSONDecodeError as exc:
            raise ConnectorError(f"asana auth validation returned invalid json: {exc}") from exc

        user = payload.get("data") or {}
        return {
            "gid": user.get("gid"),
            "name": user.get("name"),
            "email": user.get("email"),
        }


def default_provider_registry() -> dict[str, BaseCredentialProvider]:
    """Build the default connector-to-provider mapping for the input layer."""
    return {
        "gmail": GmailOAuthProvider(),
        "google_drive": GoogleDriveOAuthProvider(),
        "asana": AsanaStaticTokenProvider(),
    }
