from __future__ import annotations

import os
import sys
from pathlib import Path

from common.runtime_env import (
    load_runtime_environment,
    platform_default_secrets_dir,
    repository_secrets_dir,
)


def configure_utf8_io() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                continue


def bootstrap_gmail_secrets() -> None:
    """Populate Gmail OAuth paths from repo-local or legacy fallback directories."""

    load_runtime_environment()
    for secret_root in iter_local_gmail_secret_roots():
        if not os.getenv("GMAIL_CLIENT_SECRET_FILE"):
            credentials_path = secret_root / "credentials.json"
            if _safe_exists(credentials_path):
                os.environ["GMAIL_CLIENT_SECRET_FILE"] = str(credentials_path)

        if not os.getenv("GMAIL_TOKEN_FILE"):
            token_path = secret_root / "token.json"
            if _safe_exists(token_path):
                os.environ["GMAIL_TOKEN_FILE"] = str(token_path)

        if os.getenv("GMAIL_CLIENT_SECRET_FILE") and os.getenv("GMAIL_TOKEN_FILE"):
            break


def bootstrap_gmail_secrets_from_localappdata() -> None:
    """Backward-compatible alias for the repo-first Gmail bootstrap helper."""

    bootstrap_gmail_secrets()


def local_gmail_secret_root() -> Path | None:
    for secret_root in iter_local_gmail_secret_roots():
        return secret_root
    return None


def iter_local_gmail_secret_roots() -> list[Path]:
    """Return repo-local Gmail secrets first, then fall back to platform secrets."""

    roots: list[Path] = [repository_secrets_dir() / "gmail"]
    platform_root = platform_default_secrets_dir()
    if platform_root is not None:
        roots.append(platform_root / "gmail")

    deduped: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = str(root)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(root)
    return deduped


def _safe_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False
