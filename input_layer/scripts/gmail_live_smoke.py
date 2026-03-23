from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for gmail_live_smoke.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_gmail_settings
from common.local_runtime import bootstrap_gmail_secrets, configure_utf8_io
from input_layer.connectors.base import ConnectorError
from input_layer.connectors.gmail import GmailConnector


def main() -> None:
    configure_utf8_io()
    bootstrap_gmail_secrets()
    settings = load_gmail_settings()
    if not settings.is_configured:
        raise SystemExit(
            "Gmail OAuth files are not configured. Place credentials in secrets/gmail or set "
            "GMAIL_CLIENT_SECRET_FILE and GMAIL_TOKEN_FILE explicitly."
        )

    connector = GmailConnector(
        client_secret_file=settings.client_secret_file,
        token_file=settings.token_file,
        query=settings.query,
        max_results=settings.max_results,
    )
    try:
        records = connector.fetch_records()
    except ConnectorError as exc:
        raise SystemExit(f"Gmail live smoke failed: {exc}") from exc

    preview = [
        {
            "message_id": record.get("message_id", ""),
            "sender": record.get("sender", ""),
            "subject": record.get("subject", ""),
            "timestamp": record.get("timestamp", ""),
            "body_preview": record.get("body", "")[:180],
        }
        for record in records[:5]
    ]
    print(json.dumps({"count": len(records), "preview": preview}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
