"""Reasoning-layer worker for Gmail unread reply-draft generation."""

from __future__ import annotations

from pathlib import Path

if __package__ in {None, ""}:
    import importlib.util

    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for reasoning_layer.main_gmail_reply")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_gmail_auto_reply_settings
from common.runtime_env import load_standard_env_defaults
from reasoning_layer.automation.gmail_auto_reply_worker import GmailAutoReplyWorker


def main() -> None:
    load_standard_env_defaults()
    settings = load_gmail_auto_reply_settings()
    if not settings.enabled:
        print("Gmail auto reply worker is disabled. Set GMAIL_AUTO_REPLY_ENABLED=true to start it.", flush=True)
        return
    worker = GmailAutoReplyWorker(settings=settings)
    print(
        "Gmail auto reply worker started "
        f"(interval={settings.interval_minutes} minutes, query={settings.query!r})",
        flush=True,
    )
    worker.run_forever()


if __name__ == "__main__":
    main()
