from __future__ import annotations

"""Input-layer entrypoint that wires configured connectors into one sync pass."""

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

if __package__ in {None, ""}:
    import importlib.util

    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for input_layer.main")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_asana_settings, load_gmail_settings, load_google_drive_settings, load_rss_settings
from common.constants import DATA_DIR
from common.runtime_env import load_standard_env_defaults
from common.utils import ensure_directory, utc_now
from input_layer.connectors.asana import AsanaConnector
from input_layer.connectors.feishu import FeishuConnector
from input_layer.connectors.gmail import GmailConnector
from input_layer.connectors.google_drive import GoogleDriveConnector
from input_layer.connectors.hubspot import HubSpotConnector
from input_layer.connectors.jira import JiraConnector
from input_layer.connectors.local_docs import LocalDirectoryConnector
from input_layer.connectors.outlook import OutlookConnector
from input_layer.connectors.rss import RSSConnector, RSSURLProvider
from input_layer.config.settings import get_input_layer_config
from input_layer.service import InputLayerService

LOG_DIR = DATA_DIR / "logs"
EVENTS_LOG_PATH = LOG_DIR / "input_layer.events.jsonl"
RUNTIME_LOG_PATH = LOG_DIR / "input_layer.log"


def _warn_if_conda_python_is_not_active() -> None:
    """Warn when the shell has an active conda env but the script uses another interpreter."""
    conda_prefix = os.getenv("CONDA_PREFIX")
    if not conda_prefix:
        return
    current_python = Path(sys.executable).resolve()
    preferred_python = Path(conda_prefix).resolve() / ("python.exe" if os.name == "nt" else "bin/python")
    if preferred_python.exists() and current_python != preferred_python:
        print(
            "Warning: active conda environment does not match the current Python interpreter. "
            f"Current: {current_python} | Expected: {preferred_python}"
        )


def build_default_service() -> InputLayerService:
    """Build the default connector set that mirrors the documented input sources."""
    asana_settings = load_asana_settings()
    gmail_settings = load_gmail_settings()
    drive_settings = load_google_drive_settings()
    rss_settings = load_rss_settings()
    connectors = [
        GmailConnector(
            client_secret_file=gmail_settings.client_secret_file,
            token_file=gmail_settings.token_file,
            query=gmail_settings.query,
            max_results=gmail_settings.max_results,
        )
        if gmail_settings.is_configured
        else GmailConnector(messages=[]),
        OutlookConnector(messages=[]),
        AsanaConnector(
            access_token=asana_settings.access_token,
            project_gid=asana_settings.project_gid,
            max_results=asana_settings.max_results,
            request_timeout_seconds=asana_settings.request_timeout_seconds,
        )
        if asana_settings.is_configured
        else AsanaConnector(tasks=[]),
        FeishuConnector(tasks=[]),
        JiraConnector(issues=[]),
        LocalDirectoryConnector(directory="data/input_documents"),
        _build_rss_connector(rss_settings),
        HubSpotConnector(records=[]),
    ]
    if drive_settings.is_configured:
        connectors.append(
            GoogleDriveConnector(
                client_secret_file=drive_settings.client_secret_file,
                token_file=drive_settings.token_file,
                folder_name=drive_settings.folder_name,
                shared_drive_id=drive_settings.shared_drive_id,
                page_size=drive_settings.page_size,
                max_content_chars=drive_settings.max_content_chars,
                include_shared_drives=drive_settings.include_shared_drives,
            )
        )
    return InputLayerService(connectors=connectors)


def _build_rss_connector(rss_settings) -> RSSConnector:
    """Create the RSS connector from environment-backed feed settings."""
    if not rss_settings.is_configured:
        return RSSConnector(feed_xml="")
    return RSSConnector(
        feed_provider=RSSURLProvider(
            feed_urls=rss_settings.feed_urls,
            timeout_seconds=rss_settings.request_timeout_seconds,
            max_items_per_feed=10,
        ),
        feed_urls=rss_settings.feed_urls,
    )


def _print_connector_summary(connector_runs: list[dict[str, object]]) -> None:
    """Print one compact line per connector so zero-event runs remain explainable."""
    for run in connector_runs:
        line = _format_connector_summary(run)
        print(line)
        _append_runtime_log(line)


def _format_connector_summary(run: dict[str, object]) -> str:
    """Render one connector status line for stdout and the runtime log."""
    connector = str(run.get("connector", "unknown"))
    status = str(run.get("status", "unknown"))
    fetched_count = int(run.get("fetched_count", 0) or 0)
    filtered_count = int(run.get("filtered_count", 0) or 0)
    published_count = int(run.get("published_count", 0) or 0)
    line = (
        f"{connector}: {status} "
        f"(fetched={fetched_count}, filtered={filtered_count}, published={published_count})"
    )
    if run.get("cursor_reset"):
        line += " cursor_reset=true"
    error = run.get("error")
    if error:
        line += f" error={error}"
    return line


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI flags while keeping the default behavior as a long-running loop."""
    parser = argparse.ArgumentParser(description="Run the input layer sync loop.")
    parser.add_argument(
        "--oneshot",
        action="store_true",
        help="Run exactly one sync cycle and exit instead of looping forever.",
    )
    return parser.parse_args(argv if argv is not None else [])


def _append_runtime_log(message: str) -> None:
    """Append a timestamped line to the human-readable runtime log."""
    ensure_directory(LOG_DIR)
    with RUNTIME_LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(f"{utc_now().isoformat()} {message}\n")


def _append_event_log(event) -> None:
    """Append one OrganizationalEvent as a JSON line and mirror it to stdout."""
    payload = json.dumps(event.to_dict(), ensure_ascii=False)
    print(payload)
    ensure_directory(LOG_DIR)
    with EVENTS_LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(payload + "\n")


def _log_gmail_query() -> None:
    """Emit the effective Gmail query once at startup so runtime overrides are visible."""
    gmail_settings = load_gmail_settings()
    if not gmail_settings.is_configured:
        return
    line = f"input_layer gmail_query={gmail_settings.query!r} max_results={gmail_settings.max_results}"
    print(line)
    _append_runtime_log(line)


def _run_sync_cycle(service: InputLayerService, cycle_number: int) -> int:
    """Execute a single sync cycle and emit summaries, events, and errors."""
    cycle_start = utc_now()
    cycle_start_line = f"input_layer cycle={cycle_number} started_at={cycle_start.isoformat()}"
    print(cycle_start_line)
    _append_runtime_log(cycle_start_line)

    published = service.sync_once()
    for event in published:
        _append_event_log(event)

    _print_connector_summary(service.last_connector_runs)

    for error_item in service.last_errors:
        error_line = f"connector_error connector={error_item['connector']} error={error_item['error']}"
        print(error_line)
        _append_runtime_log(error_line)

    elapsed_ms = int((utc_now() - cycle_start).total_seconds() * 1000)
    completion_line = (
        f"input_layer cycle={cycle_number} completed published={len(published)} elapsed_ms={elapsed_ms}"
    )
    print(completion_line)
    _append_runtime_log(completion_line)
    print(f"Input layer published {len(published)} events")
    _append_runtime_log(f"Input layer published {len(published)} events")
    return len(published)


def main(argv: list[str] | None = None) -> None:
    """Run the input layer in loop mode by default, with an explicit one-shot escape hatch."""
    args = _parse_args(argv)
    _warn_if_conda_python_is_not_active()
    load_standard_env_defaults()
    _log_gmail_query()
    settings = get_input_layer_config().settings
    service = build_default_service()
    cycle_number = 0

    while True:
        cycle_number += 1
        try:
            _run_sync_cycle(service, cycle_number)
        except KeyboardInterrupt:
            shutdown_line = "input_layer interrupted by user"
            print(shutdown_line)
            _append_runtime_log(shutdown_line)
            break
        except Exception as exc:  # pragma: no cover - exercised through manual runtime checks
            error_line = f"input_layer cycle={cycle_number} crashed error={exc}"
            print(error_line)
            _append_runtime_log(error_line)
            _append_runtime_log(traceback.format_exc().rstrip())
        if args.oneshot:
            break
        sleep_seconds = max(int(settings.sync_interval_seconds), 1)
        sleep_line = f"input_layer sleeping seconds={sleep_seconds}"
        print(sleep_line)
        _append_runtime_log(sleep_line)
        try:
            time.sleep(sleep_seconds)
        except KeyboardInterrupt:
            shutdown_line = "input_layer interrupted by user"
            print(shutdown_line)
            _append_runtime_log(shutdown_line)
            break


if __name__ == "__main__":
    main(sys.argv[1:])
