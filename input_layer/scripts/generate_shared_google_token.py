from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for generate_shared_google_token.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.local_runtime import configure_utf8_io, local_gmail_secret_root


SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/drive.file",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a shared Google OAuth token.json with Gmail read/send/modify and Google Drive readonly/file scopes."
    )
    default_root = local_gmail_secret_root()
    default_credentials = default_root / "credentials.json" if default_root else None
    default_token = default_root / "token.json" if default_root else None
    parser.add_argument(
        "--credentials-file",
        default=str(default_credentials) if default_credentials else None,
        help="Path to the Google OAuth client credentials.json file.",
    )
    parser.add_argument(
        "--token-file",
        default=str(default_token) if default_token else None,
        help="Path to the token.json file to create or replace.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Local callback port for the temporary OAuth server. Use 0 for an automatic port.",
    )
    return parser.parse_args()


def main() -> None:
    configure_utf8_io()
    args = parse_args()

    credentials_file = Path(args.credentials_file) if args.credentials_file else None
    token_file = Path(args.token_file) if args.token_file else None
    if credentials_file is None or token_file is None:
        raise SystemExit(
            "Could not resolve default Gmail secrets path. Pass --credentials-file and --token-file explicitly."
        )
    if not credentials_file.exists():
        raise SystemExit(f"Google OAuth client file does not exist: {credentials_file}")

    _backup_existing_token(token_file)
    creds = _run_oauth_flow(credentials_file, args.port)
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(creds.to_json(), encoding="utf-8")

    payload = json.loads(token_file.read_text(encoding="utf-8"))
    print(
        json.dumps(
            {
                "token_file": str(token_file),
                "scopes": payload.get("scopes", []),
                "expiry": payload.get("expiry"),
                "client_id": payload.get("client_id"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def _backup_existing_token(token_file: Path) -> None:
    if not token_file.exists():
        return
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = token_file.with_name(f"{token_file.stem}.backup-{timestamp}{token_file.suffix}")
    shutil.copy2(token_file, backup_path)
    print(f"Backed up existing token to: {backup_path}")


def _run_oauth_flow(credentials_file: Path, port: int):
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise SystemExit("google-auth-oauthlib is not installed in the current environment.") from exc

    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_file), SCOPES)
    return flow.run_local_server(port=port)


if __name__ == "__main__":
    main()
