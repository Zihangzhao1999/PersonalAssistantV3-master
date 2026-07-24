from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_connectors.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import io
import os
import shutil
import unittest
import zipfile
from base64 import urlsafe_b64encode
from unittest.mock import patch

from common.bus import get_bus
from common.constants import DATA_DIR
from common.sample_data import SAMPLE_ASANA_RECORD, SAMPLE_FEISHU_RECORD, SAMPLE_GMAIL_RECORD, SAMPLE_GOOGLE_DRIVE_RECORD, SAMPLE_HUBSPOT_RECORD, SAMPLE_JIRA_RECORD, SAMPLE_OUTLOOK_RECORD, SAMPLE_RSS_XML
from common.test_support import reset_runtime_state
from common.utils import stable_hash
from input_layer.connectors.asana import AsanaConnector
from input_layer.connectors.base import ConnectorError
from input_layer.connectors.feishu import FeishuConnector
from input_layer.connectors.gmail import GmailAPIProvider, GmailConnector
from input_layer.connectors.google_drive import GoogleDriveConnector
from input_layer.connectors.hubspot import HubSpotConnector
from input_layer.connectors.jira import JiraConnector
from input_layer.connectors.local_docs import LocalDirectoryConnector
from input_layer.connectors.outlook import OutlookConnector
from input_layer.connectors.rss import RSSConnector, RSSURLProvider
from input_layer import main as input_main
from input_layer.processing.deduplicator import Deduplicator
from input_layer.service import InputLayerService


class FakeGoogleDriveProvider:
    def __init__(self, pages=None, exports=None, downloads=None):
        self.pages = pages or {}
        self.exports = exports or {}
        self.downloads = downloads or {}

    def list_files(self, parent_id, page_token, page_size, shared_drive_id, include_shared_drives):
        return self.pages.get((parent_id, page_token), ([], None))

    def export_google_doc(self, file_id):
        return self.exports[file_id]

    def download_text_file(self, file_id):
        return self.downloads[file_id]

    def download_file_bytes(self, file_id):
        payload = self.downloads[file_id]
        if isinstance(payload, bytes):
            return payload
        return str(payload).encode("utf-8")


class FakeGmailAPIProvider:
    def __init__(self, message_refs=None, messages=None, error=None):
        self.message_refs = message_refs or []
        self.messages = messages or {}
        self.error = error

    def list_message_refs(self, cursor, query, max_results):
        if self.error:
            raise self.error
        return self.message_refs[:max_results], None

    def get_message(self, message_id):
        if self.error:
            raise self.error
        return self.messages[message_id]


class FakeGmailMetadataRequest:
    def __init__(self, payload):
        self.payload = payload

    def execute(self):
        return self.payload


class FakeGmailMetadataMessages:
    def __init__(self, payloads):
        self.payloads = payloads

    def get(self, *, userId, id, format):
        del userId, format
        return FakeGmailMetadataRequest(self.payloads[id])


class FakeGmailMetadataUsers:
    def __init__(self, payloads):
        self.payloads = payloads

    def messages(self):
        return FakeGmailMetadataMessages(self.payloads)


class FakeGmailMetadataService:
    def __init__(self, payloads):
        self.payloads = payloads

    def users(self):
        return FakeGmailMetadataUsers(self.payloads)


class FakeAsanaAPIProvider:
    def __init__(self, project=None, task_pages=None, tasks=None, error=None):
        self.project = project or {}
        self.task_pages = task_pages or {}
        self.tasks = tasks or {}
        self.error = error

    def get_project(self, project_gid):
        if self.error:
            raise self.error
        return self.project

    def list_project_task_refs(self, project_gid, cursor, limit):
        if self.error:
            raise self.error
        items, next_cursor = self.task_pages.get(cursor, ([], None))
        return items[:limit], next_cursor

    def get_task(self, task_gid):
        if self.error:
            raise self.error
        return self.tasks[task_gid]


class CursorResetGmailProvider:
    def __init__(self, invalid_cursor: str, message_payload: dict[str, object]):
        self.invalid_cursor = invalid_cursor
        self.message_payload = message_payload
        self.calls: list[str | None] = []

    def list_message_refs(self, cursor, query, max_results):
        del query, max_results
        self.calls.append(cursor)
        if cursor == self.invalid_cursor:
            raise ConnectorError("failed to list gmail messages: Invalid pageToken")
        return [{"id": self.message_payload["id"]}], None

    def get_message(self, message_id):
        self.asserted_message_id = message_id
        return self.message_payload


class CursorResetAsanaProvider:
    def __init__(self, invalid_cursor: str):
        self.invalid_cursor = invalid_cursor
        self.list_calls: list[str | None] = []

    def get_project(self, project_gid):
        return {"gid": project_gid, "name": "Finance Ops", "owner": {"name": "Owner", "email": "owner@example.com"}}

    def list_project_task_refs(self, project_gid, cursor, limit):
        del project_gid, limit
        self.list_calls.append(cursor)
        if cursor == self.invalid_cursor:
            raise ConnectorError("asana api error 400: offset: Your pagination token is invalid.")
        return [{"gid": "task-001"}], None

    def get_task(self, task_gid):
        return {
            "gid": task_gid,
            "name": "Review budget",
            "notes": "Re-review after cursor reset.",
            "permalink_url": "https://app.asana.com/0/1/task-001/f",
            "completed": False,
            "due_on": "2026-03-25",
            "created_at": "2026-03-20T09:00:00+00:00",
            "modified_at": "2026-03-20T10:00:00+00:00",
            "assignee": {"name": "Bob", "email": "bob@example.com"},
            "memberships": [{"project": {"gid": "proj-123", "name": "Finance Ops"}}],
        }


class FakeHTTPResponse:
    def __init__(self, payload: str):
        self.payload = payload.encode("utf-8")

    def read(self) -> bytes:
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def build_rss_xml(item_count: int, source_name: str = "research") -> str:
    items = []
    for index in range(item_count):
        items.append(
            f"""
            <item>
              <title>{source_name} item {index}</title>
              <description>summary {index}</description>
              <link>https://example.com/{source_name}/{index}</link>
              <pubDate>Tue, 23 Mar 2026 10:{index:02d}:00 +0000</pubDate>
            </item>
            """
        )
    return f"""
    <rss version="2.0">
      <channel>
        <title>{source_name}</title>
        {''.join(items)}
      </channel>
    </rss>
    """


def encode_gmail_body(text: str) -> str:
    return urlsafe_b64encode(text.encode("utf-8")).decode("utf-8").rstrip("=")


def build_docx_bytes(*paragraphs: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
              <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
              <Default Extension="xml" ContentType="application/xml"/>
              <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
            </Types>""",
        )
        archive.writestr(
            "_rels/.rels",
            """<?xml version="1.0" encoding="UTF-8"?>
            <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
              <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
            </Relationships>""",
        )
        body = "".join(
            f"<w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p>"
            for paragraph in paragraphs
        )
        archive.writestr(
            "word/document.xml",
            f"""<?xml version="1.0" encoding="UTF-8"?>
            <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
              <w:body>{body}</w:body>
            </w:document>""",
        )
    return buffer.getvalue()


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()

    def test_gmail_connector_normal_and_auth_failure(self):
        connector = GmailConnector(messages=[SAMPLE_GMAIL_RECORD])
        self.assertEqual(len(connector.fetch_records()), 1)
        with self.assertRaises(ConnectorError):
            GmailConnector(auth_valid=False).fetch_records()

    def test_gmail_connector_reads_api_messages_and_prefers_plain_text(self):
        message_payload = {
            "id": "gmail-api-001",
            "threadId": "thread-api-001",
            "internalDate": "1773993600000",
            "payload": {
                "headers": [
                    {"name": "From", "value": "ceo@example.com"},
                    {"name": "To", "value": "ops@example.com"},
                    {"name": "Subject", "value": "Inbox update on PROJ-789"},
                    {"name": "Date", "value": "Fri, 20 Mar 2026 10:00:00 +0000"},
                ],
                "parts": [
                    {"mimeType": "text/html", "body": {"data": encode_gmail_body("<p>HTML fallback</p>")}},
                    {"mimeType": "text/plain", "body": {"data": encode_gmail_body("Plain text body for PROJ-789")}},
                ],
            },
        }
        connector = GmailConnector(
            provider=FakeGmailAPIProvider(
                message_refs=[{"id": "gmail-api-001"}],
                messages={"gmail-api-001": message_payload},
            ),
            query="in:inbox",
            max_results=20,
        )

        records = connector.fetch_records()

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["message_id"], "gmail-api-001")
        self.assertEqual(records[0]["sender"], "ceo@example.com")
        self.assertEqual(records[0]["receiver"], "ops@example.com")
        self.assertEqual(records[0]["subject"], "Inbox update on PROJ-789")
        self.assertEqual(records[0]["body"], "Plain text body for PROJ-789")
        self.assertEqual(records[0]["thread_id"], "thread-api-001")

    def test_gmail_connector_handles_html_only_and_missing_token_file(self):
        html_only_payload = {
            "id": "gmail-html-001",
            "threadId": "thread-html-001",
            "payload": {
                "headers": [
                    {"name": "From", "value": "pm@example.com"},
                    {"name": "To", "value": "team@example.com"},
                    {"name": "Subject", "value": "HTML only update"},
                ],
                "mimeType": "text/html",
                "body": {"data": encode_gmail_body("<div><b>Need review</b> before Friday.</div>")},
            },
        }
        connector = GmailConnector(
            provider=FakeGmailAPIProvider(
                message_refs=[{"id": "gmail-html-001"}],
                messages={"gmail-html-001": html_only_payload},
            )
        )
        records = connector.fetch_records()
        self.assertEqual(records[0]["body"], "Need review before Friday.")

        with self.assertRaises(ConnectorError):
            GmailConnector(
                client_secret_file="missing-client-secret.json",
                token_file="missing-token.json",
            ).fetch_records()

    def test_gmail_connector_preserves_readable_html_body_line_breaks(self):
        html_only_payload = {
            "id": "gmail-html-format-001",
            "threadId": "thread-html-format-001",
            "payload": {
                "headers": [
                    {"name": "From", "value": "events@example.com"},
                    {"name": "Subject", "value": "Team lunch"},
                ],
                "mimeType": "text/html",
                "body": {
                    "data": encode_gmail_body(
                        "<div>Hey Team,</div>"
                        "<div>Please join me in welcoming Alex.</div>"
                        "<div><br></div>"
                        "<div>Time: Friday, 12:00 PM - 1:30 PM</div>"
                        "<div>Location:&nbsp;&nbsp;Cafe</div>"
                    )
                },
            },
        }
        connector = GmailConnector(
            provider=FakeGmailAPIProvider(
                message_refs=[{"id": "gmail-html-format-001"}],
                messages={"gmail-html-format-001": html_only_payload},
            )
        )

        records = connector.fetch_records()

        self.assertEqual(
            records[0]["body"],
            "Hey Team,\n"
            "Please join me in welcoming Alex.\n\n"
            "Time: Friday, 12:00 PM - 1:30 PM\n"
            "Location:  Cafe",
        )

    def test_gmail_connector_surfaces_provider_auth_errors_and_empty_results(self):
        empty_connector = GmailConnector(provider=FakeGmailAPIProvider(message_refs=[]))
        self.assertEqual(empty_connector.fetch_records(), [])

        with self.assertRaises(ConnectorError):
            GmailConnector(provider=FakeGmailAPIProvider(error=ConnectorError("gmail api returned 401"))).fetch_records()

    def test_gmail_api_provider_detects_primary_and_unread_labels(self):
        provider = GmailAPIProvider(
            FakeGmailMetadataService(
                {
                    "msg-primary": {"labelIds": ["INBOX", "UNREAD", "CATEGORY_PERSONAL"]},
                    "msg-promo": {"labelIds": ["INBOX", "UNREAD", "CATEGORY_PROMOTIONS"]},
                    "msg-read": {"labelIds": ["INBOX", "CATEGORY_PERSONAL"]},
                }
            )
        )

        self.assertTrue(provider.is_message_primary("msg-primary"))
        self.assertTrue(provider.is_message_unread("msg-primary"))
        self.assertTrue(provider.is_message_unread_and_primary("msg-primary"))
        self.assertFalse(provider.is_message_primary("msg-promo"))
        self.assertFalse(provider.is_message_unread_and_primary("msg-promo"))
        self.assertFalse(provider.is_message_unread_and_primary("msg-read"))

    def test_outlook_connector_normal_and_auth_failure(self):
        connector = OutlookConnector(messages=[SAMPLE_OUTLOOK_RECORD])
        self.assertEqual(len(connector.fetch_records()), 1)
        with self.assertRaises(ConnectorError):
            OutlookConnector(auth_valid=False).fetch_records()

    def test_asana_connector_empty_and_auth_failure(self):
        self.assertEqual(AsanaConnector(tasks=[]).fetch_records(), [])
        self.assertEqual(len(AsanaConnector(tasks=[SAMPLE_ASANA_RECORD]).fetch_records()), 1)
        with self.assertRaises(ConnectorError):
            AsanaConnector(auth_valid=False).fetch_records()

    def test_asana_connector_reads_project_tasks_from_api_provider(self):
        provider = FakeAsanaAPIProvider(
            project={
                "gid": "proj-123",
                "name": "Finance Ops",
                "owner": {"name": "Morgan Owner", "email": "owner@example.com"},
            },
            task_pages={
                None: ([{"gid": "task-101"}, {"gid": "task-102"}], "page-2"),
                "page-2": ([{"gid": "task-103"}], None),
            },
            tasks={
                "task-101": {
                    "gid": "task-101",
                    "name": "Review Q2 budget",
                    "notes": "Need the board packet approved before 2026-03-25.",
                    "permalink_url": "https://app.asana.com/0/1/101/f",
                    "completed": False,
                    "due_on": "2026-03-25",
                    "created_at": "2026-03-20T09:00:00+00:00",
                    "modified_at": "2026-03-20T10:00:00+00:00",
                    "assignee": {"name": "Bob", "email": "bob@example.com"},
                    "memberships": [{"project": {"gid": "proj-123", "name": "Finance Ops"}}],
                },
                "task-102": {
                    "gid": "task-102",
                    "name": "Close prior approval loop",
                    "notes": "",
                    "permalink_url": "https://app.asana.com/0/1/102/f",
                    "completed": True,
                    "due_on": "",
                    "created_at": "2026-03-19T09:00:00+00:00",
                    "modified_at": "2026-03-21T10:00:00+00:00",
                    "assignee": {"name": "Analyst Only"},
                    "memberships": [{"project": {"gid": "proj-123", "name": "Finance Ops"}}],
                },
                "task-103": {
                    "gid": "task-103",
                    "name": "Capture exception list",
                    "notes": "Log every blocker and attach the latest notes.",
                    "permalink_url": "https://app.asana.com/0/1/103/f",
                    "completed": False,
                    "due_on": "2026-03-26",
                    "created_at": "2026-03-20T09:30:00+00:00",
                    "modified_at": "2026-03-20T11:15:00+00:00",
                    "assignee": None,
                    "memberships": [{"project": {"gid": "proj-123", "name": "Finance Ops"}}],
                },
            },
        )
        connector = AsanaConnector(provider=provider, project_gid="proj-123", max_results=3)

        records = connector.fetch_records()

        self.assertEqual(len(records), 3)
        self.assertEqual(records[0]["task_id"], "task-101")
        self.assertEqual(records[0]["project"], "Finance Ops")
        self.assertEqual(records[0]["assignee"], "bob@example.com")
        self.assertEqual(records[0]["project_owner"], "owner@example.com")
        self.assertIn("board packet", records[0]["description"])
        self.assertEqual(records[1]["status"], "completed")
        self.assertEqual(records[1]["assignee"], "Analyst Only")
        self.assertEqual(records[2]["assignee"], "")

    def test_asana_connector_handles_empty_project_missing_project_gid_and_provider_errors(self):
        empty_connector = AsanaConnector(
            provider=FakeAsanaAPIProvider(
                project={"gid": "proj-123", "name": "Finance Ops", "owner": {"name": "Morgan Owner"}},
                task_pages={None: ([], None)},
            ),
            project_gid="proj-123",
        )
        self.assertEqual(empty_connector.fetch_records(), [])

        with self.assertRaises(ConnectorError):
            AsanaConnector(provider=FakeAsanaAPIProvider(project={"gid": "proj-123"})).fetch_records()

        with self.assertRaises(ConnectorError):
            AsanaConnector(
                provider=FakeAsanaAPIProvider(error=ConnectorError("asana api error 401: Unauthorized")),
                project_gid="proj-123",
            ).fetch_records()

    def test_feishu_and_jira_connectors(self):
        self.assertEqual(len(FeishuConnector(tasks=[SAMPLE_FEISHU_RECORD]).fetch_records()), 1)
        self.assertEqual(len(JiraConnector(issues=[SAMPLE_JIRA_RECORD]).fetch_records()), 1)
        with self.assertRaises(ConnectorError):
            FeishuConnector(auth_valid=False).fetch_records()
        with self.assertRaises(ConnectorError):
            JiraConnector(auth_valid=False).fetch_records()

    def test_rss_and_hubspot_connectors(self):
        rss_records = RSSConnector(feed_xml=SAMPLE_RSS_XML, feed_name="research").fetch_records()
        self.assertEqual(len(rss_records), 1)
        hubspot_records = HubSpotConnector(records=[SAMPLE_HUBSPOT_RECORD]).fetch_records()
        self.assertEqual(len(hubspot_records), 1)
        with self.assertRaises(ConnectorError):
            HubSpotConnector(auth_valid=False).fetch_records()

    def test_rss_url_provider_fetches_real_feeds(self):
        provider = RSSURLProvider(feed_urls=["https://example.com/rss.xml"], timeout_seconds=5)
        with patch("input_layer.connectors.rss.request.urlopen", return_value=FakeHTTPResponse(SAMPLE_RSS_XML)):
            records = provider.fetch_records()

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["source"], "example.com")

    def test_rss_url_provider_limits_each_feed_to_ten_items(self):
        provider = RSSURLProvider(
            feed_urls=["https://example.com/one.xml", "https://example.org/two.xml"],
            timeout_seconds=5,
            max_items_per_feed=10,
        )

        def fake_urlopen(req, timeout):
            self.assertEqual(timeout, 5)
            if req.full_url == "https://example.com/one.xml":
                return FakeHTTPResponse(build_rss_xml(12, "feed-one"))
            if req.full_url == "https://example.org/two.xml":
                return FakeHTTPResponse(build_rss_xml(11, "feed-two"))
            raise AssertionError(f"unexpected url {req.full_url}")

        with patch("input_layer.connectors.rss.request.urlopen", side_effect=fake_urlopen):
            records = provider.fetch_records()

        self.assertEqual(len(records), 20)
        self.assertEqual(sum(1 for record in records if record["source"] == "feed-one"), 10)
        self.assertEqual(sum(1 for record in records if record["source"] == "feed-two"), 10)
        self.assertEqual(records[0]["title"], "feed-one item 0")
        self.assertEqual(records[-1]["title"], "feed-two item 9")

    def test_local_directory_connector(self):
        temp_dir = DATA_DIR / "input_test_docs"
        shutil.rmtree(temp_dir, ignore_errors=True)
        temp_dir.mkdir(parents=True, exist_ok=True)
        file_path = temp_dir / "note.txt"
        file_path.write_text("Local project document for PROJ-123", encoding="utf-8")
        connector = LocalDirectoryConnector(directory=str(temp_dir), owner="writer@example.com")
        records = connector.fetch_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["owner"], "writer@example.com")

    def test_google_drive_connector_supports_paging_recursion_pdf_docx_and_supported_files(self):
        docx_bytes = build_docx_bytes("DOCX planning update", "Acme Corp renewal review")
        provider = FakeGoogleDriveProvider(
            pages={
                ("root-folder", None): (
                    [
                        {
                            "id": "drive-001",
                            "name": "quarterly-plan",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": SAMPLE_GOOGLE_DRIVE_RECORD["modified_time"],
                            "owners": [{"emailAddress": "planner@example.com"}],
                            "webViewLink": SAMPLE_GOOGLE_DRIVE_RECORD["web_view_link"],
                        },
                        {
                            "id": "sub-folder",
                            "name": "sub-folder",
                            "mimeType": "application/vnd.google-apps.folder",
                            "modifiedTime": SAMPLE_GOOGLE_DRIVE_RECORD["modified_time"],
                            "owners": [{"emailAddress": "planner@example.com"}],
                            "webViewLink": "",
                        },
                    ],
                    "page-2",
                ),
                ("root-folder", "page-2"): (
                    [
                        {
                            "id": "drive-002",
                            "name": "notes.txt",
                            "mimeType": "text/plain",
                            "modifiedTime": "2026-03-20T14:00:00+00:00",
                            "owners": [{"emailAddress": "planner@example.com"}],
                            "webViewLink": "https://drive.google.com/file/d/drive-002/view",
                        },
                        {
                            "id": "drive-002",
                            "name": "notes.txt",
                            "mimeType": "text/plain",
                            "modifiedTime": "2026-03-20T14:00:00+00:00",
                            "owners": [{"emailAddress": "planner@example.com"}],
                            "webViewLink": "https://drive.google.com/file/d/drive-002/view",
                        },
                        {
                            "id": "drive-003",
                            "name": "diagram.pdf",
                            "mimeType": "application/pdf",
                            "modifiedTime": "2026-03-20T14:00:00+00:00",
                            "owners": [{"emailAddress": "planner@example.com"}],
                            "webViewLink": "https://drive.google.com/file/d/drive-003/view",
                        },
                        {
                            "id": "drive-005",
                            "name": "proposal.docx",
                            "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            "modifiedTime": "2026-03-20T14:30:00+00:00",
                            "owners": [{"emailAddress": "planner@example.com"}],
                            "webViewLink": "https://drive.google.com/file/d/drive-005/view",
                        },
                    ],
                    None,
                ),
                ("sub-folder", None): (
                    [
                        {
                            "id": "drive-004",
                            "name": "metadata.json",
                            "mimeType": "application/json",
                            "modifiedTime": "2026-03-20T15:00:00+00:00",
                            "owners": [{"emailAddress": "planner@example.com"}],
                            "webViewLink": "https://drive.google.com/file/d/drive-004/view",
                        }
                    ],
                    None,
                ),
            },
            exports={"drive-001": SAMPLE_GOOGLE_DRIVE_RECORD["text"]},
            downloads={
                "drive-002": "Plain text status update for PROJ-123",
                "drive-003": b"%PDF-1.4 fake content that will be replaced by stub",
                "drive-004": '{"project":"PROJ-123","account":"Acme Corp"}',
                "drive-005": docx_bytes,
            },
        )
        connector = GoogleDriveConnector(provider=provider, folder_id="root-folder", page_size=1, max_content_chars=40)
        connector._extract_pdf_text = lambda payload: "PDF extracted text for PROJ-123"

        records = connector.fetch_records()

        self.assertEqual(len(records), 5)
        self.assertEqual({record["file_id"] for record in records}, {"drive-001", "drive-002", "drive-003", "drive-004", "drive-005"})
        self.assertTrue(all(len(record["text"]) <= 40 for record in records))
        self.assertTrue(any(record["mime_type"] == "application/pdf" for record in records))
        self.assertTrue(any(record["mime_type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document" for record in records))

    def test_google_drive_docx_parser_extracts_text(self):
        connector = GoogleDriveConnector(provider=FakeGoogleDriveProvider())
        content = connector._extract_docx_text(build_docx_bytes("Line one", "Line two"))
        self.assertEqual(content, "Line one\nLine two")

    def test_stable_hash_handles_surrogate_text(self):
        digest = stable_hash("ok\ud835bad")
        self.assertEqual(len(digest), 64)

    def test_google_drive_connector_empty_and_invalid_credentials(self):
        empty_connector = GoogleDriveConnector(provider=FakeGoogleDriveProvider())
        self.assertEqual(empty_connector.fetch_records(), [])
        with self.assertRaises(ConnectorError):
            GoogleDriveConnector(
                client_secret_file="missing-client-secret.json",
                token_file="missing-drive-token.json",
            ).fetch_records()

    def test_google_drive_connector_rejects_shared_token_without_drive_scope(self):
        token_file = DATA_DIR / "drive_missing_scope_token.json"
        client_secret_file = DATA_DIR / "drive_client_secret.json"
        token_file.write_text(
            '{"token":"drive-token","refresh_token":"refresh-drive","scopes":["https://www.googleapis.com/auth/gmail.readonly"]}',
            encoding="utf-8",
        )
        client_secret_file.write_text('{"installed":{"client_id":"cid"}}', encoding="utf-8")

        with self.assertRaises(ConnectorError):
            GoogleDriveConnector(
                client_secret_file=str(client_secret_file),
                token_file=str(token_file),
            ).fetch_records()

    def test_input_service_skips_failed_connector_and_keeps_other_events(self):
        service = InputLayerService(
            connectors=[
                GmailConnector(messages=[SAMPLE_GMAIL_RECORD]),
                GoogleDriveConnector(
                    client_secret_file="missing-client-secret.json",
                    token_file="missing-drive-token.json",
                ),
                HubSpotConnector(records=[SAMPLE_HUBSPOT_RECORD]),
            ]
        )
        events = service.sync_once()

        self.assertEqual(len(events), 2)
        self.assertEqual(len(service.last_errors), 1)
        self.assertEqual(service.last_errors[0]["connector"], "google_drive")
        self.assertTrue(any(run["status"] == "failed" for run in service.last_connector_runs))

    def test_input_service_reports_unconfigured_and_filtered_connectors(self):
        service = InputLayerService(
            connectors=[
                RSSConnector(feed_xml=""),
                GmailConnector(messages=[dict(SAMPLE_GMAIL_RECORD)]),
            ]
        )
        service.sync_manager.state_store.update(
            "gmail",
            cursor="gmail-message-001",
            last_sync_time="2099-01-01T00:00:00+00:00",
        )

        events = service.sync_once()

        self.assertEqual(events, [])
        runs = {run["connector"]: run for run in service.last_connector_runs}
        self.assertEqual(runs["rss"]["status"], "not_configured")
        self.assertEqual(runs["gmail"]["status"], "filtered_by_cursor")

    def test_input_service_publishes_five_categories(self):
        temp_dir = DATA_DIR / "input_test_docs_full"
        shutil.rmtree(temp_dir, ignore_errors=True)
        temp_dir.mkdir(parents=True, exist_ok=True)
        Path(temp_dir, "memo.txt").write_text("Customer onboarding checklist", encoding="utf-8")
        service = InputLayerService(
            connectors=[
                GmailConnector(messages=[SAMPLE_GMAIL_RECORD]),
                AsanaConnector(tasks=[SAMPLE_ASANA_RECORD]),
                LocalDirectoryConnector(directory=str(temp_dir), owner="writer@example.com"),
                RSSConnector(feed_xml=SAMPLE_RSS_XML, feed_name="research"),
                HubSpotConnector(records=[SAMPLE_HUBSPOT_RECORD]),
            ]
        )
        events = service.sync_once()
        self.assertEqual(len(events), 5)
        categories = {event.source_category for event in events}
        self.assertEqual(categories, {"email", "project", "document", "network", "crm"})
        self.assertEqual(len(get_bus().read("stream:organizational_events")), 5)

    def test_input_service_supports_outlook_feishu_and_jira_without_breaking_categories(self):
        temp_dir = DATA_DIR / "input_test_docs_extended"
        shutil.rmtree(temp_dir, ignore_errors=True)
        temp_dir.mkdir(parents=True, exist_ok=True)
        Path(temp_dir, "memo.txt").write_text("Customer onboarding checklist", encoding="utf-8")
        service = InputLayerService(
            connectors=[
                GmailConnector(messages=[SAMPLE_GMAIL_RECORD]),
                OutlookConnector(messages=[SAMPLE_OUTLOOK_RECORD]),
                AsanaConnector(tasks=[SAMPLE_ASANA_RECORD]),
                FeishuConnector(tasks=[SAMPLE_FEISHU_RECORD]),
                JiraConnector(issues=[SAMPLE_JIRA_RECORD]),
                LocalDirectoryConnector(directory=str(temp_dir), owner="writer@example.com"),
                RSSConnector(feed_xml=SAMPLE_RSS_XML, feed_name="research"),
                HubSpotConnector(records=[SAMPLE_HUBSPOT_RECORD]),
            ]
        )
        events = service.sync_once()
        self.assertEqual(len(events), 8)
        sources = {event.source for event in events}
        self.assertTrue({"outlook", "feishu", "jira"}.issubset(sources))

    def test_input_service_recovers_from_invalid_gmail_cursor_once(self):
        message_payload = {
            "id": "gmail-reset-001",
            "threadId": "thread-reset-001",
            "internalDate": "1773993600000",
            "payload": {
                "headers": [
                    {"name": "From", "value": "ceo@example.com"},
                    {"name": "To", "value": "ops@example.com"},
                    {"name": "Subject", "value": "Cursor reset test"},
                    {"name": "Date", "value": "Fri, 20 Mar 2026 10:00:00 +0000"},
                ],
                "parts": [{"mimeType": "text/plain", "body": {"data": encode_gmail_body("Recovered body")}}],
            },
        }
        provider = CursorResetGmailProvider("stale-page-token", message_payload)
        dedup_path = DATA_DIR / "gmail_cursor_reset_dedup.json"
        dedup_path.unlink(missing_ok=True)
        service = InputLayerService(
            connectors=[GmailConnector(provider=provider, query="in:inbox", max_results=20)],
            deduplicator=Deduplicator(state_path=dedup_path),
        )
        service.sync_manager.state_store.update(
            "gmail",
            cursor="stale-page-token",
            last_sync_time="2026-03-20T08:00:00+00:00",
        )

        events = service.sync_once()

        self.assertEqual(len(events), 1)
        self.assertEqual(provider.calls[-1], None)
        self.assertTrue(all(call == "stale-page-token" for call in provider.calls[:-1]))
        self.assertIsNotNone(service.sync_manager.state_store.get("gmail"))
        run = service.last_connector_runs[0]
        self.assertEqual(run["status"], "published")
        self.assertTrue(run["cursor_reset"])

    def test_input_service_recovers_from_invalid_asana_cursor_once(self):
        provider = CursorResetAsanaProvider("stale-offset-token")
        dedup_path = DATA_DIR / "asana_cursor_reset_dedup.json"
        dedup_path.unlink(missing_ok=True)
        service = InputLayerService(
            connectors=[AsanaConnector(provider=provider, project_gid="proj-123", max_results=10)],
            deduplicator=Deduplicator(state_path=dedup_path),
        )
        service.sync_manager.state_store.update(
            "asana",
            cursor="stale-offset-token",
            last_sync_time="2026-03-20T08:00:00+00:00",
        )

        events = service.sync_once()

        self.assertEqual(len(events), 1)
        self.assertEqual(provider.list_calls[-1], None)
        self.assertTrue(all(call == "stale-offset-token" for call in provider.list_calls[:-1]))
        self.assertIsNotNone(service.sync_manager.state_store.get("asana"))
        run = service.last_connector_runs[0]
        self.assertEqual(run["status"], "published")
        self.assertTrue(run["cursor_reset"])

    def test_build_default_service_wires_rss_settings_into_feed_provider(self):
        with patch.dict(
            os.environ,
            {
                "RSS_FEED_URLS": "https://example.com/rss.xml,https://example.org/feed.xml",
                "RSS_REQUEST_TIMEOUT_SECONDS": "7",
            },
            clear=False,
        ):
            service = input_main.build_default_service()

        rss_connector = next(connector for connector in service.connectors if connector.name == "rss")

        self.assertIsInstance(rss_connector.feed_provider, RSSURLProvider)
        self.assertEqual(rss_connector.feed_provider.feed_urls, ["https://example.com/rss.xml", "https://example.org/feed.xml"])
        self.assertEqual(rss_connector.feed_provider.timeout_seconds, 7)
        self.assertEqual(rss_connector.feed_provider.max_items_per_feed, 10)

    def test_input_main_prints_connector_level_summary(self):
        fake_service = type(
            "FakeService",
            (),
            {
                "last_connector_runs": [
                    {
                        "connector": "rss",
                        "status": "published",
                        "fetched_count": 10,
                        "filtered_count": 10,
                        "published_count": 8,
                        "error": None,
                    },
                    {
                        "connector": "gmail",
                        "status": "failed",
                        "fetched_count": 0,
                        "filtered_count": 0,
                        "published_count": 0,
                        "error": "token expired",
                    },
                ],
                "last_errors": [],
                "sync_once": lambda self: [object(), object()],
            },
        )()

        with patch("input_layer.main.load_standard_env_defaults"), patch(
            "input_layer.main._warn_if_conda_python_is_not_active"
        ), patch(
            "input_layer.main.get_input_layer_config"
        ), patch(
            "input_layer.main.build_default_service",
            return_value=fake_service,
        ), patch("input_layer.main._append_event_log"), patch(
            "input_layer.main._append_runtime_log"
        ), patch("sys.stdout", new_callable=io.StringIO) as stdout:
            input_main.main(["--oneshot"])

        output = stdout.getvalue()
        self.assertIn("rss: published (fetched=10, filtered=10, published=8)", output)
        self.assertIn("gmail: failed (fetched=0, filtered=0, published=0) error=token expired", output)
        self.assertIn("Input layer published 2 events", output)


if __name__ == "__main__":
    unittest.main()
