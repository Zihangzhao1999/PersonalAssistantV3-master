from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

if __package__ in {None, ""}:
    repo_root = Path(__file__).resolve().parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))


def _load_formal_stack_module():
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "formal_stack.py"
    spec = importlib.util.spec_from_file_location("scripts.formal_stack", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


formal_stack = _load_formal_stack_module()


class FormalStackTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_parent = Path(__file__).resolve().parents[2] / ".tmp-runtime-env-tests"
        temp_parent.mkdir(parents=True, exist_ok=True)
        self._temp_root = temp_parent / f"formal-stack-tests-{uuid4().hex}"
        self._temp_root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self._temp_root, ignore_errors=True))
        self.process = formal_stack.ManagedProcess(
            key="memory-writer",
            display_name="Memory Writer",
            argv=["python", "-m", "memory_layer.main_writer"],
            cwd=self._temp_root,
            out_log=self._temp_root / "memory-writer.out.log",
            err_log=self._temp_root / "memory-writer.err.log",
            command_patterns=("memory_layer.main_writer",),
        )

    def test_resolve_managed_process_pid_accepts_running_metadata(self):
        with patch.object(formal_stack, "LOG_DIR", self._temp_root):
            formal_stack.write_process_metadata(self.process, 4321)
            with patch.object(formal_stack, "pid_exists", return_value=True), patch.object(
                formal_stack, "pid_matches_process", return_value=True
            ):
                pid, detail = formal_stack.resolve_managed_process_pid(self.process)

        self.assertEqual(pid, 4321)
        self.assertIn("metadata", detail)

    def test_resolve_managed_process_pid_clears_stale_metadata(self):
        with patch.object(formal_stack, "LOG_DIR", self._temp_root):
            formal_stack.write_process_metadata(self.process, 4321)
            with patch.object(formal_stack, "pid_exists", return_value=False):
                pid, detail = formal_stack.resolve_managed_process_pid(self.process)
            metadata_file = formal_stack.metadata_path(self.process)

        self.assertIsNone(pid)
        self.assertIn("stale metadata", detail)
        self.assertFalse(metadata_file.exists())

    def test_print_status_fails_when_workers_are_down(self):
        redis_process = formal_stack.ManagedProcess(
            key="redis",
            display_name="Redis",
            argv=["redis-server"],
            cwd=self._temp_root,
            out_log=self._temp_root / "redis.out.log",
            err_log=self._temp_root / "redis.err.log",
        )
        memory_api = formal_stack.ManagedProcess(
            key="memory",
            display_name="Memory API",
            argv=["python", "-m", "uvicorn"],
            cwd=self._temp_root,
            out_log=self._temp_root / "memory.out.log",
            err_log=self._temp_root / "memory.err.log",
            port=8000,
            health_url="http://127.0.0.1:8000/health",
        )
        reasoning_api = formal_stack.ManagedProcess(
            key="reasoning",
            display_name="Reasoning API",
            argv=["python", "-m", "uvicorn"],
            cwd=self._temp_root,
            out_log=self._temp_root / "reasoning.out.log",
            err_log=self._temp_root / "reasoning.err.log",
            port=8001,
            health_url="http://127.0.0.1:8001/health",
        )
        output_api = formal_stack.ManagedProcess(
            key="output",
            display_name="Output API",
            argv=["python", "-m", "uvicorn"],
            cwd=self._temp_root,
            out_log=self._temp_root / "output.out.log",
            err_log=self._temp_root / "output.err.log",
            port=8002,
            health_url="http://127.0.0.1:8002/health",
        )
        frontend = formal_stack.ManagedProcess(
            key="frontend-dev",
            display_name="Frontend",
            argv=["vite"],
            cwd=self._temp_root,
            out_log=self._temp_root / "frontend.out.log",
            err_log=self._temp_root / "frontend.err.log",
            port=3000,
            health_url="http://127.0.0.1:3000",
        )
        workers = [
            self.process,
            formal_stack.ManagedProcess(
                key="reasoning-event",
                display_name="Reasoning Event",
                argv=["python", "-m", "reasoning_layer.main_event"],
                cwd=self._temp_root,
                out_log=self._temp_root / "reasoning-event.out.log",
                err_log=self._temp_root / "reasoning-event.err.log",
                command_patterns=("reasoning_layer.main_event",),
            ),
        ]

        with patch.object(formal_stack, "discover_python", return_value="python"), patch.object(
            formal_stack, "discover_redis_server", return_value="redis-server"
        ), patch.object(formal_stack, "redis_process", return_value=redis_process), patch.object(
            formal_stack, "api_processes", return_value=[memory_api, reasoning_api, output_api]
        ), patch.object(formal_stack, "frontend_process", return_value=frontend), patch.object(
            formal_stack, "worker_processes", return_value=workers
        ), patch.object(formal_stack, "redis_runtime_health", return_value=(True, "ping and write probe succeeded")), patch.object(
            formal_stack, "http_is_ok", return_value=True
        ), patch.object(
            formal_stack, "worker_runtime_status", side_effect=[(False, "worker process is not running", None), (False, "worker process is not running", None)]
        ), patch.object(formal_stack, "backlog_targets", return_value=[]):
            status_code = formal_stack.print_status(return_exit_code=True)

        self.assertEqual(status_code, 1)

    def test_print_status_fails_when_redis_is_not_writable(self):
        redis_process = formal_stack.ManagedProcess(
            key="redis",
            display_name="Redis",
            argv=["redis-server"],
            cwd=self._temp_root,
            out_log=self._temp_root / "redis.out.log",
            err_log=self._temp_root / "redis.err.log",
        )
        memory_api = formal_stack.ManagedProcess(
            key="memory",
            display_name="Memory API",
            argv=["python", "-m", "uvicorn"],
            cwd=self._temp_root,
            out_log=self._temp_root / "memory.out.log",
            err_log=self._temp_root / "memory.err.log",
            port=8000,
            health_url="http://127.0.0.1:8000/health",
        )
        reasoning_api = formal_stack.ManagedProcess(
            key="reasoning",
            display_name="Reasoning API",
            argv=["python", "-m", "uvicorn"],
            cwd=self._temp_root,
            out_log=self._temp_root / "reasoning.out.log",
            err_log=self._temp_root / "reasoning.err.log",
            port=8001,
            health_url="http://127.0.0.1:8001/health",
        )
        output_api = formal_stack.ManagedProcess(
            key="output",
            display_name="Output API",
            argv=["python", "-m", "uvicorn"],
            cwd=self._temp_root,
            out_log=self._temp_root / "output.out.log",
            err_log=self._temp_root / "output.err.log",
            port=8002,
            health_url="http://127.0.0.1:8002/health",
        )
        frontend = formal_stack.ManagedProcess(
            key="frontend-dev",
            display_name="Frontend",
            argv=["vite"],
            cwd=self._temp_root,
            out_log=self._temp_root / "frontend.out.log",
            err_log=self._temp_root / "frontend.err.log",
            port=3000,
            health_url="http://127.0.0.1:3000",
        )

        with patch.object(formal_stack, "discover_python", return_value="python"), patch.object(
            formal_stack, "discover_redis_server", return_value="redis-server"
        ), patch.object(formal_stack, "redis_process", return_value=redis_process), patch.object(
            formal_stack, "api_processes", return_value=[memory_api, reasoning_api, output_api]
        ), patch.object(formal_stack, "frontend_process", return_value=frontend), patch.object(
            formal_stack, "worker_processes", return_value=[]
        ), patch.object(
            formal_stack, "redis_runtime_health", return_value=(False, "write probe failed: MISCONF")
        ), patch.object(
            formal_stack, "http_is_ok", return_value=True
        ), patch.object(
            formal_stack, "backlog_targets", return_value=[]
        ):
            status_code = formal_stack.print_status(return_exit_code=True)

        self.assertEqual(status_code, 1)

    def test_pid_exists_uses_windows_process_lookup(self):
        with patch.object(formal_stack.os, "name", "nt"), patch.object(
            formal_stack.subprocess, "run", return_value=SimpleNamespace(returncode=0)
        ) as run_process, patch.object(formal_stack.os, "kill") as os_kill:
            self.assertTrue(formal_stack.pid_exists(4321))

        run_process.assert_called_once()
        os_kill.assert_not_called()

    def test_pid_exists_returns_false_when_windows_process_lookup_misses(self):
        with patch.object(formal_stack.os, "name", "nt"), patch.object(
            formal_stack.subprocess, "run", return_value=SimpleNamespace(returncode=1)
        ), patch.object(formal_stack.os, "kill") as os_kill:
            self.assertFalse(formal_stack.pid_exists(4321))

        os_kill.assert_not_called()

    def test_start_process_hides_windows_console_window(self):
        with patch.object(formal_stack.os, "name", "nt"), patch.object(
            formal_stack.subprocess, "Popen", return_value=SimpleNamespace(pid=4321)
        ) as popen:
            formal_stack.start_process(self.process, {})

        kwargs = popen.call_args.kwargs
        self.assertTrue(kwargs["creationflags"] & formal_stack.CREATE_NO_WINDOW)
        self.assertTrue(kwargs["creationflags"] & formal_stack.CREATE_NEW_PROCESS_GROUP)
        self.assertIsNotNone(kwargs["startupinfo"])

    def test_discover_python_prefers_py_bin_over_everything_else(self):
        explicit_python = self._temp_root / "custom-python"
        explicit_python.write_text("", encoding="utf-8")
        virtual_env = self._temp_root / "venv"
        (virtual_env / "bin").mkdir(parents=True)
        (virtual_env / "bin" / "python").write_text("", encoding="utf-8")
        conda_env = self._temp_root / "conda"
        (conda_env / "bin").mkdir(parents=True)
        (conda_env / "bin" / "python").write_text("", encoding="utf-8")

        with patch.dict(
            os.environ,
            {
                "PYTHON_BIN": str(explicit_python),
                "VIRTUAL_ENV": str(virtual_env),
                "CONDA_PREFIX": str(conda_env),
            },
            clear=False,
        ), patch.object(formal_stack, "REPO_ROOT", self._temp_root), patch.object(
            sys, "executable", str(conda_env / "bin" / "python")
        ):
            self.assertEqual(formal_stack.discover_python(), str(explicit_python))

    def test_discover_python_prefers_virtual_env_over_conda(self):
        virtual_env = self._temp_root / "venv"
        (virtual_env / "bin").mkdir(parents=True)
        virtual_python = virtual_env / "bin" / "python"
        virtual_python.write_text("", encoding="utf-8")
        conda_env = self._temp_root / "conda"
        (conda_env / "bin").mkdir(parents=True)
        (conda_env / "bin" / "python").write_text("", encoding="utf-8")

        with patch.dict(
            os.environ,
            {"PYTHON_BIN": "", "VIRTUAL_ENV": str(virtual_env), "CONDA_PREFIX": str(conda_env)},
            clear=False,
        ), patch.object(formal_stack, "REPO_ROOT", self._temp_root), patch.object(sys, "executable", ""):
            self.assertEqual(formal_stack.discover_python(), str(virtual_python))

    def test_discover_python_prefers_repo_dot_venv_over_conda(self):
        repo_venv_python = self._temp_root / ".venv" / "bin" / "python"
        repo_venv_python.parent.mkdir(parents=True)
        repo_venv_python.write_text("", encoding="utf-8")
        conda_env = self._temp_root / "conda"
        (conda_env / "bin").mkdir(parents=True)
        (conda_env / "bin" / "python").write_text("", encoding="utf-8")

        with patch.dict(
            os.environ,
            {"PYTHON_BIN": "", "VIRTUAL_ENV": "", "CONDA_PREFIX": str(conda_env)},
            clear=False,
        ), patch.object(formal_stack, "REPO_ROOT", self._temp_root), patch.object(sys, "executable", ""):
            self.assertEqual(formal_stack.discover_python(), str(repo_venv_python))

    def test_worker_processes_include_gmail_auto_todo_when_enabled(self):
        with patch.object(
            formal_stack, "load_gmail_auto_todo_settings", return_value=SimpleNamespace(enabled=True)
        ), patch.object(
            formal_stack, "load_gmail_auto_reply_settings", return_value=SimpleNamespace(enabled=False)
        ):
            workers = formal_stack.worker_processes("python")

        self.assertTrue(any(worker.key == "gmail-auto-todo" for worker in workers))

    def test_worker_processes_include_gmail_auto_reply_when_enabled(self):
        with patch.object(
            formal_stack, "load_gmail_auto_todo_settings", return_value=SimpleNamespace(enabled=False)
        ), patch.object(
            formal_stack, "load_gmail_auto_reply_settings", return_value=SimpleNamespace(enabled=True)
        ):
            workers = formal_stack.worker_processes("python")

        self.assertTrue(any(worker.key == "gmail-auto-reply" for worker in workers))

    def test_start_frontend_falls_back_to_static_server_when_dev_server_is_unreachable(self):
        dev_process = formal_stack.ManagedProcess(
            key="frontend-dev",
            display_name="Frontend Dev Server",
            argv=["vite"],
            cwd=self._temp_root,
            out_log=self._temp_root / "frontend-dev.out.log",
            err_log=self._temp_root / "frontend-dev.err.log",
            port=3000,
            health_url="http://127.0.0.1:3000",
        )
        static_process = formal_stack.ManagedProcess(
            key="frontend-static",
            display_name="Frontend Static Server",
            argv=["python", "-m", "http.server", "3000"],
            cwd=self._temp_root,
            out_log=self._temp_root / "frontend-static.out.log",
            err_log=self._temp_root / "frontend-static.err.log",
            port=3000,
            health_url="http://127.0.0.1:3000",
        )

        with patch.object(formal_stack, "is_port_listening", return_value=False), patch.object(
            formal_stack, "frontend_start_candidates", return_value=[dev_process, static_process]
        ), patch.object(formal_stack, "start_process") as start_process, patch.object(
            formal_stack, "process_env", return_value={}
        ), patch.object(
            formal_stack, "wait_for_http", side_effect=[False, True]
        ), patch.object(formal_stack, "stop_process") as stop_process, patch.object(
            formal_stack, "kill_processes_on_port"
        ), patch.object(
            formal_stack, "wait_for_ports_to_close"
        ):
            formal_stack.start_frontend()

        self.assertEqual(start_process.call_args_list[0].args[0], dev_process)
        self.assertEqual(start_process.call_args_list[1].args[0], static_process)
        stop_process.assert_called_once_with(dev_process)

    def test_frontend_static_process_uses_repo_static_server_entrypoint(self):
        python = str(self._temp_root / "python.exe")
        with patch.object(formal_stack, "REPO_ROOT", self._temp_root), patch.object(
            formal_stack, "FRONTEND_ROOT", self._temp_root / "output_layer" / "frontend"
        ), patch.object(
            formal_stack, "FRONTEND_DIST", self._temp_root / "output_layer" / "frontend" / "dist"
        ):
            process = formal_stack.frontend_static_process(python)

        self.assertEqual(process.argv[0], python)
        self.assertEqual(process.argv[1], str(self._temp_root / "scripts" / "static_frontend_server.py"))
        self.assertEqual(
            process.argv[2:],
            [
                "--host",
                formal_stack.DEFAULT_HOST,
                "--port",
                "3000",
                "--root",
                str(self._temp_root / "output_layer" / "frontend" / "dist"),
            ],
        )
        self.assertEqual(process.cwd, self._temp_root)

    def test_frontend_process_prefers_static_metadata_on_windows(self):
        dev_process = formal_stack.ManagedProcess(
            key="frontend-dev",
            display_name="Frontend Dev Server",
            argv=["vite"],
            cwd=self._temp_root,
            out_log=self._temp_root / "frontend-dev.out.log",
            err_log=self._temp_root / "frontend-dev.err.log",
            port=3000,
            health_url="http://127.0.0.1:3000",
        )
        static_process = formal_stack.ManagedProcess(
            key="frontend-static",
            display_name="Frontend Static Server",
            argv=["python", "-m", "http.server", "3000"],
            cwd=self._temp_root,
            out_log=self._temp_root / "frontend-static.out.log",
            err_log=self._temp_root / "frontend-static.err.log",
            port=3000,
            health_url="http://127.0.0.1:3000",
        )

        with patch.object(formal_stack, "frontend_known_processes", return_value=[dev_process, static_process]), patch.object(
            formal_stack, "read_pid", side_effect=[None, 4321]
        ), patch.object(formal_stack.os, "name", "nt"):
            process = formal_stack.frontend_process()

        self.assertEqual(process.key, "frontend-static")

    def test_redis_process_uses_project_port_and_disables_persistence(self):
        redis_server = str(self._temp_root / "redis-server")
        with patch.dict(os.environ, {"REDIS_URL": "redis://127.0.0.1:6380/15"}, clear=False):
            process = formal_stack.redis_process(redis_server)

        self.assertEqual(
            process.argv,
            [
                redis_server,
                "--bind",
                "127.0.0.1",
                "--port",
                "6380",
                "--save",
                "",
                "--appendonly",
                "no",
            ],
        )
        self.assertEqual(process.port, 6380)

    def test_ensure_redis_running_rejects_unhealthy_external_redis_on_project_port(self):
        with patch.dict(os.environ, {"REDIS_URL": "redis://127.0.0.1:6380/15"}, clear=False), patch.object(
            formal_stack, "redis_runtime_health", return_value=(False, "write probe failed: MISCONF")
        ), patch.object(
            formal_stack, "discover_redis_server", return_value="redis-server"
        ), patch.object(
            formal_stack, "resolve_managed_process_pid", return_value=(None, "worker process is not running")
        ), patch.object(
            formal_stack, "is_port_listening", return_value=True
        ):
            with self.assertRaisesRegex(RuntimeError, "not healthy or writable"):
                formal_stack.ensure_redis_running()

    def test_discover_redis_server_checks_macos_homebrew_locations(self):
        target = "/opt/homebrew/bin/redis-server"

        class FakePath:
            def __init__(self, value: str) -> None:
                self.value = value

            def exists(self) -> bool:
                return self.value.replace("\\", "/") == target

            def __str__(self) -> str:
                return self.value

        with patch.object(formal_stack.os, "name", "posix"), patch.dict(
            os.environ, {"REDIS_SERVER_BIN": ""}, clear=False
        ), patch.object(
            formal_stack.shutil, "which", return_value=None
        ), patch.object(
            formal_stack, "Path", FakePath
        ):
            discovered = formal_stack.discover_redis_server()

        self.assertEqual(discovered, target)

    def test_discover_redis_server_resolves_chocolatey_shim_to_tools_binary(self):
        shim = Path(r"C:\ProgramData\chocolatey\bin\redis-server.exe")
        tools = Path(r"C:\ProgramData\chocolatey\lib\redis\tools\redis-server.exe")

        def fake_exists(path: Path) -> bool:
            return path in {shim, tools}

        with patch.object(formal_stack.os, "name", "nt"), patch.dict(
            os.environ, {"REDIS_SERVER_BIN": ""}, clear=False
        ), patch.object(formal_stack.shutil, "which", return_value=str(shim)), patch.object(
            Path, "exists", fake_exists
        ):
            discovered = formal_stack.discover_redis_server()

        self.assertEqual(discovered, str(tools))

if __name__ == "__main__":
    unittest.main()
