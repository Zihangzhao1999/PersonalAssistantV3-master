"""First-run configuration storage for the packaged Skylar desktop app."""

from __future__ import annotations

import json
import os
import secrets
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

from common.runtime_env import configured_secrets_dir, platform_default_secrets_dir

REQUIRED_GOOGLE_SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/drive.file",
)

GMAIL_UNREAD_QUERY_OPTIONS = (
    {"label": "in:inbox category:primary is:unread", "value": "in:inbox category:primary is:unread"},
    {"label": "in:inbox is:unread", "value": "in:inbox is:unread"},
)

EXECUTIVE_MEMORY_GMAIL_QUERY_OPTIONS = (
    {"label": "in:inbox category:primary", "value": "in:inbox category:primary"},
    {"label": "in:inbox", "value": "in:inbox"},
)

DASHSCOPE_MODEL_OPTIONS = (
    {"label": "qwen-plus", "value": "qwen-plus"},
    {"label": "qwen-turbo", "value": "qwen-turbo"},
    {"label": "qwen-max", "value": "qwen-max"},
)

DESKTOP_SETUP_FIELDS = (
    {
        "key": "ASANA_ACCESS_TOKEN",
        "label": "Asana personal access token",
        "module": "asana",
        "required": True,
        "secret": True,
        "kind": "password",
    },
    {
        "key": "GMAIL_AUTO_TODO_ASANA_PROJECT_NAME",
        "label": "Gmail to Asana project name",
        "module": "asana",
        "required": True,
        "secret": False,
        "kind": "text",
    },
    {
        "key": "ASANA_REQUEST_TIMEOUT_SECONDS",
        "label": "Asana request timeout seconds",
        "module": "asana",
        "required": False,
        "secret": False,
        "kind": "number",
    },
    {
        "key": "DASHSCOPE_API_KEY",
        "label": "LLM API Key",
        "module": "llm",
        "required": True,
        "secret": True,
        "kind": "password",
    },
    {
        "key": "DASHSCOPE_MODEL",
        "label": "LLM Model",
        "module": "llm",
        "required": False,
        "secret": False,
        "kind": "select",
        "options": list(DASHSCOPE_MODEL_OPTIONS),
    },
    {
        "key": "GOOGLE_DRIVE_FOLDER_NAME",
        "label": "Google Drive folder name",
        "module": "google",
        "required": True,
        "secret": False,
        "kind": "text",
    },
    {
        "key": "GMAIL_QUERY",
        "label": "Gmail input query",
        "module": "google",
        "required": False,
        "secret": False,
        "kind": "select",
        "options": list(GMAIL_UNREAD_QUERY_OPTIONS),
    },
    {
        "key": "EXECUTIVE_MEMORY_GMAIL_QUERY",
        "label": "Executive Memory Gmail query",
        "module": "google",
        "required": False,
        "secret": False,
        "kind": "select",
        "options": list(EXECUTIVE_MEMORY_GMAIL_QUERY_OPTIONS),
    },
    {
        "key": "EXECUTIVE_MEMORY_GMAIL_MAX_RESULTS",
        "label": "Executive Memory Gmail max results",
        "module": "google",
        "required": False,
        "secret": False,
        "kind": "number",
    },
    {
        "key": "GMAIL_AUTO_TODO_QUERY",
        "label": "Gmail to Asana query",
        "module": "automation",
        "required": False,
        "secret": False,
        "kind": "select",
        "options": list(GMAIL_UNREAD_QUERY_OPTIONS),
    },
    {
        "key": "GMAIL_AUTO_REPLY_QUERY",
        "label": "Mail Reply query",
        "module": "automation",
        "required": False,
        "secret": False,
        "kind": "select",
        "options": list(GMAIL_UNREAD_QUERY_OPTIONS),
    },
    {
        "key": "GMAIL_AUTO_DOC_QUERY",
        "label": "Document Generate query",
        "module": "automation",
        "required": False,
        "secret": False,
        "kind": "select",
        "options": list(GMAIL_UNREAD_QUERY_OPTIONS),
    },
    {
        "key": "RSS_FEED_URLS",
        "label": "RSS feed URLs",
        "module": "rss",
        "required": False,
        "secret": False,
        "kind": "textarea",
    },
    {
        "key": "RSS_REQUEST_TIMEOUT_SECONDS",
        "label": "RSS request timeout seconds",
        "module": "rss",
        "required": False,
        "secret": False,
        "kind": "number",
    },
    {
        "key": "GMAIL_AUTO_TODO_ENABLED",
        "label": "Enable Gmail to Asana automation",
        "module": "automation",
        "required": False,
        "secret": False,
        "kind": "boolean",
    },
    {
        "key": "GMAIL_AUTO_REPLY_ENABLED",
        "label": "Enable Mail Reply drafts",
        "module": "automation",
        "required": False,
        "secret": False,
        "kind": "boolean",
    },
    {
        "key": "GMAIL_AUTO_DOC_ENABLED",
        "label": "Enable Gmail document drafts",
        "module": "automation",
        "required": False,
        "secret": False,
        "kind": "boolean",
    },
)

DEFAULT_ENV_VALUES = {
    "GMAIL_CLIENT_SECRET_FILE": "gmail/credentials.json",
    "GMAIL_TOKEN_FILE": "gmail/token.json",
    "GOOGLE_DRIVE_CLIENT_SECRET_FILE": "gmail/credentials.json",
    "GOOGLE_DRIVE_TOKEN_FILE": "gmail/token.json",
    "GMAIL_QUERY": "in:inbox category:primary is:unread",
    "GMAIL_AUTO_TODO_QUERY": "in:inbox category:primary is:unread",
    "GMAIL_AUTO_REPLY_QUERY": "in:inbox category:primary is:unread",
    "GMAIL_AUTO_DOC_QUERY": "in:inbox category:primary is:unread",
    "EXECUTIVE_MEMORY_GMAIL_QUERY": "in:inbox category:primary",
    "EXECUTIVE_MEMORY_GMAIL_MAX_RESULTS": "100",
    "DASHSCOPE_MODEL": "qwen-plus",
    "ASANA_REQUEST_TIMEOUT_SECONDS": "30",
    "RSS_FEED_URLS": "",
    "RSS_REQUEST_TIMEOUT_SECONDS": "15",
    "GMAIL_AUTO_TODO_ENABLED": "false",
    "GMAIL_AUTO_REPLY_ENABLED": "false",
    "GMAIL_AUTO_DOC_ENABLED": "false",
    "GOOGLE_DRIVE_INCLUDE_SHARED_DRIVES": "true",
}


class DesktopSetupStore:
    """Persist desktop first-run setup values in the per-user secrets folder."""

    def __init__(self, secrets_dir: Path | None = None):
        self.secrets_dir = secrets_dir or configured_secrets_dir() or platform_default_secrets_dir() or Path("secrets")
        self.env_file = self.secrets_dir / "agent-analysis.env"
        self.gmail_dir = self.secrets_dir / "gmail"
        self.credentials_file = self.gmail_dir / "credentials.json"
        self.token_file = self.gmail_dir / "token.json"
        self.state_file = self.secrets_dir / "google-oauth-state.json"

    def status(self) -> dict:
        values = self._read_env()
        fields = {field["key"]: self._field_status(field, values) for field in DESKTOP_SETUP_FIELDS}
        google_credentials = self.credentials_file.exists()
        google_token = self._token_has_required_scopes()
        modules = {
            "google": {
                "configured": google_credentials and google_token and fields["GOOGLE_DRIVE_FOLDER_NAME"]["configured"],
                "missing": self._missing_google(fields, google_credentials, google_token),
            },
            "asana": {
                "configured": fields["ASANA_ACCESS_TOKEN"]["configured"]
                and fields["GMAIL_AUTO_TODO_ASANA_PROJECT_NAME"]["configured"],
                "missing": self._missing_from_fields(fields, "asana"),
            },
            "llm": {
                "configured": fields["DASHSCOPE_API_KEY"]["configured"],
                "missing": self._missing_from_fields(fields, "llm"),
            },
            "automation": {
                "configured": True,
                "missing": [],
            },
        }
        setup_complete = all(module["configured"] for key, module in modules.items() if key != "automation")
        return {
            "secrets_dir": str(self.secrets_dir),
            "env_file": str(self.env_file),
            "google_credentials_configured": google_credentials,
            "google_token_configured": google_token,
            "setup_complete": setup_complete,
            "fields": fields,
            "modules": modules,
        }

    def schema(self) -> dict:
        status = self.status()
        return {
            **status,
            "fields": [status["fields"][field["key"]] for field in DESKTOP_SETUP_FIELDS],
            "google_scopes": list(REQUIRED_GOOGLE_SCOPES),
        }

    def save_config(self, payload: dict[str, Any], *, refresh: bool = False) -> dict:
        self._ensure_dirs()
        values = DEFAULT_ENV_VALUES | self._read_env()
        allowed = {field["key"] for field in DESKTOP_SETUP_FIELDS}
        for key, raw_value in payload.items():
            if key not in allowed:
                continue
            value = self._stringify_value(raw_value)
            values[key] = value
            os.environ[key] = value
        self._write_env(values)
        status = self.status()
        if refresh:
            status["refresh_result"] = self.refresh_pipeline()
        return status

    def refresh_pipeline(self) -> dict:
        logs_dir = self._runtime_logs_dir()
        result = {
            "status": "completed",
            "input": None,
            "perception": None,
            "message": "Input and perception refresh completed.",
            "logs": {
                "input": str(logs_dir / "input-oneshot.err.log"),
                "perception": str(logs_dir / "perception-oneshot.err.log"),
            },
        }
        try:
            result["input"] = self._run_refresh_step("input", [sys.executable, "-m", "input_layer.main", "--oneshot"])
            result["perception"] = self._run_refresh_step(
                "perception",
                [sys.executable, "-m", "perception_layer.main", "--oneshot"],
                extra_env={
                    "INPUT_REDIS_URL": os.environ.get("REDIS_URL", "redis://127.0.0.1:6380/15"),
                    "OUTPUT_REDIS_URL": os.environ.get("REDIS_URL", "redis://127.0.0.1:6380/15"),
                },
            )
        except Exception as exc:
            result["status"] = "failed"
            result["message"] = str(exc)
        return result

    def _run_refresh_step(
        self,
        name: str,
        argv: list[str],
        *,
        extra_env: dict[str, str] | None = None,
    ) -> dict:
        logs_dir = self._runtime_logs_dir()
        logs_dir.mkdir(parents=True, exist_ok=True)
        out_log = logs_dir / f"{name}-oneshot.out.log"
        err_log = logs_dir / f"{name}-oneshot.err.log"
        env = os.environ.copy()
        if extra_env:
            env.update(extra_env)
        with out_log.open("ab") as stdout_handle, err_log.open("ab") as stderr_handle:
            stdout_handle.write(f"=== running {name}-oneshot from setup ===\n".encode("utf-8"))
            stderr_handle.write(f"=== running {name}-oneshot from setup ===\n".encode("utf-8"))
            completed = subprocess.run(
                argv,
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                stdout=stdout_handle,
                stderr=stderr_handle,
                check=False,
            )
        step_result = {
            "status": "completed" if completed.returncode == 0 else "failed",
            "returncode": completed.returncode,
            "logs": {"stdout": str(out_log), "stderr": str(err_log)},
        }
        if completed.returncode != 0:
            raise RuntimeError(
                f"{name}-oneshot failed with exit code {completed.returncode}. Check logs: {err_log}"
            )
        return step_result

    def _runtime_logs_dir(self) -> Path:
        app_data_dir = os.getenv("APP_DATA_DIR")
        if app_data_dir:
            return Path(app_data_dir) / "formal-runtime"
        return Path("data") / "formal-runtime"

    def save_google_credentials(self, credentials_json: str) -> dict:
        self._ensure_dirs()
        try:
            parsed = json.loads(credentials_json)
        except json.JSONDecodeError as exc:
            raise ValueError("Google credentials must be valid JSON.") from exc
        if not isinstance(parsed, dict) or not ("installed" in parsed or "web" in parsed):
            raise ValueError("Google credentials JSON must contain an installed or web OAuth client.")
        self.credentials_file.write_text(json.dumps(parsed, indent=2), encoding="utf-8")
        self._protect_file(self.credentials_file)
        values = DEFAULT_ENV_VALUES | self._read_env()
        self._write_env(values)
        for key, value in DEFAULT_ENV_VALUES.items():
            os.environ.setdefault(key, self._resolve_file_env(key, value))
        return self.status()

    def build_google_oauth_url(self, redirect_uri: str) -> dict:
        if not self.credentials_file.exists():
            raise ValueError("Save Google credentials.json before starting OAuth.")
        try:
            from google_auth_oauthlib.flow import Flow
        except ImportError as exc:  # pragma: no cover - optional dependency in tests
            raise RuntimeError("google-auth-oauthlib is not installed.") from exc

        state = secrets.token_urlsafe(24)
        flow = Flow.from_client_secrets_file(
            str(self.credentials_file),
            scopes=list(REQUIRED_GOOGLE_SCOPES),
            redirect_uri=redirect_uri,
        )
        authorization_url, returned_state = flow.authorization_url(
            access_type="offline",
            prompt="consent",
            include_granted_scopes="true",
            state=state,
        )
        state_payload = {"state": returned_state}
        code_verifier = getattr(flow, "code_verifier", None)
        if code_verifier:
            state_payload["code_verifier"] = code_verifier
        self._ensure_dirs()
        self.state_file.write_text(json.dumps(state_payload), encoding="utf-8")
        self._protect_file(self.state_file)
        return {"authorization_url": authorization_url, "state": returned_state}

    def complete_google_oauth(self, *, state: str, code: str, redirect_uri: str) -> Path:
        oauth_state = self._read_oauth_state()
        expected_state = str(oauth_state.get("state", ""))
        if not expected_state or state != expected_state:
            raise ValueError("Google OAuth state is invalid or expired.")
        if not code:
            raise ValueError("Google OAuth callback is missing code.")
        try:
            from google_auth_oauthlib.flow import Flow
        except ImportError as exc:  # pragma: no cover - optional dependency in tests
            raise RuntimeError("google-auth-oauthlib is not installed.") from exc

        flow = Flow.from_client_secrets_file(
            str(self.credentials_file),
            scopes=list(REQUIRED_GOOGLE_SCOPES),
            redirect_uri=redirect_uri,
            code_verifier=str(oauth_state.get("code_verifier", "")) or None,
        )
        flow.fetch_token(code=code)
        self._ensure_dirs()
        self.token_file.write_text(flow.credentials.to_json(), encoding="utf-8")
        self._protect_file(self.token_file)
        try:
            self.state_file.unlink()
        except OSError:
            pass
        values = DEFAULT_ENV_VALUES | self._read_env()
        self._write_env(values)
        return self.token_file

    def _field_status(self, field: dict, values: dict[str, str]) -> dict:
        key = field["key"]
        value = os.getenv(key)
        source = "environment" if value else "local_config" if key in values else "default" if key in DEFAULT_ENV_VALUES else "missing"
        if not value:
            value = values.get(key, DEFAULT_ENV_VALUES.get(key, ""))
        configured = bool(str(value).strip()) if field["kind"] != "boolean" else True
        return {
            **field,
            "source": source,
            "configured": configured,
            "value": value,
        }

    def _missing_google(self, fields: dict, credentials: bool, token: bool) -> list[str]:
        missing = []
        if not credentials:
            missing.append("google_credentials_json")
        if not token:
            missing.append("google_oauth_token")
        missing.extend(self._missing_from_fields(fields, "google"))
        return missing

    def _missing_from_fields(self, fields: dict, module: str) -> list[str]:
        return [
            key
            for key, field in fields.items()
            if field["module"] == module and field["required"] and not field["configured"]
        ]

    def _read_oauth_state(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _token_has_required_scopes(self) -> bool:
        if not self.token_file.exists():
            return False
        try:
            payload = json.loads(self.token_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        raw_scopes = payload.get("scopes") or payload.get("scope") or []
        if isinstance(raw_scopes, str):
            scopes = set(raw_scopes.split())
        else:
            scopes = {str(scope) for scope in raw_scopes}
        return set(REQUIRED_GOOGLE_SCOPES).issubset(scopes) if scopes else True

    def _read_env(self) -> dict[str, str]:
        values: dict[str, str] = {}
        try:
            lines = self.env_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return values
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            values[key.strip()] = self._parse_env_value(value.strip())
        return values

    def _write_env(self, values: dict[str, str]) -> None:
        self._ensure_dirs()
        lines = ["# Skylar desktop local configuration. Do not commit this file."]
        for key in sorted(values):
            value = values[key]
            lines.append(f"{key}={self._format_env_value(value)}")
            os.environ.setdefault(key, self._resolve_file_env(key, value))
        self.env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self._protect_file(self.env_file)

    def _parse_env_value(self, value: str) -> str:
        if len(value) >= 2 and value[0] == value[-1] == '"':
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                return value[1:-1]
            return str(parsed)
        if len(value) >= 2 and value[0] == value[-1] == "'":
            return value[1:-1]
        return value

    def _format_env_value(self, value: str) -> str:
        if any(character in value for character in ("\n", "\r", "#", '"', "'")):
            return json.dumps(value)
        return value

    def _resolve_file_env(self, key: str, value: str) -> str:
        if key not in {
            "GMAIL_CLIENT_SECRET_FILE",
            "GMAIL_TOKEN_FILE",
            "GOOGLE_DRIVE_CLIENT_SECRET_FILE",
            "GOOGLE_DRIVE_TOKEN_FILE",
        }:
            return value
        path = Path(value)
        if path.is_absolute():
            return str(path)
        return str((self.secrets_dir / path).resolve())

    def _ensure_dirs(self) -> None:
        self.secrets_dir.mkdir(parents=True, exist_ok=True)
        self.gmail_dir.mkdir(parents=True, exist_ok=True)

    def _protect_file(self, path: Path) -> None:
        if os.name == "nt":
            return
        try:
            path.chmod(stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass

    def _stringify_value(self, raw_value: Any) -> str:
        if isinstance(raw_value, bool):
            return "true" if raw_value else "false"
        return str(raw_value or "").strip()

def oauth_callback_html(success: bool, message: str) -> str:
    status = "Success" if success else "Unable to complete setup"
    color = "#2f7d4f" if success else "#9b2c2c"
    escaped = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return f"""<!doctype html>
<html>
  <head><meta charset="utf-8"><title>Skylar Google OAuth</title></head>
  <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; margin: 48px;">
    <h1 style="color: {color};">{status}</h1>
    <p>{escaped}</p>
    <p>You can close this browser tab and return to Skylar.</p>
  </body>
</html>"""
