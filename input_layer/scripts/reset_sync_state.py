from __future__ import annotations

"""Reset selected input-layer sync cursors for a one-time visibility refresh."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for reset_sync_state.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.runtime_env import load_standard_env_defaults
from input_layer.sync_engine.sync_manager import SyncManager


DEFAULT_INTEGRATIONS = ["gmail", "asana"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reset selected input-layer sync state entries.")
    parser.add_argument(
        "--integrations",
        nargs="+",
        default=list(DEFAULT_INTEGRATIONS),
        help="Integration ids to reset. Defaults to gmail and asana.",
    )
    return parser.parse_args()


def main() -> None:
    load_standard_env_defaults()
    args = parse_args()
    integrations = [item.strip() for item in args.integrations if item and item.strip()]
    SyncManager().reset_integrations(integrations)
    print(json.dumps({"reset_integrations": integrations}, ensure_ascii=False))


if __name__ == "__main__":
    main()
