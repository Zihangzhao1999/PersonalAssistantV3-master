"""Shared bootstrap helper for direct script execution within the repository."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_MARKER_DIRS = (
    "common",
    "input_layer",
    "memory_layer",
    "perception_layer",
    "reasoning_layer",
    "output_layer",
)
REPO_MARKER_FILES = ("run_mvp.py",)


def find_repository_root(start: str | Path) -> Path:
    """Return the repository root by walking upward from a file or directory."""

    resolved = Path(start).resolve()
    current = resolved if resolved.is_dir() else resolved.parent
    for candidate in (current, *current.parents):
        if _is_repository_root(candidate):
            return candidate
    raise RuntimeError(f"Could not locate the agent-analysis repository root from: {resolved}")


def bootstrap_repo_imports(current_file: str | Path, package: str | None = None) -> Path:
    """Ensure the repository root is importable when a module is run as a script."""

    repo_root = find_repository_root(current_file)
    if package in {None, ""} and str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    return repo_root


def _is_repository_root(candidate: Path) -> bool:
    return all((candidate / marker).exists() for marker in REPO_MARKER_DIRS) and all(
        (candidate / marker).exists() for marker in REPO_MARKER_FILES
    )
