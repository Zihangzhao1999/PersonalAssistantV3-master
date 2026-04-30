from __future__ import annotations

from collections import deque
import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree
import io
import sys
import zipfile

from .base import BaseConnector, ConnectorError
from common.utils import sanitize_text


class GoogleDriveConnector(BaseConnector):
    GOOGLE_DOC_MIME = "application/vnd.google-apps.document"
    FOLDER_MIME = "application/vnd.google-apps.folder"
    PDF_MIME = "application/pdf"
    DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    DIRECT_TEXT_MIME_TYPES = {
        "text/plain",
        "text/markdown",
        "application/json",
        "text/csv",
    }

    def __init__(self, provider: Any | None = None, **config):
        super().__init__(name="google_drive", source_category="document", config=config)
        self.provider = provider

    def fetch_records(self, cursor: str | None = None) -> list[dict[str, Any]]:
        provider = self.provider or self._build_provider()
        page_size = int(self.config.get("page_size", 100))
        max_chars = int(self.config.get("max_content_chars", 12000))
        folder_name = self.config.get("folder_name")
        configured_folder_id = self.config.get("folder_id")
        shared_drive_id = self.config.get("shared_drive_id")
        include_shared_drives = bool(self.config.get("include_shared_drives", True))

        folder_id = configured_folder_id or self._resolve_folder_id(folder_name)
        if folder_id:
            files = self._walk_folder_tree(
                provider=provider,
                folder_id=folder_id,
                page_size=page_size,
                shared_drive_id=shared_drive_id,
                include_shared_drives=include_shared_drives,
            )
        else:
            files = self._list_flat_files(
                provider=provider,
                page_size=page_size,
                shared_drive_id=shared_drive_id,
                include_shared_drives=include_shared_drives,
                cursor=cursor,
            )

        records = []
        seen_ids: set[str] = set()
        for file_item in files:
            file_id = file_item.get("id", "")
            mime_type = file_item.get("mimeType", "")
            if not file_id or file_id in seen_ids or mime_type == self.FOLDER_MIME:
                continue
            seen_ids.add(file_id)
            text = self._read_supported_text(provider, file_item, max_chars=max_chars)
            if not text:
                continue
            records.append(
                {
                    "file_id": file_id,
                    "file_name": file_item.get("name", ""),
                    "text": text,
                    "mime_type": mime_type,
                    "modified_time": file_item.get("modifiedTime", ""),
                    "owner": self._owner_email(file_item),
                    "web_view_link": file_item.get("webViewLink", ""),
                }
            )
        return records

    def create_document(self, title: str, content: str, folder_id: str | None = None) -> dict[str, Any]:
        """Create a new Google Docs document."""
        provider = self.provider or self._build_provider()
        resolved_folder = self._resolve_folder_id(folder_id)
        return provider.create_google_doc(title, content, resolved_folder)

    def _resolve_folder_id(self, folder_name_or_id: str | None) -> str | None:
        """Resolve a folder name to ID. If already an ID, return as-is."""
        if not folder_name_or_id:
            folder_name_or_id = self.config.get("folder_name")
        if not folder_name_or_id:
            return None
        if not folder_name_or_id.strip():
            return None
        # Check if it looks like a Drive folder ID (33-char alphanumeric)
        if len(folder_name_or_id) > 20 and "/" not in folder_name_or_id:
            return folder_name_or_id  # Assume it's an ID
        # Try to resolve name to ID
        provider = self.provider or self._build_provider()
        folder_id = provider.find_folder_by_name(folder_name_or_id)
        if folder_id:
            return folder_id
        return None  # Don't return folder name - only IDs are valid

    def _build_provider(self):
        client_secret_file = self.config.get("client_secret_file")
        token_file = self.config.get("token_file")
        if not client_secret_file or not token_file:
            raise ConnectorError("google drive oauth files are not configured")
        if not Path(client_secret_file).exists():
            raise ConnectorError(f"google drive client secret file does not exist: {client_secret_file}")
        if not Path(token_file).exists():
            raise ConnectorError(f"google drive token file does not exist: {token_file}")
        return GoogleDriveAPIProvider.from_config(self.config)

    def _walk_folder_tree(
        self,
        provider,
        folder_id: str,
        page_size: int,
        shared_drive_id: str | None,
        include_shared_drives: bool,
    ) -> list[dict[str, Any]]:
        collected = []
        queue = deque([folder_id])
        visited_folders: set[str] = set()
        while queue:
            current = queue.popleft()
            if current in visited_folders:
                continue
            visited_folders.add(current)
            page_token: str | None = None
            while True:
                files, next_token = provider.list_files(
                    parent_id=current,
                    page_token=page_token,
                    page_size=page_size,
                    shared_drive_id=shared_drive_id,
                    include_shared_drives=include_shared_drives,
                )
                for file_item in files:
                    if file_item.get("mimeType") == self.FOLDER_MIME:
                        queue.append(file_item.get("id", ""))
                    collected.append(file_item)
                if not next_token:
                    break
                page_token = next_token
        return collected

    def _list_flat_files(
        self,
        provider,
        page_size: int,
        shared_drive_id: str | None,
        include_shared_drives: bool,
        cursor: str | None,
    ) -> list[dict[str, Any]]:
        collected = []
        page_token = cursor
        while True:
            files, next_token = provider.list_files(
                parent_id=None,
                page_token=page_token,
                page_size=page_size,
                shared_drive_id=shared_drive_id,
                include_shared_drives=include_shared_drives,
            )
            collected.extend(files)
            if not next_token:
                break
            page_token = next_token
        return collected

    def _read_supported_text(self, provider, file_item: dict[str, Any], max_chars: int) -> str | None:
        file_id = file_item.get("id", "")
        mime_type = file_item.get("mimeType", "")
        if mime_type == self.GOOGLE_DOC_MIME:
            text = provider.export_google_doc(file_id)
        elif mime_type in self.DIRECT_TEXT_MIME_TYPES:
            text = provider.download_text_file(file_id)
        elif mime_type == self.DOCX_MIME:
            text = self._extract_docx_text(provider.download_file_bytes(file_id))
        elif mime_type == self.PDF_MIME:
            text = self._extract_pdf_text(provider.download_file_bytes(file_id))
        else:
            return None
        if not text:
            return None
        return sanitize_text(text)[:max_chars]

    def _owner_email(self, file_item: dict[str, Any]) -> str:
        owners = file_item.get("owners") or []
        if not owners:
            return "google-drive-user"
        owner = owners[0]
        return owner.get("emailAddress") or owner.get("displayName") or "google-drive-user"

    def _extract_docx_text(self, payload: bytes) -> str | None:
        if not payload:
            return None
        try:
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                document_xml = archive.read("word/document.xml")
        except Exception as exc:
            raise ConnectorError(f"failed to parse docx file: {exc}") from exc

        try:
            root = ElementTree.fromstring(document_xml)
        except ElementTree.ParseError as exc:
            raise ConnectorError(f"failed to parse docx xml: {exc}") from exc

        namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs = []
        for paragraph in root.findall(".//w:p", namespace):
            fragments = [node.text or "" for node in paragraph.findall(".//w:t", namespace)]
            text = "".join(fragments).strip()
            if text:
                paragraphs.append(text)
        return "\n".join(paragraphs).strip() or None

    def _extract_pdf_text(self, payload: bytes) -> str | None:
        if not payload:
            return None
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ConnectorError(
                f"pdf parsing dependency 'pypdf' is not installed in the current interpreter ({sys.executable}); "
                "run the input layer with the conda agentdemo environment or install pypdf for this Python"
            ) from exc

        try:
            reader = PdfReader(io.BytesIO(payload))
            text = "\n".join((page.extract_text() or "").strip() for page in reader.pages)
        except Exception as exc:
            raise ConnectorError(f"failed to parse pdf file: {exc}") from exc
        cleaned = text.strip()
        return cleaned or None


class GoogleDriveAPIProvider:
    SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
    FOLDER_MIME = "application/vnd.google-apps.folder"

    def __init__(self, service):
        self.service = service

    @classmethod
    def from_config(cls, config: dict[str, Any]):
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise ConnectorError("google drive dependencies are not installed") from exc

        token_file = config.get("token_file")
        if not token_file:
            raise ConnectorError("google drive oauth token file is not configured")

        cls._ensure_drive_scope(token_file)
        try:
            credentials = Credentials.from_authorized_user_file(token_file, cls.SCOPES)
        except Exception as exc:
            raise ConnectorError(f"failed to load google drive token file: {exc}") from exc

        try:
            if not credentials.valid:
                if credentials.expired and credentials.refresh_token:
                    credentials.refresh(Request())
                else:
                    raise ConnectorError(
                        "google drive token is invalid or expired; please re-import the shared token.json with Google Drive readonly scope"
                    )
            service = build("drive", "v3", credentials=credentials, cache_discovery=False)
        except Exception as exc:
            if isinstance(exc, ConnectorError):
                raise
            raise ConnectorError(f"failed to initialize google drive client: {exc}") from exc
        return cls(service)

    @classmethod
    def _ensure_drive_scope(cls, token_file: str) -> None:
        try:
            payload = json.loads(Path(token_file).read_text(encoding="utf-8"))
        except Exception:
            return
        scopes = payload.get("scopes")
        if not scopes:
            return
        if cls.SCOPES[0] not in scopes:
            raise ConnectorError(
                "google drive token does not include drive.readonly; please re-import the shared token.json with both Gmail and Google Drive readonly scopes"
            )

    def list_files(
        self,
        parent_id: str | None,
        page_token: str | None,
        page_size: int,
        shared_drive_id: str | None,
        include_shared_drives: bool,
    ) -> tuple[list[dict[str, Any]], str | None]:
        kwargs = {
            "pageSize": page_size,
            "pageToken": page_token,
            "fields": "nextPageToken, files(id, name, mimeType, modifiedTime, owners(emailAddress,displayName), webViewLink)",
            "q": f"'{parent_id}' in parents and trashed = false" if parent_id else "trashed = false",
        }
        if shared_drive_id:
            kwargs.update(
                {
                    "corpora": "drive",
                    "driveId": shared_drive_id,
                    "includeItemsFromAllDrives": True,
                    "supportsAllDrives": True,
                }
            )
        elif include_shared_drives:
            kwargs.update(
                {
                    "includeItemsFromAllDrives": True,
                    "supportsAllDrives": True,
                }
            )
        try:
            response = self.service.files().list(**kwargs).execute()
        except Exception as exc:
            raise ConnectorError(f"failed to list google drive files: {exc}") from exc
        return response.get("files", []), response.get("nextPageToken")

    def export_google_doc(self, file_id: str) -> str:
        try:
            payload = self.service.files().export(fileId=file_id, mimeType="text/plain").execute()
        except Exception as exc:
            raise ConnectorError(f"failed to export google doc {file_id}: {exc}") from exc
        return payload.decode("utf-8", errors="ignore") if isinstance(payload, bytes) else str(payload)

    def download_text_file(self, file_id: str) -> str:
        try:
            payload = self.service.files().get_media(fileId=file_id).execute()
        except Exception as exc:
            raise ConnectorError(f"failed to download google drive file {file_id}: {exc}") from exc
        return payload.decode("utf-8", errors="ignore") if isinstance(payload, bytes) else str(payload)

    def download_file_bytes(self, file_id: str) -> bytes:
        try:
            payload = self.service.files().get_media(fileId=file_id).execute()
        except Exception as exc:
            raise ConnectorError(f"failed to download google drive file {file_id}: {exc}") from exc
        if isinstance(payload, bytes):
            return payload
        return str(payload).encode("utf-8", errors="ignore")

    def find_folder_by_name(self, folder_name: str) -> str | None:
        """Find a Drive folder by name and return its ID, or None if not found."""
        try:
            response = self.service.files().list(
                q=f"name='{folder_name}' and mimeType='{self.FOLDER_MIME}' and trashed=false",
                spaces="drive",
                fields="files(id, name)",
                includeItemsFromAllDrives=True,
                supportsAllDrives=True,
            ).execute()
            files = response.get("files", [])
            if files:
                return files[0].get("id")
            return None
        except Exception:
            return None

    def create_google_doc(self, title: str, content: str, folder_id: str | None = None) -> dict[str, Any]:
        """Create a new Google Docs document with the given title and text content."""
        google_doc_mime = "application/vnd.google-apps.document"
        # Create the document metadata
        body: dict[str, Any] = {"name": title, "mimeType": google_doc_mime}
        if folder_id:
            body["parents"] = [folder_id]

        try:
            file = self.service.files().create(body=body, media_body=None).execute()
        except Exception as exc:
            raise ConnectorError(f"failed to create google doc: {exc}") from exc

        file_id = file.get("id")
        if not file_id:
            raise ConnectorError("created google doc has no id")

        # Now update the document content via the documents API
        try:
            from googleapiclient.discovery import build as doc_build
            docs_service = doc_build("docs", "v1", credentials=self.service._credentials, cache_discovery=False)
            docs_service.documents().batchUpdate(
                documentId=file_id,
                body={
                    "requests": [{
                        "insertText": {
                            "location": {"index": 0},
                            "text": content + "\n"
                        }
                    }]
                }
            ).execute()
        except Exception:
            # If docs API fails, document was still created with title - not a fatal error
            pass

        return {
            "id": file_id,
            "name": title,
            "mime_type": google_doc_mime,
            "web_view_link": file.get("webViewLink", f"https://docs.google.com/document/d/{file_id}"),
        }
