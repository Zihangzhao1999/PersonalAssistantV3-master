from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for asana_live_smoke.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_asana_settings
from input_layer.connectors.asana import AsanaConnector
from input_layer.connectors.base import ConnectorError


def main() -> None:
    settings = load_asana_settings()
    if not settings.is_configured:
        raise SystemExit("Asana PAT is not configured. Set ASANA_ACCESS_TOKEN and ASANA_PROJECT_GID first.")

    connector = AsanaConnector(
        access_token=settings.access_token,
        project_gid=settings.project_gid,
        max_results=settings.max_results,
        request_timeout_seconds=settings.request_timeout_seconds,
    )
    try:
        records = connector.fetch_records()
    except ConnectorError as exc:
        raise SystemExit(f"Asana live smoke failed: {exc}") from exc

    preview = [
        {
            "task_id": record.get("task_id", ""),
            "task_name": record.get("task_name", ""),
            "assignee": record.get("assignee", ""),
            "due_date": record.get("due_date", ""),
            "project": record.get("project", ""),
            "status": record.get("status", ""),
            "description_preview": record.get("description", "")[:180],
            "permalink_url": record.get("permalink_url", ""),
        }
        for record in records[:5]
    ]
    print(json.dumps({"count": len(records), "preview": preview}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
