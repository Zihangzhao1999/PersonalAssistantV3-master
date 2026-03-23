"""Reasoning-layer scheduler entrypoint for periodic analysis and report generation."""

from __future__ import annotations

from pathlib import Path

if __package__ in {None, ""}:
    import importlib.util

    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for reasoning_layer.main_schedule")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_reasoning_layer_settings
from common.runtime_env import load_standard_env_defaults

from reasoning_layer.triggers.schedule_trigger import ScheduleTrigger


def main() -> None:
    """Start the periodic reasoning trigger with the configured interval."""
    load_standard_env_defaults()
    settings = load_reasoning_layer_settings()
    trigger = ScheduleTrigger(interval_minutes=settings.schedule_interval_minutes)
    print(f"Reasoning schedule trigger started with interval={settings.schedule_interval_minutes} minutes")
    trigger.run_forever()


if __name__ == "__main__":
    main()
