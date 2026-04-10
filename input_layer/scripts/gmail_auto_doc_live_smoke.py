from __future__ import annotations

import argparse
import importlib.util
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for gmail_auto_doc_live_smoke.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_gmail_auto_doc_settings
from common.local_runtime import bootstrap_gmail_secrets, configure_utf8_io
from common.runtime_env import load_standard_env_defaults
from reasoning_layer.automation.gmail_auto_doc_worker import GmailAutoDocWorker


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Preview Gmail document auto-generate results (dry run)."
    )
    parser.add_argument(
        "--query",
        default="in:inbox is:unread",
        help="Override the Gmail search query. Defaults to unread inbox mail.",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=10,
        help="Maximum unread Gmail messages to inspect. Defaults to 10.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    configure_utf8_io()
    load_standard_env_defaults()
    bootstrap_gmail_secrets()

    settings = replace(
        load_gmail_auto_doc_settings(),
        enabled=True,
        query=args.query,
        max_results=max(1, int(args.max_results)),
    )
    worker = GmailAutoDocWorker(settings=settings)

    if not worker.gmail_settings.is_configured:
        raise SystemExit(
            "Gmail OAuth files are not configured. Place credentials in secrets/gmail or set "
            "GMAIL_CLIENT_SECRET_FILE and GMAIL_TOKEN_FILE explicitly."
        )

    summary = worker.process_once()
    print(
        "GmailAutoDoc cycle: "
        f"fetched={summary['fetched']} matched={summary['matched']} "
        f"generated={summary['generated']} skipped={summary['skipped']}"
    )
    pending = worker.store.list_pending()
    print(f"Pending drafts in memory: {len(pending)}")
    for draft in pending:
        print(f"  - [{draft.email_ref.get('sender', '')}] {draft.email_ref.get('subject', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
