from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for rebuild_gmail_primary.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_gmail_auto_todo_settings, load_gmail_settings
from common.constants import DATA_DIR
from common.runtime_env import load_standard_env_defaults
from common.utils import ensure_directory, write_json_file
from input_layer.connectors.base import ConnectorError
from input_layer.connectors.gmail import GmailAPIProvider
from input_layer.main import build_default_service
from input_layer.service import InputLayerService
from input_layer.storage.database import InputLayerDatabase
from memory_layer.storage.document_store import DocumentStore
from memory_layer.storage.graph_store import GraphStore
from memory_layer.storage.vector_store import VectorStore
from reasoning_layer.automation.gmail_auto_todo_store import GmailAutoTodoStore

REPO_ROOT = Path(__file__).resolve().parents[1]
PRIMARY_FRAGMENT = "category:primary"


def _require_primary_query(settings_query: str, env_name: str) -> str:
    normalized = (settings_query or "").strip()
    if PRIMARY_FRAGMENT not in normalized.casefold():
        raise RuntimeError(f"{env_name} must include 'category:primary' before rebuilding Gmail data.")
    return normalized


def validate_primary_queries() -> dict[str, str]:
    gmail_query = _require_primary_query(load_gmail_settings().query, "GMAIL_QUERY")
    auto_todo_query = _require_primary_query(load_gmail_auto_todo_settings().query, "GMAIL_AUTO_TODO_QUERY")
    return {
        "gmail_query": gmail_query,
        "gmail_auto_todo_query": auto_todo_query,
    }


def _run_formal_stack_command(command: str) -> None:
    subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "formal_stack.py"), command],
        cwd=str(REPO_ROOT),
        check=True,
    )


def purge_input_gmail() -> dict[str, int]:
    database = InputLayerDatabase()
    deleted_sync_state = 1 if database.get_sync_state("gmail") else 0
    database.delete_sync_state("gmail")
    return {
        "deleted_raw_records": database.delete_raw_records_by_source("gmail"),
        "deleted_sync_state": deleted_sync_state,
    }


def purge_memory_gmail() -> dict[str, Any]:
    document_store = DocumentStore()
    summary = document_store.purge_source("gmail")
    vector_removed = VectorStore().remove_projections(summary["original_event_ids"])
    graph_removed = GraphStore().remove_projections(summary["perception_ids"])
    return summary | {
        "deleted_vector_projections": vector_removed,
        "deleted_graph_contributions": graph_removed,
    }


def clear_output_caches() -> dict[str, str]:
    output_dir = DATA_DIR / "output"
    ensure_directory(output_dir)
    risks_path = output_dir / "risks.json"
    briefings_path = output_dir / "briefings.json"
    write_json_file(risks_path, {"total_risks": 0, "risks": [], "heatmap_rows": []})
    write_json_file(briefings_path, {"briefings": []})
    return {
        "risks_path": str(risks_path),
        "briefings_path": str(briefings_path),
    }


def build_gmail_provider() -> GmailAPIProvider:
    settings = load_gmail_settings()
    if not settings.is_configured:
        raise RuntimeError("gmail oauth files are not configured for Gmail-only rebuild")
    return GmailAPIProvider.from_config(
        {
            "client_secret_file": settings.client_secret_file,
            "token_file": settings.token_file,
            "query": settings.query,
            "max_results": settings.max_results,
        }
    )


def prune_non_primary_auto_todo_records(provider: GmailAPIProvider | Any | None = None) -> dict[str, Any]:
    settings = load_gmail_auto_todo_settings()
    store = GmailAutoTodoStore(
        database_path=settings.database_path,
        ignore_ttl_hours=settings.ignore_ttl_hours,
    )
    provider = provider or build_gmail_provider()
    removed_message_ids: list[str] = []
    skipped_errors: dict[str, str] = {}

    for record in store.list_records():
        gmail_message_id = str(record.get("gmail_message_id") or "").strip()
        if not gmail_message_id:
            continue
        try:
            if not provider.is_message_primary(gmail_message_id):
                removed_message_ids.append(gmail_message_id)
        except ConnectorError as exc:
            skipped_errors[gmail_message_id] = str(exc)

    deleted = store.delete_records(removed_message_ids)
    return {
        "deleted_records": deleted,
        "deleted_message_ids": removed_message_ids,
        "skipped_errors": skipped_errors,
    }


def run_gmail_input_oneshot() -> dict[str, Any]:
    default_service = build_default_service()
    gmail_connectors = [connector for connector in default_service.connectors if getattr(connector, "name", "") == "gmail"]
    if not gmail_connectors:
        raise RuntimeError("build_default_service() did not produce a configured Gmail connector")
    service = InputLayerService(connectors=gmail_connectors)
    published = service.sync_once()
    return {
        "published": len(published),
        "connector_runs": service.last_connector_runs,
        "errors": service.last_errors,
    }


def main() -> None:
    load_standard_env_defaults()
    summary: dict[str, Any] = {"queries": validate_primary_queries()}
    print(f"Validated Gmail queries: {summary['queries']}")

    print("Stopping local stack...")
    _run_formal_stack_command("stop")

    print("Purging Gmail input records...")
    summary["input"] = purge_input_gmail()

    print("Purging Gmail memory projections...")
    summary["memory"] = purge_memory_gmail()

    print("Clearing briefing and risk caches...")
    summary["output"] = clear_output_caches()

    print("Removing non-primary Gmail auto-todo records...")
    summary["auto_todo"] = prune_non_primary_auto_todo_records()

    print("Starting local stack...")
    _run_formal_stack_command("start")

    print("Replaying Gmail only once...")
    summary["gmail_oneshot"] = run_gmail_input_oneshot()

    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
