from __future__ import annotations

import argparse
import json
import locale
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

if __package__ in {None, ""}:
    import importlib.util

    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for scripts.formal_stack")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_gmail_auto_doc_settings, load_gmail_auto_reply_settings, load_gmail_auto_todo_settings, load_memory_layer_settings
from common.constants import DATA_DIR
from common.runtime_env import load_standard_env_defaults, repository_root

REPO_ROOT = repository_root()
LOG_DIR = DATA_DIR / "formal-runtime"
FRONTEND_ROOT = REPO_ROOT / "output_layer" / "frontend"
FRONTEND_DIST = FRONTEND_ROOT / "dist"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_REDIS_PORT = 6380
DEFAULT_REDIS_DB = 15
DEFAULT_REDIS_URL = f"redis://{DEFAULT_HOST}:{DEFAULT_REDIS_PORT}/{DEFAULT_REDIS_DB}"
DEFAULT_FRONTEND_URL = f"http://{DEFAULT_HOST}:3000"
LOCAL_REDIS_HOSTS = {"127.0.0.1", "localhost"}
PYTHON_UTF8_ENV = {
    "PYTHONIOENCODING": "utf-8",
    "PYTHONUTF8": "1",
}

if os.name == "nt":
    CREATE_NO_WINDOW = 0x08000000
    CREATE_NEW_PROCESS_GROUP = 0x00000200
else:
    CREATE_NO_WINDOW = 0
    CREATE_NEW_PROCESS_GROUP = 0


@dataclass(frozen=True)
class ManagedProcess:
    key: str
    display_name: str
    argv: list[str]
    cwd: Path
    out_log: Path
    err_log: Path
    port: int | None = None
    health_url: str | None = None
    command_patterns: tuple[str, ...] = ()


def windows_hidden_subprocess_kwargs() -> dict:
    if os.name != "nt":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = 0
    return {
        "creationflags": CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
        "startupinfo": startupinfo,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cross-platform startup manager for agent-analysis.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    for name in (
        "start",
        "stop",
        "restart",
        "status",
        "start-apis",
        "stop-apis",
        "start-workers",
        "stop-workers",
        "start-frontend",
        "stop-frontend",
        "trigger-input",
        "trigger-perception",
    ):
        subparsers.add_parser(name)

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    ensure_runtime_environment()

    if args.command in {"start", "restart"}:
        return command_restart()
    if args.command == "stop":
        return command_stop()
    if args.command == "status":
        return command_status()
    if args.command == "start-apis":
        return command_start_apis()
    if args.command == "stop-apis":
        return command_stop_apis()
    if args.command == "start-workers":
        return command_start_workers()
    if args.command == "stop-workers":
        return command_stop_workers()
    if args.command == "start-frontend":
        return command_start_frontend()
    if args.command == "stop-frontend":
        return command_stop_frontend()
    if args.command == "trigger-input":
        return command_trigger_input()
    if args.command == "trigger-perception":
        return command_trigger_perception()
    raise RuntimeError(f"Unsupported command: {args.command}")


def ensure_runtime_environment() -> None:
    load_standard_env_defaults()
    os.environ["PYTHONPATH"] = str(REPO_ROOT)
    for key, value in PYTHON_UTF8_ENV.items():
        os.environ.setdefault(key, value)
    ensure_directory(LOG_DIR)


def command_restart() -> int:
    print("Restarting full local stack...")
    stop_project_redis()
    stop_workers()
    stop_frontend()
    stop_apis()

    ensure_redis_running()
    start_apis()
    wait_for_api_health()
    start_workers()
    start_frontend()
    run_input_oneshot()
    run_perception_oneshot()
    wait_for_frontend()
    return print_status(return_exit_code=True)


def command_stop() -> int:
    print("Stopping full local stack...")
    stop_workers()
    stop_frontend()
    stop_apis()
    stop_project_redis()
    return 0


def command_status() -> int:
    return print_status(return_exit_code=True)


def command_start_apis() -> int:
    ensure_redis_running()
    start_apis()
    wait_for_api_health()
    return 0


def command_stop_apis() -> int:
    stop_apis()
    return 0


def command_start_workers() -> int:
    ensure_redis_running()
    start_workers()
    return print_status(return_exit_code=True)


def command_stop_workers() -> int:
    stop_workers()
    return 0


def command_start_frontend() -> int:
    start_frontend()
    wait_for_frontend()
    return 0


def command_stop_frontend() -> int:
    stop_frontend()
    return 0


def command_trigger_input() -> int:
    run_input_oneshot()
    return 0


def command_trigger_perception() -> int:
    run_perception_oneshot()
    return 0


def ensure_redis_running() -> None:
    redis_url, redis_host, redis_port = redis_runtime_target()
    redis_ok, detail = redis_runtime_health(redis_url)
    if redis_ok:
        print(f"Redis is healthy and writable at {redis_url}.")
        return
    if not is_local_redis_runtime(redis_host):
        raise RuntimeError(
            "Configured Redis is not reachable or writable.\n"
            f"  url: {redis_url}\n"
            f"  detail: {detail}"
        )

    redis_server = discover_redis_server()
    if redis_server is None:
        raise RuntimeError(
            "Unable to find a redis-server executable. Set REDIS_SERVER_BIN or install Redis on this machine."
        )

    process = redis_process(redis_server)
    managed_pid, _managed_detail = resolve_managed_process_pid(process)
    if is_port_listening(redis_port, host=redis_host):
        if managed_pid is not None:
            print(f"Redis on {redis_url} is unhealthy; restarting the managed project instance.")
            stop_process(process)
            kill_processes_on_port(redis_port)
            wait_for_ports_to_close((redis_port,), timeout_seconds=10)
        else:
            raise RuntimeError(
                "The configured Redis port is already in use, but the instance is not healthy or writable.\n"
                f"  url: {redis_url}\n"
                f"  detail: {detail}\n"
                f"Resolve the external Redis conflict or set REDIS_URL explicitly."
            )

    start_process(process, process_env())
    if not wait_for_redis(redis_url, timeout_seconds=30):
        raise RuntimeError(
            f"Redis failed to become healthy and writable at {redis_url}. Check logs:\n"
            f"  {process.out_log}\n"
            f"  {process.err_log}"
        )
    print(f"Redis started at {redis_url}.")


def start_apis() -> None:
    python = discover_python()
    assert_python_module(python, "uvicorn")

    for process in api_processes(python):
        if process.port is not None and is_port_listening(process.port):
            print(f"Skipping {process.display_name}; port {process.port} is already listening.")
            continue
        start_process(process, process_env())
        print(f"Started {process.display_name}.")


def start_workers() -> None:
    python = discover_python()
    for process in worker_processes(python):
        existing_pid, detail = resolve_managed_process_pid(process)
        if existing_pid is not None:
            print(f"Skipping {process.display_name}; {detail}.")
            continue
        start_process(process, process_env())
        print(f"Started {process.display_name}.")
    wait_for_workers()


def start_frontend() -> None:
    if is_port_listening(3000):
        print("Skipping Frontend; port 3000 is already listening.")
        return

    attempted: list[ManagedProcess] = []
    for process in frontend_start_candidates():
        start_process(process, process_env())
        print(f"Started {process.display_name}.")
        if wait_for_http(DEFAULT_FRONTEND_URL, timeout_seconds=15):
            return
        attempted.append(process)
        stop_process(process)
        kill_processes_on_port(3000)
        wait_for_ports_to_close((3000,), timeout_seconds=5)
        if process.key == "frontend-dev":
            print("Frontend dev server did not become reachable; falling back to static frontend.")

    details = "\n".join(f"  {process.out_log}\n  {process.err_log}" for process in attempted)
    raise RuntimeError(
        "Frontend failed to become reachable on http://127.0.0.1:3000.\n"
        f"Check logs:\n{details}"
    )


def stop_apis() -> None:
    for process in api_processes(discover_python()):
        stop_process(process)
    for port in (8000, 8001, 8002):
        kill_processes_on_port(port)
    wait_for_ports_to_close((8000, 8001, 8002), timeout_seconds=10)


def stop_workers() -> None:
    processes = worker_processes(discover_python())
    for process in processes:
        stop_process(process)
    patterns = tuple(pattern for process in processes for pattern in process.command_patterns)
    for pid in find_pids_by_patterns(patterns):
        terminate_pid(pid)
    if patterns:
        wait_for_patterns_to_stop(patterns, timeout_seconds=10)


def stop_frontend() -> None:
    for process in frontend_known_processes():
        stop_process(process)
    kill_processes_on_port(3000)
    wait_for_ports_to_close((3000,), timeout_seconds=10)


def stop_project_redis() -> None:
    _redis_url, redis_host, redis_port = redis_runtime_target()
    if not is_local_redis_runtime(redis_host):
        return
    process = redis_process(discover_redis_server())
    if read_pid(process) is None:
        return
    stop_process(process)
    wait_for_ports_to_close((redis_port,), timeout_seconds=10)


def run_input_oneshot() -> None:
    python = discover_python()
    run_oneshot(
        name="input-oneshot",
        argv=[python, "-m", "input_layer.main", "--oneshot"],
        env=process_env(),
    )


def run_perception_oneshot() -> None:
    python = discover_python()
    run_oneshot(
        name="perception-oneshot",
        argv=[python, "-m", "perception_layer.main", "--oneshot"],
        env=process_env(
            {
                "INPUT_REDIS_URL": os.environ["REDIS_URL"],
                "OUTPUT_REDIS_URL": os.environ["REDIS_URL"],
            }
        ),
    )


def wait_for_api_health() -> None:
    failures: list[tuple[str, str]] = []
    for process in api_processes(discover_python()):
        assert process.health_url is not None
        if not wait_for_http(process.health_url, timeout_seconds=60):
            failures.append((process.display_name, process.err_log.as_posix()))
    if failures:
        details = "\n".join(f"  {name}: {log_path}" for name, log_path in failures)
        raise RuntimeError(f"One or more API services failed health checks:\n{details}")


def wait_for_frontend() -> None:
    if not wait_for_http(DEFAULT_FRONTEND_URL, timeout_seconds=60):
        process = frontend_process()
        raise RuntimeError(
            "Frontend failed to become reachable on http://127.0.0.1:3000.\n"
            f"Check logs:\n  {process.out_log}\n  {process.err_log}"
        )


def print_status(return_exit_code: bool = False) -> int:
    python = discover_python()
    worker_process_list = worker_processes(python)
    redis_url, _redis_host, _redis_port = redis_runtime_target()
    redis_ok, redis_detail = redis_runtime_health(redis_url)
    statuses = [
        ("redis", redis_url, redis_ok, redis_process(discover_redis_server()), redis_detail),
        ("memory", "http://127.0.0.1:8000/health", http_is_ok("http://127.0.0.1:8000/health"), api_processes(python)[0]),
        ("reasoning", "http://127.0.0.1:8001/health", http_is_ok("http://127.0.0.1:8001/health"), api_processes(python)[1]),
        ("output", "http://127.0.0.1:8002/health", http_is_ok("http://127.0.0.1:8002/health"), api_processes(python)[2]),
        ("frontend", DEFAULT_FRONTEND_URL, http_is_ok(DEFAULT_FRONTEND_URL), frontend_process()),
    ]
    for process in worker_process_list:
        worker_ok, worker_detail, _ = worker_runtime_status(process)
        statuses.append((process.key, "worker", worker_ok, process, worker_detail))

    print(f"Repository root: {REPO_ROOT}")
    print(f"Runtime logs:    {LOG_DIR}")
    all_ok = True
    critical_names = {"redis", "memory", "reasoning", "output", "frontend"} | {process.key for process in worker_process_list}
    for entry in statuses:
        if len(entry) == 4:
            name, target, ok, process = entry
            detail = ""
        else:
            name, target, ok, process, detail = entry
        state = "ok" if ok else "down"
        print(f"{name:15} {state:4} {target}")
        print(f"  logs: {process.out_log}")
        print(f"        {process.err_log}")
        if detail:
            print(f"  detail: {detail}")
        if not ok and name in critical_names:
            all_ok = False
    for label, stream, group in backlog_targets():
        lag = redis_stream_group_lag(stream, group)
        lag_text = "n/a" if lag is None else str(lag)
        print(f"backlog/{label:8} lag={lag_text:4} {stream} group={group}")

    if return_exit_code:
        return 0 if all_ok else 1
    return 0


def process_env(overrides: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT)
    env.setdefault("REDIS_URL", DEFAULT_REDIS_URL)
    env.setdefault("PREFER_REDIS", "true")
    env.setdefault("INPUT_REDIS_URL", env["REDIS_URL"])
    env.setdefault("OUTPUT_REDIS_URL", env["REDIS_URL"])
    env.setdefault("MEMORY_API_URL", "http://127.0.0.1:8000")
    env.setdefault("REASONING_API_URL", "http://127.0.0.1:8001")
    env.update(PYTHON_UTF8_ENV)
    if overrides:
        env.update(overrides)
    return env


def api_processes(python: str) -> list[ManagedProcess]:
    return [
        ManagedProcess(
            key="memory",
            display_name="Memory API",
            argv=[python, "-m", "uvicorn", "memory_layer.api.routes:app", "--host", DEFAULT_HOST, "--port", "8000"],
            cwd=REPO_ROOT,
            out_log=LOG_DIR / "memory.out.log",
            err_log=LOG_DIR / "memory.err.log",
            port=8000,
            health_url="http://127.0.0.1:8000/health",
        ),
        ManagedProcess(
            key="reasoning",
            display_name="Reasoning API",
            argv=[python, "-m", "uvicorn", "reasoning_layer.api.routes:app", "--host", DEFAULT_HOST, "--port", "8001"],
            cwd=REPO_ROOT,
            out_log=LOG_DIR / "reasoning.out.log",
            err_log=LOG_DIR / "reasoning.err.log",
            port=8001,
            health_url="http://127.0.0.1:8001/health",
        ),
        ManagedProcess(
            key="output",
            display_name="Output API",
            argv=[python, "-m", "uvicorn", "output_layer.backend.server:app", "--host", DEFAULT_HOST, "--port", "8002"],
            cwd=REPO_ROOT,
            out_log=LOG_DIR / "output.out.log",
            err_log=LOG_DIR / "output.err.log",
            port=8002,
            health_url="http://127.0.0.1:8002/health",
        ),
    ]


def worker_processes(python: str) -> list[ManagedProcess]:
    processes = [
        ManagedProcess(
            key="memory-writer",
            display_name="Memory Writer",
            argv=[python, "-m", "memory_layer.main_writer"],
            cwd=REPO_ROOT,
            out_log=LOG_DIR / "memory-writer.out.log",
            err_log=LOG_DIR / "memory-writer.err.log",
            command_patterns=("memory_layer.main_writer",),
        ),
        ManagedProcess(
            key="reasoning-event",
            display_name="Reasoning Event",
            argv=[python, "-m", "reasoning_layer.main_event"],
            cwd=REPO_ROOT,
            out_log=LOG_DIR / "reasoning-event.out.log",
            err_log=LOG_DIR / "reasoning-event.err.log",
            command_patterns=("reasoning_layer.main_event",),
        ),
    ]
    if load_gmail_auto_todo_settings().enabled:
        processes.append(
            ManagedProcess(
                key="gmail-auto-todo",
                display_name="Gmail Auto Todo",
                argv=[python, "-m", "reasoning_layer.main_gmail_asana"],
                cwd=REPO_ROOT,
                out_log=LOG_DIR / "gmail-auto-todo.out.log",
                err_log=LOG_DIR / "gmail-auto-todo.err.log",
                command_patterns=("reasoning_layer.main_gmail_asana",),
            )
        )
    if load_gmail_auto_reply_settings().enabled:
        processes.append(
            ManagedProcess(
                key="gmail-auto-reply",
                display_name="Gmail Auto Reply",
                argv=[python, "-m", "reasoning_layer.main_gmail_reply"],
                cwd=REPO_ROOT,
                out_log=LOG_DIR / "gmail-auto-reply.out.log",
                err_log=LOG_DIR / "gmail-auto-reply.err.log",
                command_patterns=("reasoning_layer.main_gmail_reply",),
            )
        )
    if load_gmail_auto_doc_settings().enabled:
        processes.append(
            ManagedProcess(
                key="gmail-auto-doc",
                display_name="Gmail Auto Doc",
                argv=[python, "-m", "reasoning_layer.main_gmail_auto_doc"],
                cwd=REPO_ROOT,
                out_log=LOG_DIR / "gmail-auto-doc.out.log",
                err_log=LOG_DIR / "gmail-auto-doc.err.log",
                command_patterns=("reasoning_layer.main_gmail_auto_doc",),
            )
        )
    return processes


def frontend_process() -> ManagedProcess:
    processes = frontend_known_processes()
    for process in processes:
        if read_pid(process) is not None:
            return process
    if os.name == "nt":
        static_process = next((process for process in processes if process.key == "frontend-static"), None)
        if static_process is not None:
            return static_process
    if processes:
        return processes[0]
    raise RuntimeError(
        "Unable to configure a frontend process. Install frontend dependencies or build the static frontend bundle."
    )


def frontend_known_processes() -> list[ManagedProcess]:
    processes: list[ManagedProcess] = []
    try:
        processes.append(frontend_dev_process())
    except RuntimeError:
        pass
    if frontend_dist_ready():
        processes.append(frontend_static_process(discover_python()))
    return processes


def frontend_start_candidates() -> list[ManagedProcess]:
    processes = frontend_known_processes()
    dev_process = next((process for process in processes if process.key == "frontend-dev"), None)
    static_process = next((process for process in processes if process.key == "frontend-static"), None)
    ordered: list[ManagedProcess] = []
    if dev_process is not None:
        ordered.append(dev_process)
    if static_process is not None:
        ordered.append(static_process)
    if ordered:
        return ordered
    raise RuntimeError(
        "Unable to configure a frontend process. Run npm install in output_layer/frontend or build the static frontend bundle."
    )


def frontend_dev_process() -> ManagedProcess:
    return ManagedProcess(
        key="frontend-dev",
        display_name="Frontend Dev Server",
        argv=[discover_vite_command(), "--host", DEFAULT_HOST, "--port", "3000"],
        cwd=FRONTEND_ROOT,
        out_log=LOG_DIR / "frontend-dev.out.log",
        err_log=LOG_DIR / "frontend-dev.err.log",
        port=3000,
        health_url=DEFAULT_FRONTEND_URL,
    )


def frontend_static_process(python: str) -> ManagedProcess:
    return ManagedProcess(
        key="frontend-static",
        display_name="Frontend Static Server",
        argv=[
            python,
            str(REPO_ROOT / "scripts" / "static_frontend_server.py"),
            "--host",
            DEFAULT_HOST,
            "--port",
            "3000",
            "--root",
            str(FRONTEND_DIST),
        ],
        cwd=REPO_ROOT,
        out_log=LOG_DIR / "frontend-static.out.log",
        err_log=LOG_DIR / "frontend-static.err.log",
        port=3000,
        health_url=DEFAULT_FRONTEND_URL,
    )


def frontend_dist_ready() -> bool:
    return (FRONTEND_DIST / "index.html").exists()


def redis_process(redis_server: str | None) -> ManagedProcess:
    command = redis_server or discover_redis_server() or "redis-server"
    _redis_url, redis_host, redis_port = redis_runtime_target()
    bind_host = DEFAULT_HOST if redis_host == "localhost" else redis_host
    return ManagedProcess(
        key="redis",
        display_name="Redis",
        argv=[
            command,
            "--bind",
            bind_host,
            "--port",
            str(redis_port),
            "--save",
            "",
            "--appendonly",
            "no",
        ],
        cwd=REPO_ROOT,
        out_log=LOG_DIR / "redis.out.log",
        err_log=LOG_DIR / "redis.err.log",
        port=redis_port,
    )


def discover_python() -> str:
    candidates = [
        os.getenv("PYTHON_BIN"),
        virtualenv_python(),
        str(REPO_ROOT / ".venv" / "Scripts" / "python.exe"),
        str(REPO_ROOT / ".venv" / "bin" / "python"),
        sys.executable,
        conda_python(),
        shutil.which("python3"),
        shutil.which("python"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return str(Path(candidate))
    raise RuntimeError("Unable to find a Python interpreter. Set PYTHON_BIN or activate the correct environment.")


def virtualenv_python() -> str | None:
    virtual_env = os.getenv("VIRTUAL_ENV")
    if not virtual_env:
        return None
    candidates = [
        Path(virtual_env) / "Scripts" / "python.exe",
        Path(virtual_env) / "bin" / "python",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def conda_python() -> str | None:
    conda_prefix = os.getenv("CONDA_PREFIX")
    if not conda_prefix:
        return None
    candidates = [
        Path(conda_prefix) / "python.exe",
        Path(conda_prefix) / "bin" / "python",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def assert_python_module(python: str, module_name: str) -> None:
    result = subprocess.run(
        [python, "-c", f"import {module_name}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
        **windows_hidden_subprocess_kwargs(),
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Python interpreter '{python}' cannot import '{module_name}'. Activate the correct environment or set PYTHON_BIN."
        )


def discover_vite_command() -> str:
    candidates = [
        FRONTEND_ROOT / "node_modules" / ".bin" / "vite.cmd",
        FRONTEND_ROOT / "node_modules" / ".bin" / "vite",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    raise RuntimeError(
        "Unable to find the local Vite executable. Run npm install in output_layer/frontend first."
    )


def discover_redis_server() -> str | None:
    candidates: list[str | None] = [os.getenv("REDIS_SERVER_BIN"), shutil.which("redis-server")]
    if os.name == "nt":
        candidates.append(r"C:\ProgramData\chocolatey\bin\redis-server.exe")
    else:
        candidates.extend(("/opt/homebrew/bin/redis-server", "/usr/local/bin/redis-server"))
    for candidate in candidates:
        redis_server = resolve_redis_server_binary(candidate)
        if redis_server:
            return str(redis_server)
    return None


def resolve_redis_server_binary(candidate: str | None) -> Path | None:
    """Resolve redis-server to the real executable, not a Chocolatey shim."""
    if not candidate:
        return None
    path = Path(candidate)
    if not path.exists():
        return None
    if os.name == "nt" and is_chocolatey_redis_shim(path):
        resolved = chocolatey_tools_redis_server(path)
        if resolved.exists():
            return resolved
    return path


def is_chocolatey_redis_shim(path: Path) -> bool:
    normalized = str(path).replace("/", "\\").lower()
    return normalized.endswith(r"\chocolatey\bin\redis-server.exe")


def chocolatey_tools_redis_server(path: Path) -> Path:
    parts = list(path.parts)
    lower_parts = [part.lower() for part in parts]
    try:
        chocolatey_index = lower_parts.index("chocolatey")
    except ValueError:
        return path
    root = Path(*parts[: chocolatey_index + 1])
    return root / "lib" / "redis" / "tools" / "redis-server.exe"


def metadata_path(process: ManagedProcess) -> Path:
    return LOG_DIR / f"{process.key}.proc.json"


def start_process(process: ManagedProcess, env: dict[str, str]) -> None:
    ensure_directory(process.out_log.parent)
    append_log_header(process.out_log, f"=== starting {process.display_name} ===")
    append_log_header(process.err_log, f"=== starting {process.display_name} ===")
    stdout_handle = process.out_log.open("ab")
    stderr_handle = process.err_log.open("ab")
    try:
        kwargs = {
            "cwd": str(process.cwd),
            "env": env,
            "stdout": stdout_handle,
            "stderr": stderr_handle,
            "stdin": subprocess.DEVNULL,
            "close_fds": True,
        }
        if os.name == "nt":
            kwargs.update(windows_hidden_subprocess_kwargs())
        else:
            kwargs["start_new_session"] = True
        popen = subprocess.Popen(process.argv, **kwargs)
    finally:
        stdout_handle.close()
        stderr_handle.close()
    write_process_metadata(process, popen.pid)


def stop_process(process: ManagedProcess) -> None:
    pid = read_pid(process)
    if pid is not None:
        terminate_pid(pid)
    clear_process_metadata(process)


def read_pid(process: ManagedProcess) -> int | None:
    path = metadata_path(process)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    pid = payload.get("pid")
    if isinstance(pid, int):
        return pid
    if isinstance(pid, str) and pid.isdigit():
        return int(pid)
    return None


def write_process_metadata(process: ManagedProcess, pid: int) -> None:
    payload = {
        "pid": pid,
        "name": process.display_name,
        "argv": process.argv,
        "cwd": str(process.cwd),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    path = metadata_path(process)
    ensure_directory(path.parent)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def clear_process_metadata(process: ManagedProcess) -> None:
    path = metadata_path(process)
    if path.exists():
        path.unlink()


def resolve_managed_process_pid(process: ManagedProcess) -> tuple[int | None, str]:
    pid = read_pid(process)
    if pid is not None:
        if not pid_exists(pid):
            clear_process_metadata(process)
            return None, "stale metadata: pid is no longer running"
        matches = pid_matches_process(pid, process)
        if matches is False:
            clear_process_metadata(process)
            return None, "stale metadata: pid belongs to a different command"
        return pid, f"pid {pid} from metadata is still running"

    if process.command_patterns:
        for candidate_pid in find_pids_by_patterns(process.command_patterns):
            if not pid_exists(candidate_pid):
                continue
            matches = pid_matches_process(candidate_pid, process)
            if matches is False:
                continue
            write_process_metadata(process, candidate_pid)
            return candidate_pid, f"pid {candidate_pid} matched the worker command"

    return None, "worker process is not running"


def redis_runtime_target() -> tuple[str, str, int]:
    redis_url = os.getenv("REDIS_URL", DEFAULT_REDIS_URL)
    parsed = urlparse(redis_url)
    if parsed.scheme and parsed.scheme != "redis":
        raise RuntimeError(f"Unsupported REDIS_URL scheme: {redis_url}")
    host = parsed.hostname or DEFAULT_HOST
    port = parsed.port or DEFAULT_REDIS_PORT
    return redis_url, host, port


def is_local_redis_runtime(host: str) -> bool:
    return host.casefold() in LOCAL_REDIS_HOSTS


def redis_runtime_health(redis_url: str) -> tuple[bool, str]:
    try:
        import redis
    except ImportError:
        return False, "python package 'redis' is not installed"

    try:
        client = redis.Redis.from_url(redis_url, decode_responses=True)
        client.ping()
    except Exception as exc:
        return False, f"ping failed: {exc}"

    probe_key = f"agent-analysis:health:{os.getpid()}:{time.time_ns()}"
    try:
        client.set(probe_key, "1", ex=5)
        client.delete(probe_key)
    except Exception as exc:
        return False, f"write probe failed: {exc}"
    return True, "ping and write probe succeeded"


def wait_for_redis(redis_url: str, timeout_seconds: int) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        ok, _detail = redis_runtime_health(redis_url)
        if ok:
            return True
        time.sleep(0.5)
    return False


def wait_for_workers(timeout_seconds: int = 15, stable_seconds: float = 3.0) -> None:
    failures: list[tuple[str, Path, Path]] = []
    for process in worker_processes(discover_python()):
        if not wait_for_managed_process(process, timeout_seconds=timeout_seconds, stable_seconds=stable_seconds):
            failures.append((process.display_name, process.out_log, process.err_log))
    if failures:
        details = "\n".join(
            f"  {name}:\n    {out_log}\n    {err_log}" for name, out_log, err_log in failures
        )
        raise RuntimeError(f"One or more worker services failed to stay up:\n{details}")


def wait_for_managed_process(
    process: ManagedProcess,
    *,
    timeout_seconds: int = 15,
    stable_seconds: float = 3.0,
) -> bool:
    deadline = time.time() + timeout_seconds
    stable_since: float | None = None
    while time.time() < deadline:
        pid, _detail = resolve_managed_process_pid(process)
        if pid is None:
            stable_since = None
            time.sleep(0.5)
            continue
        if stable_since is None:
            stable_since = time.time()
        elif time.time() - stable_since >= stable_seconds:
            return True
        time.sleep(0.5)
    return False


def worker_runtime_status(process: ManagedProcess) -> tuple[bool, str, int | None]:
    pid, detail = resolve_managed_process_pid(process)
    if pid is None:
        return False, detail, None
    return True, detail, pid


def pid_matches_process(pid: int, process: ManagedProcess) -> bool | None:
    command_line = get_process_command_line(pid)
    if not command_line:
        return None
    normalized_command = normalize_command_line(command_line)
    expected_patterns = tuple(pattern for pattern in process.command_patterns if pattern) or tuple(
        argument for argument in process.argv[1:] if argument
    )
    if not expected_patterns:
        return None
    return any(normalize_command_line(pattern) in normalized_command for pattern in expected_patterns)


def get_process_command_line(pid: int) -> str | None:
    if pid <= 0:
        return None
    if os.name == "nt":
        command = (
            f'$proc = Get-CimInstance Win32_Process -Filter "ProcessId = {pid}" '
            '-ErrorAction SilentlyContinue; '
            'if ($proc -and $proc.CommandLine) { [Console]::Out.Write($proc.CommandLine) }'
        )
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", command],
            capture_output=True,
            check=False,
            **windows_hidden_subprocess_kwargs(),
        )
        if result.returncode != 0:
            return None
        value = decode_local_cli_output(result.stdout).strip()
        return value or None

    ps_command = shutil.which("ps")
    if not ps_command:
        return None
    result = subprocess.run(
        [ps_command, "-p", str(pid), "-o", "command="],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value or None


def normalize_command_line(value: str) -> str:
    return value.casefold().replace("\\", "/").strip()


def decode_local_cli_output(payload: bytes | str | None) -> str:
    """Decode Windows CLI output defensively so localized tools do not break UTF-8 mode."""
    if payload is None:
        return ""
    if isinstance(payload, str):
        return payload
    encodings = [
        locale.getpreferredencoding(False),
        locale.getencoding() if hasattr(locale, "getencoding") else None,
        "utf-8",
        "mbcs",
        "gbk",
        "cp936",
        "latin-1",
    ]
    for encoding in encodings:
        if not encoding:
            continue
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
        except LookupError:
            continue
    return payload.decode("utf-8", errors="ignore")


def backlog_targets() -> list[tuple[str, str, str]]:
    memory_settings = load_memory_layer_settings()
    perception_stream = os.getenv("INPUT_REDIS_STREAM", "stream:organizational_events")
    perception_group = os.getenv("INPUT_CONSUMER_GROUP", "perception_layer")
    return [
        ("perception", perception_stream, perception_group),
        ("memory", memory_settings.input_stream, memory_settings.consumer_group),
    ]


def redis_stream_group_lag(stream: str, group: str) -> int | None:
    redis_url = os.getenv("REDIS_URL", DEFAULT_REDIS_URL)
    try:
        import redis

        client = redis.Redis.from_url(redis_url, decode_responses=True)
        groups = client.xinfo_groups(stream)
    except Exception:
        return None
    for group_info in groups:
        if group_info.get("name") == group:
            lag = group_info.get("lag")
            try:
                return None if lag is None else int(lag)
            except (TypeError, ValueError):
                return None
    return None


def run_oneshot(name: str, argv: list[str], env: dict[str, str]) -> None:
    out_log = LOG_DIR / f"{name}.out.log"
    err_log = LOG_DIR / f"{name}.err.log"
    append_log_header(out_log, f"=== running {name} ===")
    append_log_header(err_log, f"=== running {name} ===")
    with out_log.open("ab") as stdout_handle, err_log.open("ab") as stderr_handle:
        result = subprocess.run(
            argv,
            cwd=str(REPO_ROOT),
            env=env,
            stdout=stdout_handle,
            stderr=stderr_handle,
            stdin=subprocess.DEVNULL,
            check=False,
            **windows_hidden_subprocess_kwargs(),
        )
    if result.returncode != 0:
        raise RuntimeError(f"{name} failed. Check logs:\n  {out_log}\n  {err_log}")


def append_log_header(path: Path, message: str) -> None:
    ensure_directory(path.parent)
    with path.open("ab") as handle:
        handle.write((message + "\n").encode("utf-8"))


def is_port_listening(port: int, host: str = DEFAULT_HOST) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def wait_for_port(port: int, timeout_seconds: int) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if is_port_listening(port):
            return True
        time.sleep(0.5)
    return False


def wait_for_http(url: str, timeout_seconds: int) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if http_is_ok(url):
            return True
        time.sleep(1)
    return False


def wait_for_ports_to_close(ports: Iterable[int], timeout_seconds: int) -> None:
    deadline = time.time() + timeout_seconds
    tracked_ports = tuple(ports)
    while time.time() < deadline:
        if not any(is_port_listening(port) for port in tracked_ports):
            return
        time.sleep(0.5)


def wait_for_patterns_to_stop(patterns: Iterable[str], timeout_seconds: int) -> None:
    deadline = time.time() + timeout_seconds
    tracked_patterns = tuple(patterns)
    while time.time() < deadline:
        if not find_pids_by_patterns(tracked_patterns):
            return
        time.sleep(0.5)


def http_is_ok(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return 200 <= response.status < 300
    except Exception:
        return False


def kill_processes_on_port(port: int) -> None:
    for pid in pids_listening_on_port(port):
        terminate_pid(pid)


def pids_listening_on_port(port: int) -> list[int]:
    if os.name == "nt":
        result = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            check=False,
            **windows_hidden_subprocess_kwargs(),
        )
        if result.returncode != 0:
            return []
        pattern = re.compile(rf"^\s*TCP\s+\S+:{port}\s+\S+\s+LISTENING\s+(\d+)\s*$", re.IGNORECASE)
        stdout = decode_local_cli_output(result.stdout)
        return sorted({int(match.group(1)) for line in stdout.splitlines() if (match := pattern.match(line))})

    lsof = shutil.which("lsof")
    if not lsof:
        return []
    result = subprocess.run(
        [lsof, "-ti", f"tcp:{port}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in {0, 1}:
        return []
    return sorted({int(line.strip()) for line in result.stdout.splitlines() if line.strip().isdigit()})


def find_pids_by_patterns(patterns: Iterable[str]) -> list[int]:
    patterns = tuple(patterns)
    if not patterns:
        return []

    if os.name == "nt":
        escaped_patterns = [pattern.replace("'", "''") for pattern in patterns]
        conditions = " -or ".join(f"$_.CommandLine -like '*{pattern}*'" for pattern in escaped_patterns)
        command = (
            "$currentPid = $PID; "
            "Get-CimInstance Win32_Process | "
            "Where-Object { $_.CommandLine -and ("
            f"{conditions}"
            ") -and $_.ProcessId -ne $currentPid } | Select-Object -ExpandProperty ProcessId"
        )
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", command],
            capture_output=True,
            check=False,
            **windows_hidden_subprocess_kwargs(),
        )
        if result.returncode != 0:
            return []
        stdout = decode_local_cli_output(result.stdout)
        return sorted({int(line.strip()) for line in stdout.splitlines() if line.strip().isdigit()})

    pgrep = shutil.which("pgrep")
    if not pgrep:
        return []
    pids: set[int] = set()
    for pattern in patterns:
        result = subprocess.run(
            [pgrep, "-f", pattern],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode not in {0, 1}:
            continue
        for line in result.stdout.splitlines():
            line = line.strip()
            if line.isdigit():
                pids.add(int(line))
    return sorted(pids)


def terminate_pid(pid: int) -> None:
    if pid <= 0:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            **windows_hidden_subprocess_kwargs(),
        )
        return

    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return

    deadline = time.time() + 5
    while time.time() < deadline:
        if not pid_exists(pid):
            return
        time.sleep(0.2)
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            return


def pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                f"$p = Get-Process -Id {pid} -ErrorAction SilentlyContinue; if ($p) {{ exit 0 }} else {{ exit 1 }}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            **windows_hidden_subprocess_kwargs(),
        )
        return result.returncode == 0
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, SystemError):
        return False
    return True


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
