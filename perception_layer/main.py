"""Perception-layer entrypoint with strict formal-model bootstrap semantics."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in {None, ""}:  # pragma: no cover - exercised by direct script execution
    import importlib.util

    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for perception_layer.main")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.runtime_env import load_standard_env_defaults
from perception_layer.model_bootstrap import FormalModelBootstrapError, bootstrap_formal_models
from perception_layer.service import PerceptionLayerService


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI flags for the perception worker."""
    parser = argparse.ArgumentParser(description="Run the perception layer worker.")
    parser.add_argument("--oneshot", action="store_true", help="Process one currently available batch and exit.")
    parser.add_argument("--no-bootstrap", action="store_true", help="Skip formal model bootstrap before starting.")
    return parser.parse_args(argv if argv is not None else [])


def main(argv: list[str] | None = None) -> None:
    """Prepare formal NLP assets, print runtime status, and run the worker."""
    args = _parse_args(argv)
    load_standard_env_defaults()
    if not args.no_bootstrap:
        try:
            bootstrap_formal_models()
        except FormalModelBootstrapError as exc:
            # Formal mode must fail fast instead of silently falling back so operators
            # immediately know that the documented model chain is not ready.
            print(str(exc))
            raise SystemExit(1) from exc
    service = PerceptionLayerService()
    print("Perception runtime summary:")
    print(json.dumps(service.processor.runtime_summary(), ensure_ascii=False, indent=2))
    if args.oneshot:
        processed = service.process_available()
        print(f"Perception layer processed {len(processed)} events")
        return
    print("Perception layer worker started")
    try:
        service.process_forever()
    except KeyboardInterrupt:
        print("Perception layer worker stopped")


if __name__ == "__main__":  # pragma: no cover - exercised by direct script execution
    main(sys.argv[1:])
