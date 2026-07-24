"""Gmail API delivery adapter for reviewed reply drafts."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from common.config import load_gmail_settings
from common.utils import utc_now
from input_layer.connectors.gmail import GmailAPIProvider
from input_layer.connectors.base import ConnectorError


class GmailReplySender:
    """Send reviewed reply drafts through Gmail API and mark the source mail as read."""

    def __init__(self, provider_factory: Callable[[], GmailAPIProvider] | None = None):
        self.settings = load_gmail_settings()
        self.provider_factory = provider_factory or self._build_provider

    def _build_provider(self) -> GmailAPIProvider:
        client_secret_file = self.settings.client_secret_file
        token_file = self.settings.token_file
        if not client_secret_file or not token_file:
            raise ConnectorError("gmail oauth files are not configured")
        if not Path(client_secret_file).exists():
            raise ConnectorError(f"gmail client secret file does not exist: {client_secret_file}")
        if not Path(token_file).exists():
            raise ConnectorError(f"gmail token file does not exist: {token_file}")
        GmailAPIProvider.ensure_reply_capabilities(token_file)
        return GmailAPIProvider.from_config(
            {
                "client_secret_file": client_secret_file,
                "token_file": token_file,
            }
        )

    def send(self, draft: dict) -> dict:
        updated = dict(draft)
        try:
            provider = self.provider_factory()
            response = provider.send_reply(
                gmail_message_id=str(draft.get("gmail_message_id", "")).strip(),
                gmail_thread_id=str(draft.get("gmail_thread_id", "")).strip(),
                to_email=str(draft.get("sender_email", "")).strip(),
                subject=str(draft.get("subject", "")).strip(),
                body=str(draft.get("body", "")),
            )
        except Exception as exc:
            updated["status"] = "send_failed"
            updated["last_error"] = f"{exc.__class__.__name__}: {exc}"
            updated["updated_at"] = utc_now().isoformat()
            return updated

        updated["status"] = "sent"
        updated["sent_at"] = utc_now().isoformat()
        updated["updated_at"] = updated["sent_at"]
        updated["last_error"] = None
        updated["delivery_mode"] = "gmail_reply_api"
        updated["gmail_sent_message_id"] = str(response.get("id", "")).strip()
        updated["gmail_sent_thread_id"] = str(response.get("threadId", "")).strip()
        try:
            provider.mark_message_as_read(str(draft.get("gmail_message_id", "")).strip())
        except Exception as exc:
            updated["last_error"] = f"Reply sent but failed to mark original email as read: {exc}"
        return updated

    def delete_source_message(self, draft: dict) -> dict:
        """Move the original Gmail message to Trash for a reviewed local reply draft."""
        provider = self.provider_factory()
        return provider.trash_message(str(draft.get("gmail_message_id", "")).strip())
