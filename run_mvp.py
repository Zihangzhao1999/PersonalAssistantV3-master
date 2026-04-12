from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in (Path(__file__).resolve().parent, *Path(__file__).resolve().parents) if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for run_mvp.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_asana_settings, load_gmail_settings, load_google_drive_settings
from common.runtime_env import load_standard_env_defaults
from common.sample_data import SAMPLE_ASANA_RECORD, SAMPLE_FEISHU_RECORD, SAMPLE_GMAIL_RECORD, SAMPLE_HUBSPOT_RECORD, SAMPLE_JIRA_RECORD, SAMPLE_OUTLOOK_RECORD, SAMPLE_RSS_XML
from common.test_support import reset_runtime_state
from input_layer.connectors.asana import AsanaConnector
from input_layer.connectors.feishu import FeishuConnector
from input_layer.connectors.gmail import GmailConnector
from input_layer.connectors.google_drive import GoogleDriveConnector
from input_layer.connectors.hubspot import HubSpotConnector
from input_layer.connectors.jira import JiraConnector
from input_layer.connectors.local_docs import LocalDirectoryConnector
from input_layer.connectors.outlook import OutlookConnector
from input_layer.connectors.rss import RSSConnector
from input_layer.service import InputLayerService
from memory_layer.service import MemoryWriterService
from output_layer.backend.service import OutputCollectorService
from perception_layer.service import PerceptionLayerService
from reasoning_layer.triggers.event_trigger import EventTrigger


def build_demo_input_service() -> InputLayerService:
    docs_dir = Path("data/input_documents")
    docs_dir.mkdir(parents=True, exist_ok=True)
    sample_doc = docs_dir / "strategy_note.txt"
    if not sample_doc.exists():
        sample_doc.write_text("Acme Corp strategy note for PROJ-123 and customer renewal.", encoding="utf-8")
    asana_settings = load_asana_settings()
    gmail_settings = load_gmail_settings()
    connectors = [
        GmailConnector(
            client_secret_file=gmail_settings.client_secret_file,
            token_file=gmail_settings.token_file,
            query=gmail_settings.query,
            max_results=gmail_settings.max_results,
        )
        if gmail_settings.is_configured
        else GmailConnector(messages=[SAMPLE_GMAIL_RECORD]),
        OutlookConnector(messages=[SAMPLE_OUTLOOK_RECORD]),
        AsanaConnector(
            access_token=asana_settings.access_token,
            project_gid=asana_settings.project_gid,
            max_results=asana_settings.max_results,
            request_timeout_seconds=asana_settings.request_timeout_seconds,
        )
        if asana_settings.is_configured
        else AsanaConnector(tasks=[SAMPLE_ASANA_RECORD]),
        FeishuConnector(tasks=[SAMPLE_FEISHU_RECORD]),
        JiraConnector(issues=[SAMPLE_JIRA_RECORD]),
        LocalDirectoryConnector(directory=str(docs_dir), owner="writer@example.com"),
        RSSConnector(feed_xml=SAMPLE_RSS_XML, feed_name="research"),
        HubSpotConnector(records=[SAMPLE_HUBSPOT_RECORD]),
    ]
    drive_settings = load_google_drive_settings()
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


def main() -> None:
    load_standard_env_defaults()
    reset_runtime_state()
    input_events = build_demo_input_service().sync_once()
    perceived = PerceptionLayerService().process_available()
    stored = MemoryWriterService().process_available()
    reasoning_outputs = EventTrigger().process_available()
    collected = OutputCollectorService().process_available()

    print("MVP pipeline executed")
    print(f"- Input events: {len(input_events)}")
    print(f"- Perceived objects: {len(perceived)}")
    print(f"- Stored objects: {len(stored)}")
    print(f"- Reasoning publications: {reasoning_outputs}")
    print(f"- Output store updates: {collected}")


if __name__ == "__main__":
    main()
