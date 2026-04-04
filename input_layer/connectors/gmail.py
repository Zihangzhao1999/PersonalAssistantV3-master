from __future__ import annotations

import base64
import html
import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable

from common.utils import sanitize_text

from .base import BaseConnector, ConnectorError


class GmailConnector(BaseConnector):
    SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

    def __init__(self, provider: Any | Callable[[str | None], list[dict]] | None = None, **config):
        super().__init__(name="gmail", source_category="email", config=config)
        self.provider = provider

    def fetch_records(self, cursor: str | None = None) -> list[dict]:
        if self.config.get("auth_valid", True) is False:
            raise ConnectorError("gmail credentials are invalid")
        if self.provider is not None:
            return self._fetch_from_provider(self.provider, cursor)
        if self._has_api_config():
            provider = self._build_provider()
            return self._fetch_from_provider(provider, cursor)
        return list(self.config.get("messages", []))

    def get_message_sender(self, message_id: str) -> str:
        if self.provider is not None and hasattr(self.provider, "get_message_metadata"):
            return self._sender_from_metadata(self.provider.get_message_metadata(message_id))
        if self._has_api_config():
            provider = self._build_provider()
            return self._sender_from_metadata(provider.get_message_metadata(message_id))
        raise ConnectorError("gmail provider does not support sender lookup")

    def _has_api_config(self) -> bool:
        return bool(self.config.get("client_secret_file") and self.config.get("token_file"))

    def _build_provider(self):
        client_secret_file = self.config.get("client_secret_file")
        token_file = self.config.get("token_file")
        if not client_secret_file or not token_file:
            raise ConnectorError("gmail oauth files are not configured")
        if not Path(client_secret_file).exists():
            raise ConnectorError(f"gmail client secret file does not exist: {client_secret_file}")
        if not Path(token_file).exists():
            raise ConnectorError(f"gmail token file does not exist: {token_file}")
        return GmailAPIProvider.from_config(self.config)

    def _fetch_from_provider(self, provider, cursor: str | None) -> list[dict]:
        if callable(provider):
            return list(provider(cursor))
        if hasattr(provider, "list_message_refs") and hasattr(provider, "get_message"):
            query = self.config.get("query", "in:inbox")
            max_results = int(self.config.get("max_results", 20))
            message_refs, _ = provider.list_message_refs(cursor=cursor, query=query, max_results=max_results)
            records = []
            for message_ref in message_refs:
                message_id = message_ref.get("id", "")
                if not message_id:
                    continue
                record = self._message_to_record(provider.get_message(message_id))
                if record:
                    records.append(record)
            return records
        if hasattr(provider, "fetch_records"):
            return list(provider.fetch_records(cursor=cursor))
        raise ConnectorError("gmail provider does not support the expected interface")

    def _message_to_record(self, payload: dict[str, Any]) -> dict[str, str] | None:
        payload_body = payload.get("payload") or {}
        headers = self._headers_map(payload_body.get("headers") or [])
        message_id = payload.get("id", "")
        if not message_id:
            return None
        body = self._extract_message_body(payload_body)
        return {
            "message_id": message_id,
            "sender": headers.get("from", ""),
            "receiver": headers.get("to", ""),
            "subject": headers.get("subject", ""),
            "body": body,
            "timestamp": self._resolve_timestamp(headers.get("date"), payload.get("internalDate")),
            "thread_id": payload.get("threadId", ""),
        }

    def _sender_from_metadata(self, payload: dict[str, Any]) -> str:
        payload_body = payload.get("payload") or {}
        headers = self._headers_map(payload_body.get("headers") or [])
        return headers.get("from", "")

    def _headers_map(self, headers: list[dict[str, str]]) -> dict[str, str]:
        mapped: dict[str, str] = {}
        for header in headers:
            name = str(header.get("name", "")).strip().lower()
            value = sanitize_text(header.get("value", "")).strip()
            if name and value and name not in mapped:
                mapped[name] = value
        return mapped

    def _extract_message_body(self, payload: dict[str, Any]) -> str:
        plain_parts: list[str] = []
        html_parts: list[str] = []
        self._collect_body_parts(payload, plain_parts, html_parts)
        for candidate in plain_parts:
            cleaned = sanitize_text(candidate).strip()
            if cleaned:
                return cleaned
        for candidate in html_parts:
            cleaned = self._strip_html(candidate)
            if cleaned:
                return cleaned
        return ""

    def _collect_body_parts(self, part: dict[str, Any], plain_parts: list[str], html_parts: list[str]) -> None:
        mime_type = str(part.get("mimeType", "")).lower()
        body = part.get("body") or {}
        data = body.get("data")
        if data:
            decoded = self._decode_body(data)
            if decoded:
                if mime_type == "text/plain":
                    plain_parts.append(decoded)
                elif mime_type == "text/html":
                    html_parts.append(decoded)
        for child in part.get("parts") or []:
            self._collect_body_parts(child, plain_parts, html_parts)

    def _decode_body(self, encoded: str) -> str:
        try:
            padding = "=" * (-len(encoded) % 4)
            raw = base64.urlsafe_b64decode(encoded + padding)
        except Exception:
            return ""
        return raw.decode("utf-8", errors="ignore")

    def _strip_html(self, value: str) -> str:
        text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", value)
        text = re.sub(r"(?s)<[^>]+>", " ", text)
        text = html.unescape(text)
        text = re.sub(r"\s+", " ", text)
        return sanitize_text(text).strip()

    def _resolve_timestamp(self, header_date: str | None, internal_date: str | None) -> str:
        if header_date:
            try:
                parsed = parsedate_to_datetime(header_date)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return parsed.astimezone(timezone.utc).isoformat()
            except (TypeError, ValueError, IndexError, OverflowError):
                pass
        if internal_date:
            try:
                parsed = datetime.fromtimestamp(int(internal_date) / 1000, tz=timezone.utc)
                return parsed.isoformat()
            except (TypeError, ValueError, OSError):
                pass
        return datetime.now(timezone.utc).isoformat()


class GmailAPIProvider:
    PRIMARY_LABEL = "CATEGORY_PERSONAL"
    NON_PRIMARY_LABELS = {
        "CATEGORY_PROMOTIONS",
        "CATEGORY_SOCIAL",
        "CATEGORY_UPDATES",
        "CATEGORY_FORUMS",
    }

    def __init__(self, service):
        self.service = service

    @classmethod
    def from_config(cls, config: dict[str, Any]):
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise ConnectorError("gmail dependencies are not installed") from exc

        cls._ensure_gmail_scope(config["token_file"])
        scopes = cls._resolve_scopes(config["token_file"], GmailConnector.SCOPES)
        try:
            credentials = Credentials.from_authorized_user_file(config["token_file"], scopes)
        except Exception as exc:
            raise ConnectorError(f"failed to load gmail token file: {exc}") from exc

        try:
            if not credentials.valid:
                if credentials.expired and credentials.refresh_token:
                    credentials.refresh(Request())
                else:
                    raise ConnectorError("gmail token is invalid or expired")
            service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        except ConnectorError:
            raise
        except Exception as exc:
            raise ConnectorError(f"failed to initialize gmail client: {exc}") from exc
        return cls(service)

    @staticmethod
    def _resolve_scopes(token_file: str, default_scopes: list[str]) -> list[str]:
        try:
            payload = json.loads(Path(token_file).read_text(encoding="utf-8"))
        except Exception:
            return list(default_scopes)
        scopes = payload.get("scopes")
        if isinstance(scopes, list) and scopes:
            return [str(scope) for scope in scopes]
        return list(default_scopes)

    @staticmethod
    def _ensure_gmail_scope(token_file: str) -> None:
        try:
            payload = json.loads(Path(token_file).read_text(encoding="utf-8"))
        except Exception:
            return
        scopes = payload.get("scopes")
        if scopes and GmailConnector.SCOPES[0] not in scopes:
            raise ConnectorError(
                "gmail token does not include gmail.readonly; please re-import the shared token.json with both Gmail and Google Drive readonly scopes"
            )

    def list_message_refs(self, cursor: str | None, query: str, max_results: int) -> tuple[list[dict[str, Any]], str | None]:
        try:
            response = (
                self.service.users()
                .messages()
                .list(userId="me", q=query, maxResults=max_results, pageToken=cursor)
                .execute()
            )
        except Exception as exc:
            raise ConnectorError(f"failed to list gmail messages: {exc}") from exc
        return response.get("messages", []), response.get("nextPageToken")

    def get_message(self, message_id: str) -> dict[str, Any]:
        try:
            return (
                self.service.users()
                .messages()
                .get(userId="me", id=message_id, format="full")
                .execute()
            )
        except Exception as exc:
            raise ConnectorError(f"failed to fetch gmail message {message_id}: {exc}") from exc

    def get_message_metadata(self, message_id: str) -> dict[str, Any]:
        try:
            return (
                self.service.users()
                .messages()
                .get(userId="me", id=message_id, format="metadata")
                .execute()
            )
        except Exception as exc:
            raise ConnectorError(f"failed to fetch gmail message metadata {message_id}: {exc}") from exc

    def get_message_label_ids(self, message_id: str) -> set[str]:
        payload = self.get_message_metadata(message_id)
        return {str(label).strip().upper() for label in (payload.get("labelIds") or [])}

    def is_message_unread(self, message_id: str) -> bool:
        return "UNREAD" in self.get_message_label_ids(message_id)

    def is_message_primary(self, message_id: str) -> bool:
        label_ids = self.get_message_label_ids(message_id)
        if self.PRIMARY_LABEL in label_ids:
            return True
        if label_ids & self.NON_PRIMARY_LABELS:
            return False
        return False

    def is_message_unread_and_primary(self, message_id: str) -> bool:
        label_ids = self.get_message_label_ids(message_id)
        return "UNREAD" in label_ids and self.PRIMARY_LABEL in label_ids
