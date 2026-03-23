from __future__ import annotations

from pathlib import Path

if __package__ in {None, ""}:
    import importlib.util

    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for output_layer.backend.main")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_output_layer_settings
from common.runtime_env import load_standard_env_defaults
from output_layer.backend.server import app, run_server


def main() -> None:
    load_standard_env_defaults()
    settings = load_output_layer_settings()
    try:
        import uvicorn
    except Exception:
        run_server(host=settings.api_host, port=settings.api_port)
        return
    if app is None:
        run_server(host=settings.api_host, port=settings.api_port)
        return
    uvicorn.run("output_layer.backend.server:app", host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    main()
