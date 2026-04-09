from __future__ import annotations

import argparse
import importlib.util
import json
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for gmail_asana_live_smoke.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_gmail_auto_todo_asana_settings, load_gmail_auto_todo_settings
from common.local_runtime import bootstrap_gmail_secrets, configure_utf8_io
from common.runtime_env import load_standard_env_defaults
from common.utils import sanitize_text
from input_layer.connectors.base import ConnectorError
from reasoning_layer.automation.gmail_auto_todo_worker import GmailAutoTodoWorker


class _DryRunStore:
    def should_skip(self, gmail_message_id: str, target_project_gid: str | None = None) -> bool:
        return False

    def record_created(
        self,
        gmail_message_id: str,
        gmail_thread_id: str,
        classification: str,
        asana_task_gid: str,
        *,
        target_project_gid: str | None = None,
        target_project_name_snapshot: str | None = None,
    ) -> None:
        return None

    def record_ignored(
        self,
        gmail_message_id: str,
        gmail_thread_id: str,
        classification: str,
        reason: str,
        *,
        target_project_gid: str | None = None,
        target_project_name_snapshot: str | None = None,
    ) -> None:
        return None

    def record_failed(
        self,
        gmail_message_id: str,
        gmail_thread_id: str,
        classification: str,
        error_message: str,
        *,
        target_project_gid: str | None = None,
        target_project_name_snapshot: str | None = None,
    ) -> None:
        return None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Preview or live-write Gmail unread -> Asana task automation results."
    )
    parser.add_argument(
        "--live-write",
        action="store_true",
        help="Create real Asana tasks for matched Gmail unread emails.",
    )
    parser.add_argument(
        "--query",
        default="in:inbox is:unread",
        help="Override the Gmail search query. Defaults to unread inbox mail.",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=20,
        help="Maximum unread Gmail messages to inspect. Defaults to 20.",
    )
    parser.add_argument(
        "--asana-project-name",
        help="Resolve and target an Asana project by exact name for this smoke run only.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON output instead of human-readable text.",
    )
    return parser.parse_args(argv)


def build_worker(
    *,
    query: str,
    max_results: int,
    live_write: bool,
    asana_project_name: str | None = None,
) -> GmailAutoTodoWorker:
    settings = replace(
        load_gmail_auto_todo_settings(),
        enabled=True,
        query=query,
        max_results=max(1, int(max_results)),
    )
    asana_settings = load_gmail_auto_todo_asana_settings()
    if asana_project_name:
        asana_settings = replace(asana_settings, project_gid=None, project_name=asana_project_name)

    kwargs: dict[str, Any] = {
        "settings": settings,
        "asana_settings": asana_settings,
    }
    if not live_write:
        kwargs["store"] = _DryRunStore()
    return GmailAutoTodoWorker(**kwargs)


def run_dry_run(worker: GmailAutoTodoWorker) -> dict[str, Any]:
    records = worker.gmail_connector.fetch_records(cursor=None)
    candidates: list[dict[str, Any]] = []
    ignored_count = 0
    for record in records:
        decision = worker.classify_record(record)
        if decision["classification"] == "ignore":
            ignored_count += 1
            continue
        candidates.append(
            {
                "message_id": str(record.get("message_id", "")).strip(),
                "classification": decision["classification"],
                "sender": sanitize_text(str(record.get("sender", "")).strip()),
                "subject": sanitize_text(str(record.get("subject", "")).strip()),
                "summary": decision.get("summary", ""),
                "suggested_title": decision.get("suggested_title", ""),
                "todo_items": list(decision.get("todo_items", [])),
                "due_hint": decision.get("due_hint", ""),
            }
        )
    return {
        "mode": "dry-run",
        "query": worker.settings.query,
        "max_results": worker.settings.max_results,
        "target_asana_project_gid": worker.asana_settings.project_gid,
        "resolved_asana_project_name": worker.resolved_asana_project_name,
        "fetched": len(records),
        "created_candidate_count": len(candidates),
        "ignored_count": ignored_count,
        "candidates": candidates,
    }


def run_live_write(worker: GmailAutoTodoWorker) -> dict[str, Any]:
    before = _read_created_records(worker.settings.database_path, worker.target_project_gid)
    summary = worker.process_once()
    after = _read_created_records(worker.settings.database_path, worker.target_project_gid)
    created_items = [
        record
        for message_id, record in sorted(after.items())
        if _is_newly_created(before.get(message_id), record)
    ]
    payload: dict[str, Any] = {
        "mode": "live-write",
        "query": worker.settings.query,
        "max_results": worker.settings.max_results,
        "target_asana_project_gid": worker.asana_settings.project_gid,
        "resolved_asana_project_name": worker.resolved_asana_project_name,
        **summary,
        "created_items": created_items,
    }
    return payload


def print_result(payload: dict[str, Any], *, json_output: bool) -> None:
    if json_output:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    mode = payload.get("mode", "dry-run")
    print(f"Gmail -> Asana live smoke ({mode})")
    print(f"Query: {payload.get('query', '')}")
    print(f"Max results: {payload.get('max_results', '')}")
    print(f"Target Asana project gid: {payload.get('target_asana_project_gid', '') or ''}")
    if payload.get("resolved_asana_project_name"):
        print(f"Resolved Asana project name: {payload.get('resolved_asana_project_name', '')}")

    if mode == "dry-run":
        print(f"Fetched: {payload.get('fetched', 0)}")
        print(f"Candidate tasks: {payload.get('created_candidate_count', 0)}")
        print(f"Ignored: {payload.get('ignored_count', 0)}")
        for candidate in payload.get("candidates", []):
            print(
                f"- [{candidate.get('classification', '')}] "
                f"{candidate.get('sender', '')} | {candidate.get('subject', '')}"
            )
            print(f"  Suggested title: {candidate.get('suggested_title', '')}")
            print(f"  Summary: {candidate.get('summary', '')}")
            due_hint = candidate.get("due_hint", "")
            if due_hint:
                print(f"  Due hint: {due_hint}")
            todo_items = candidate.get("todo_items", [])
            if todo_items:
                print("  To-do:")
                for item in todo_items:
                    print(f"    - {item}")
        return

    print(
        "Summary: "
        f"fetched={payload.get('fetched', 0)} "
        f"created={payload.get('created', 0)} "
        f"ignored={payload.get('ignored', 0)} "
        f"failed={payload.get('failed', 0)} "
        f"skipped={payload.get('skipped', 0)}"
    )
    for item in payload.get("created_items", []):
        print(
            f"- created {item.get('gmail_message_id', '')} "
            f"[{item.get('classification', '')}] -> {item.get('asana_task_gid', '')}"
        )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    configure_utf8_io()
    load_standard_env_defaults()
    bootstrap_gmail_secrets()

    try:
        worker = build_worker(
            query=args.query,
            max_results=args.max_results,
            live_write=args.live_write,
            asana_project_name=args.asana_project_name,
        )
    except RuntimeError as exc:
        raise SystemExit(f"Gmail -> Asana live smoke failed: {exc}") from exc
    if not worker.gmail_settings.is_configured:
        raise SystemExit(
            "Gmail OAuth files are not configured. Place credentials in secrets/gmail or set "
            "GMAIL_CLIENT_SECRET_FILE and GMAIL_TOKEN_FILE explicitly."
        )
    if args.live_write and not worker.asana_settings.is_configured:
        raise SystemExit(
            "Asana live write requires ASANA_ACCESS_TOKEN and a resolvable "
            "GMAIL_AUTO_TODO_ASANA_PROJECT_NAME, or pass --asana-project-name for this smoke run."
        )

    try:
        payload = run_live_write(worker) if args.live_write else run_dry_run(worker)
    except ConnectorError as exc:
        raise SystemExit(f"Gmail -> Asana live smoke failed: {exc}") from exc
    except RuntimeError as exc:
        raise SystemExit(f"Gmail -> Asana live smoke failed: {exc}") from exc

    print_result(payload, json_output=args.json)
    return 0


def _read_created_records(database_path: str, target_project_gid: str) -> dict[str, dict[str, Any]]:
    path = str(database_path).strip()
    if not path:
        return {}
    try:
        with sqlite3.connect(path) as connection:
            rows = connection.execute(
                """
                SELECT gmail_message_id, classification, asana_task_gid, decision_status, target_project_gid
                FROM gmail_auto_todo_state
                WHERE decision_status = 'created' AND target_project_gid = ?
                """,
                (str(target_project_gid or "").strip(),),
            ).fetchall()
    except sqlite3.Error:
        return {}
    return {
        str(row[0]): {
            "gmail_message_id": str(row[0]),
            "classification": str(row[1] or ""),
            "asana_task_gid": str(row[2] or ""),
            "decision_status": str(row[3] or ""),
            "target_project_gid": str(row[4] or ""),
        }
        for row in rows
    }


def _is_newly_created(before: dict[str, Any] | None, after: dict[str, Any]) -> bool:
    if after.get("decision_status") != "created":
        return False
    if before is None:
        return True
    return before.get("decision_status") != "created" or before.get("asana_task_gid") != after.get("asana_task_gid")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
