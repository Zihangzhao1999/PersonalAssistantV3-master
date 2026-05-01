"""Cross-platform runtime environment bootstrap for local developer machines."""

from __future__ import annotations

import os
import re
import sys
import json
from pathlib import Path

_LOADED = False
_LOADED_SOURCES: list[str] = []
_REPO_ROOT = Path(__file__).resolve().parent.parent
_RELATIVE_FILE_ENV_KEYS = {
    "GMAIL_CLIENT_SECRET_FILE",
    "GMAIL_TOKEN_FILE",
    "GOOGLE_DRIVE_CLIENT_SECRET_FILE",
    "GOOGLE_DRIVE_TOKEN_FILE",
}

_ENV_ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$")
_POWERSHELL_ASSIGNMENT = re.compile(r"^\s*\$env:([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$")


def load_runtime_environment(force: bool = False) -> list[str]:
    """Load developer secrets from the canonical cross-platform locations.

    Existing process environment variables always win. This loader only fills
    gaps so the same codebase can start from Windows PowerShell, macOS shells,
    or direct Python execution without duplicating bootstrap logic.
    """

    global _LOADED
    if _LOADED and not force:
        return list(_LOADED_SOURCES)

    loaded_sources: list[str] = []
    for candidate in iter_runtime_env_sources():
        if not _safe_path_exists(candidate):
            continue
        if candidate.suffix.lower() == ".env":
            applied = _load_env_file(candidate)
        elif candidate.suffix.lower() == ".ps1":
            applied = _load_powershell_env_file(candidate)
        else:
            applied = 0
        if applied:
            loaded_sources.append(str(candidate))

    _LOADED = True
    _LOADED_SOURCES[:] = loaded_sources
    return list(_LOADED_SOURCES)


def repository_root() -> Path:
    """Return the repository root used by local development helpers."""

    return _REPO_ROOT


def repository_secrets_dir() -> Path:
    """Return the canonical in-repo secrets directory."""

    return repository_root() / "secrets"


def iter_runtime_env_sources() -> list[Path]:
    """Return the supported secrets files in precedence order."""

    sources: list[Path] = [repository_secrets_dir() / "agent-analysis.env"]

    configured_root = configured_secrets_dir()
    if configured_root is not None:
        sources.extend(
            [
                configured_root / "agent-analysis.env",
                configured_root / "load-agent-analysis-secrets.ps1",
            ]
        )

    platform_root = platform_default_secrets_dir()
    if platform_root is not None:
        sources.extend(
            [
                platform_root / "agent-analysis.env",
                platform_root / "load-agent-analysis-secrets.ps1",
            ]
        )

    windows_root = windows_localappdata_secrets_dir()
    if windows_root is not None:
        sources.append(windows_root / "load-agent-analysis-secrets.ps1")

    # Preserve order while deduplicating paths resolved from multiple helpers.
    deduped: list[Path] = []
    seen: set[str] = set()
    for path in sources:
        key = str(path.resolve()) if _safe_path_exists(path) else str(path)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(path)
    return deduped


def configured_secrets_dir() -> Path | None:
    """Return the explicit secrets directory, if the user configured one."""

    value = os.getenv("AGENT_ANALYSIS_SECRETS_DIR")
    if not value:
        return None
    path = Path(os.path.expandvars(os.path.expanduser(value)))
    if path.is_absolute() or _looks_like_windows_drive_path(value):
        return path
    return repository_root() / path


def platform_default_secrets_dir() -> Path | None:
    """Return the conventional per-user secrets directory for the current OS."""

    app_name = platform_app_name()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / app_name / "secrets"
    if os.name == "nt":
        return windows_localappdata_secrets_dir()
    xdg_config_home = os.getenv("XDG_CONFIG_HOME")
    if xdg_config_home:
        return Path(xdg_config_home) / app_name / "secrets"
    return Path.home() / ".config" / app_name / "secrets"


def windows_localappdata_secrets_dir() -> Path | None:
    """Return the legacy Windows secrets directory used by the current project."""

    local_appdata = os.getenv("LOCALAPPDATA")
    if not local_appdata:
        return None
    return Path(local_appdata) / platform_app_name() / "secrets"


def platform_app_name() -> str:
    """Return the per-user app folder name for developer and packaged runs."""

    configured = os.getenv("AGENT_ANALYSIS_APP_NAME")
    if configured:
        return configured
    if os.getenv("SKYLAR_PACKAGED"):
        return "Skylar"
    return "agent-analysis"


def platform_default_data_dir() -> Path | None:
    """Return the default writable data directory for packaged desktop runs."""

    configured = os.getenv("APP_DATA_DIR")
    if configured:
        return Path(os.path.expandvars(os.path.expanduser(configured)))
    if not os.getenv("SKYLAR_PACKAGED"):
        return None
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / platform_app_name() / "data"
    if os.name == "nt":
        local_appdata = os.getenv("LOCALAPPDATA")
        if local_appdata:
            return Path(local_appdata) / platform_app_name() / "data"
    xdg_data_home = os.getenv("XDG_DATA_HOME")
    if xdg_data_home:
        return Path(xdg_data_home) / platform_app_name() / "data"
    return Path.home() / ".local" / "share" / platform_app_name() / "data"


def load_standard_env_defaults() -> None:
    """Apply the cross-layer runtime defaults used by the local development stack."""

    load_runtime_environment()
    reconcile_repository_file_env()
    packaged_data_dir = platform_default_data_dir()
    if packaged_data_dir is not None:
        os.environ.setdefault("APP_DATA_DIR", str(packaged_data_dir))
    os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6380/15")
    os.environ.setdefault("PREFER_REDIS", "true")
    os.environ.setdefault("INPUT_REDIS_URL", os.environ["REDIS_URL"])
    os.environ.setdefault("OUTPUT_REDIS_URL", os.environ["REDIS_URL"])
    os.environ.setdefault("MEMORY_API_URL", "http://127.0.0.1:8000")
    if os.getenv("DASHSCOPE_API_KEY"):
        os.environ.setdefault("ENABLE_QWEN", "true")
        os.environ.setdefault("DASHSCOPE_MODEL", "qwen-plus")


def reconcile_repository_file_env() -> None:
    """Repair broken file-based env vars by re-applying repo-local paths when available.

    Repo-local secrets are the canonical local-development source. Older Windows
    bootstrap flows can leave stale absolute paths in the process environment, so
    this helper only overrides file env vars when the current value is missing or
    points to a path that does not exist anymore.
    """

    repo_env_path = repository_secrets_dir() / "agent-analysis.env"
    if not _safe_path_exists(repo_env_path):
        return

    repo_values = _read_env_assignments(repo_env_path)
    for key in _RELATIVE_FILE_ENV_KEYS:
        raw_value = repo_values.get(key)
        if not raw_value:
            continue
        current_value = os.getenv(key)
        if current_value:
            try:
                if Path(current_value).exists():
                    continue
            except OSError:
                pass
        os.environ[key] = _normalize_loaded_value(key, raw_value, repo_env_path.parent)


def _read_env_assignments(path: Path) -> dict[str, str]:
    assignments: dict[str, str] = {}
    for line in _safe_read_lines(path):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _ENV_ASSIGNMENT.match(stripped)
        if not match:
            continue
        assignments[match.group(1)] = _strip_wrapping_quotes(match.group(2).strip())
    return assignments


def _load_env_file(path: Path) -> int:
    count = 0
    for key, raw_value in _read_env_assignments(path).items():
        if key in os.environ:
            continue
        os.environ[key] = _normalize_loaded_value(key, raw_value, path.parent)
        count += 1
    return count


def _load_powershell_env_file(path: Path) -> int:
    count = 0
    for line in _safe_read_lines(path):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _POWERSHELL_ASSIGNMENT.match(stripped)
        if not match:
            continue
        key = match.group(1)
        if key in os.environ:
            continue
        raw_value = _strip_wrapping_quotes(match.group(2).strip())
        os.environ[key] = _normalize_loaded_value(key, raw_value, path.parent)
        count += 1
    return count


def _safe_read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return []


def _safe_path_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def _strip_wrapping_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] == '"':
        try:
            return str(json.loads(value))
        except json.JSONDecodeError:
            return value[1:-1]
    if len(value) >= 2 and value[0] == value[-1] and value[0] == "'":
        return value[1:-1]
    return value


def _normalize_loaded_value(key: str, value: str, base_dir: Path) -> str:
    if key not in _RELATIVE_FILE_ENV_KEYS or not value:
        return value
    return _resolve_local_file_value(value, base_dir)


def _resolve_local_file_value(value: str, base_dir: Path) -> str:
    expanded = Path(os.path.expandvars(os.path.expanduser(value)))
    if expanded.is_absolute() or _looks_like_windows_drive_path(value):
        return str(expanded)
    return str((base_dir / expanded).resolve())


def _looks_like_windows_drive_path(value: str) -> bool:
    return bool(re.match(r"^[A-Za-z]:[\\/]", value))
