from __future__ import annotations

import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DESKTOP_RUNTIME = REPO_ROOT / "desktop" / "runtime"
PYTHON_RUNTIME = DESKTOP_RUNTIME / "python"
REDIS_RUNTIME = DESKTOP_RUNTIME / "redis"


def main() -> int:
    DESKTOP_RUNTIME.mkdir(parents=True, exist_ok=True)
    prepare_python_runtime()
    prepare_redis_runtime()
    return 0


def prepare_python_runtime() -> None:
    python_executable = runtime_python()
    if not python_executable.exists():
        print(f"Creating desktop Python runtime at {PYTHON_RUNTIME}...")
        builder = venv.EnvBuilder(with_pip=True, clear=True)
        builder.create(PYTHON_RUNTIME)
    python_executable = runtime_python()
    subprocess.check_call([str(python_executable), "-m", "pip", "install", "--upgrade", "pip"])
    subprocess.check_call([str(python_executable), "-m", "pip", "install", "-r", str(REPO_ROOT / "requirements.txt")])


def prepare_redis_runtime() -> None:
    if REDIS_RUNTIME.exists():
        shutil.rmtree(REDIS_RUNTIME)
    REDIS_RUNTIME.mkdir(parents=True, exist_ok=True)
    redis_server = resolve_redis_server_binary(os.getenv("REDIS_SERVER_BIN") or shutil.which("redis-server"))
    if os.name == "nt" and redis_server is None:
        redis_server = resolve_redis_server_binary(r"C:\ProgramData\chocolatey\bin\redis-server.exe")
    if not redis_server:
        print("Warning: redis-server was not found. Install Redis or set REDIS_SERVER_BIN before packaging.")
        return
    copy_redis_runtime(Path(redis_server))
    validate_redis_runtime()
    print(f"Copied Redis runtime: {runtime_redis_server()}")


def resolve_redis_server_binary(candidate: str | None) -> Path | None:
    """Resolve redis-server to the real executable, not a Chocolatey shim."""
    if not candidate:
        return None
    path = Path(candidate)
    if not path.exists():
        return None
    if os.name == "nt" and is_chocolatey_bin_shim(path):
        resolved = chocolatey_tools_redis_server(path)
        if resolved.exists():
            return resolved
    return path


def is_chocolatey_bin_shim(path: Path) -> bool:
    """Return true for Chocolatey bin shims that depend on ../lib paths."""
    normalized = str(path).replace("/", "\\").lower()
    return normalized.endswith(r"\chocolatey\bin\redis-server.exe")


def chocolatey_tools_redis_server(path: Path) -> Path:
    """Map C:\\ProgramData\\chocolatey\\bin\\redis-server.exe to the real tools binary."""
    parts = list(path.parts)
    lower_parts = [part.lower() for part in parts]
    try:
        chocolatey_index = lower_parts.index("chocolatey")
    except ValueError:
        return path
    root = Path(*parts[: chocolatey_index + 1])
    return root / "lib" / "redis" / "tools" / "redis-server.exe"


def copy_redis_runtime(redis_server: Path) -> None:
    if os.name == "nt":
        source_dir = redis_server.parent
        patterns = ("redis-*.exe", "redis*.conf", "sentinel.conf", "msys-*.dll", "README*.md")
        copied: set[Path] = set()
        for pattern in patterns:
            for item in source_dir.glob(pattern):
                if item.is_file() and item not in copied:
                    shutil.copy2(item, REDIS_RUNTIME / item.name)
                    copied.add(item)
    else:
        target = REDIS_RUNTIME / "redis-server"
        shutil.copy2(redis_server, target)
        target.chmod(0o755)


def validate_redis_runtime() -> None:
    target = runtime_redis_server()
    if not target.exists():
        raise RuntimeError(f"Redis runtime was not copied: {target}")
    result = subprocess.run(
        [str(target), "--version"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    output = f"{result.stdout}\n{result.stderr}".strip()
    if result.returncode != 0 or "Cannot find file" in output:
        raise RuntimeError(
            "Packaged Redis runtime is not executable. If Redis was installed by Chocolatey, "
            "copy C:\\ProgramData\\chocolatey\\lib\\redis\\tools instead of the bin shim.\n"
            f"Command output:\n{output}"
        )


def runtime_redis_server() -> Path:
    return REDIS_RUNTIME / ("redis-server.exe" if os.name == "nt" else "redis-server")


def runtime_python() -> Path:
    if os.name == "nt":
        return PYTHON_RUNTIME / "Scripts" / "python.exe"
    return PYTHON_RUNTIME / "bin" / "python"


if __name__ == "__main__":
    raise SystemExit(main())
