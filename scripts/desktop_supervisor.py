from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

if os.name == "nt":
    CREATE_NO_WINDOW = 0x08000000
else:
    CREATE_NO_WINDOW = 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Skylar desktop runtime supervisor.")
    parser.add_argument("command", choices=("start", "stop", "status", "restart"))
    parser.add_argument("--user-data", default=os.getenv("SKYLAR_USER_DATA_DIR", ""))
    parser.add_argument("--resource-root", default=os.getenv("SKYLAR_RESOURCE_ROOT", ""))
    return parser.parse_args(argv)


def default_user_data_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Skylar"
    if os.name == "nt":
        local_appdata = os.getenv("LOCALAPPDATA")
        if local_appdata:
            return Path(local_appdata) / "Skylar"
    xdg_data_home = os.getenv("XDG_DATA_HOME")
    if xdg_data_home:
        return Path(xdg_data_home) / "Skylar"
    return Path.home() / ".local" / "share" / "Skylar"


def apply_desktop_environment(user_data_dir: Path, resource_root: Path) -> None:
    user_data_dir.mkdir(parents=True, exist_ok=True)
    secrets_dir = user_data_dir / "secrets"
    data_dir = user_data_dir / "data"
    logs_dir = data_dir / "formal-runtime"
    secrets_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    os.environ.setdefault("SKYLAR_PACKAGED", "1")
    os.environ.setdefault("AGENT_ANALYSIS_APP_NAME", "Skylar")
    os.environ.setdefault("SKYLAR_USER_DATA_DIR", str(user_data_dir))
    os.environ.setdefault("SKYLAR_RESOURCE_ROOT", str(resource_root))
    os.environ.setdefault("AGENT_ANALYSIS_SECRETS_DIR", str(secrets_dir))
    os.environ.setdefault("APP_DATA_DIR", str(data_dir))
    os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6380/15")
    os.environ.setdefault("PREFER_REDIS", "true")
    os.environ.setdefault("PYTHONPATH", str(resource_root))
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    os.environ.setdefault("PYTHONUTF8", "1")

    redis_bin = bundled_redis_binary(resource_root)
    if redis_bin is not None:
        validate_bundled_redis(redis_bin)
        os.environ.setdefault("REDIS_SERVER_BIN", str(redis_bin))

    load_desktop_setup_env(secrets_dir)

    # Packaged installs should be safe before first-run setup is complete.
    os.environ.setdefault("GMAIL_AUTO_TODO_ENABLED", "false")
    os.environ.setdefault("GMAIL_AUTO_REPLY_ENABLED", "false")
    os.environ.setdefault("GMAIL_AUTO_DOC_ENABLED", "false")


def load_desktop_setup_env(secrets_dir: Path) -> None:
    """Load user-saved desktop setup values before packaged safety defaults."""
    env_file = secrets_dir / "agent-analysis.env"
    try:
        lines = env_file.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return

    file_env_keys = {
        "GMAIL_CLIENT_SECRET_FILE",
        "GMAIL_TOKEN_FILE",
        "GOOGLE_DRIVE_CLIENT_SECRET_FILE",
        "GOOGLE_DRIVE_TOKEN_FILE",
    }
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, raw_value = stripped.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        value = parse_env_value(raw_value.strip())
        if key in file_env_keys:
            path = Path(os.path.expandvars(os.path.expanduser(value)))
            if not path.is_absolute():
                value = str((secrets_dir / path).resolve())
        os.environ[key] = value


def parse_env_value(value: str) -> str:
    """Parse the env format written by the desktop setup page."""
    if len(value) >= 2 and value[0] == value[-1] == '"':
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return value[1:-1]
        return str(parsed)
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1]
    return value


def bundled_redis_binary(resource_root: Path) -> Path | None:
    runtime_root = resource_root.parent / "runtime" / "redis"
    candidates = (
        runtime_root / "redis-server.exe",
        runtime_root / "redis-server",
        resource_root / "runtime" / "redis" / "redis-server.exe",
        resource_root / "runtime" / "redis" / "redis-server",
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def validate_bundled_redis(redis_bin: Path) -> None:
    """Fail fast if the packaged Redis binary is a broken shim."""
    kwargs = {}
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0
        kwargs = {"creationflags": CREATE_NO_WINDOW, "startupinfo": startupinfo}
    result = subprocess.run(
        [str(redis_bin), "--version"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
        **kwargs,
    )
    output = f"{result.stdout}\n{result.stderr}".strip()
    if result.returncode != 0 or "Cannot find file" in output:
        raise RuntimeError(
            "Packaged Redis is not runnable. Rebuild the desktop runtime with "
            "`npm run desktop:prepare`; if Redis is installed through Chocolatey, "
            "the package must include C:\\ProgramData\\chocolatey\\lib\\redis\\tools, "
            "not C:\\ProgramData\\chocolatey\\bin\\redis-server.exe.\n"
            f"Redis path: {redis_bin}\n"
            f"Output: {output}"
        )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    resource_root = Path(args.resource_root).resolve() if args.resource_root else Path(__file__).resolve().parents[1]
    user_data_dir = Path(args.user_data).resolve() if args.user_data else default_user_data_dir()
    apply_desktop_environment(user_data_dir, resource_root)

    if str(resource_root) not in sys.path:
        sys.path.insert(0, str(resource_root))

    from scripts import formal_stack

    if args.command == "start":
        return formal_stack.main(["restart"])
    if args.command == "restart":
        return formal_stack.main(["restart"])
    if args.command == "stop":
        return formal_stack.main(["stop"])
    return formal_stack.main(["status"])


if __name__ == "__main__":
    raise SystemExit(main())
