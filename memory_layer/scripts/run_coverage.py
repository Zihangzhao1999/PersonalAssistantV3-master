from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for run_coverage.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from repo_bootstrap import find_repository_root

ROOT = find_repository_root(__file__)


def main() -> None:
    try:
        import coverage
    except ImportError as exc:  # pragma: no cover - runtime guard
        raise SystemExit("coverage is not installed. Install it with `pip install coverage` first.") from exc

    cov = coverage.Coverage(source=["memory_layer"], omit=["*/tests/*", "*/__pycache__/*"])
    cov.start()
    suite = unittest.defaultTestLoader.discover(str(ROOT / "memory_layer" / "tests"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    cov.stop()
    cov.save()
    total = cov.report(show_missing=False)
    print(f"Memory Layer total coverage: {total:.2f}%")

    if not result.wasSuccessful():
        raise SystemExit(1)
    if total < 70.0:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
