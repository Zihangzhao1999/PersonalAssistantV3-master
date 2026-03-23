"""Memory-layer API entrypoint with FastAPI-first startup semantics."""

from __future__ import annotations

from pathlib import Path

if __package__ in {None, ""}:
    import importlib.util

    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for memory_layer.main_api")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_memory_layer_settings
from common.runtime_env import load_standard_env_defaults
from memory_layer.api.routes import app, run_server

try:
    import uvicorn
except Exception:  # pragma: no cover - optional runtime dependency
    uvicorn = None


def main() -> None:
    """Start the memory query API using FastAPI when the dependency is available."""
    load_standard_env_defaults()
    settings = load_memory_layer_settings()
    if app is not None and uvicorn is not None:
        uvicorn.run(app, host=settings.api_host, port=settings.api_port)
        return
    run_server(host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    main()
