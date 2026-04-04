from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib import error, request

from common.config import AsanaSettings, load_asana_settings
from input_layer.connectors.asana import AsanaAPIProvider, AsanaConnector


@dataclass(frozen=True)
class ExistingAsanaTaskMatch:
    task_gid: str
    classification: str
    duplicate_task_gids: tuple[str, ...] = ()


class AsanaTaskPublisherError(RuntimeError):
    """Raised when the automation worker cannot create an Asana task."""


@dataclass
class AsanaTaskPublisher:
    settings: AsanaSettings = field(default_factory=load_asana_settings)
    provider: AsanaAPIProvider | None = None
    sender_field_gid: str | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        if self.provider is None and self.settings.access_token:
            self.provider = AsanaAPIProvider(
                access_token=self.settings.access_token,
                timeout_seconds=self.settings.request_timeout_seconds,
            )

    def create_task(
        self,
        *,
        title: str,
        notes: str,
        due_on: str | None = None,
        assignee: str | None = None,
    ) -> str:
        if not self.settings.is_configured:
            raise AsanaTaskPublisherError("asana project gid or token is not configured")

        data: dict[str, object] = {
            "name": title[:200],
            "notes": notes,
            "projects": [self.settings.project_gid],
        }
        if due_on:
            data["due_on"] = due_on
        if assignee:
            data["assignee"] = assignee

        payload = json.dumps({"data": data}).encode("utf-8")
        req = request.Request(
            AsanaConnector.API_BASE_URL + "/tasks",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.settings.access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=self.settings.request_timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            raise AsanaTaskPublisherError(self._http_error_message(exc)) from exc
        except error.URLError as exc:
            raise AsanaTaskPublisherError(f"failed to reach asana api: {exc.reason}") from exc
        except TimeoutError as exc:
            raise AsanaTaskPublisherError("asana api request timed out") from exc
        except json.JSONDecodeError as exc:
            raise AsanaTaskPublisherError(f"failed to decode asana create-task response: {exc}") from exc

        task = body.get("data") or {}
        task_gid = str(task.get("gid", "")).strip()
        if not task_gid:
            raise AsanaTaskPublisherError("asana create-task response did not include a task gid")
        return task_gid

    def sync_sender_field(self, *, task_gid: str, sender_value: str) -> str:
        normalized_sender = str(sender_value or "").strip()
        if not normalized_sender:
            raise AsanaTaskPublisherError("sender value is empty")
        field_gid = self._ensure_sender_field_gid()
        if self.provider is None:
            raise AsanaTaskPublisherError("asana api provider is not configured")
        try:
            self.provider.update_task_custom_field_text_value(
                task_gid=task_gid,
                field_gid=field_gid,
                value=normalized_sender,
            )
        except Exception as exc:
            raise AsanaTaskPublisherError(f"failed to update sender custom field: {exc}") from exc
        return field_gid

    def find_existing_task_by_gmail_message_id(self, gmail_message_id: str) -> ExistingAsanaTaskMatch | None:
        if not self.settings.is_configured:
            raise AsanaTaskPublisherError("asana project gid or token is not configured")
        if self.provider is None:
            raise AsanaTaskPublisherError("asana api provider is not configured")

        target_message_id = str(gmail_message_id or "").strip()
        if not target_message_id:
            return None

        matches: list[ExistingAsanaTaskMatch] = []
        next_cursor: str | None = None
        try:
            while True:
                task_refs, next_cursor = self.provider.list_project_task_refs(
                    project_gid=self.settings.project_gid,
                    cursor=next_cursor,
                    limit=100,
                )
                if not task_refs:
                    break
                for task_ref in task_refs:
                    task_gid = str(task_ref.get("gid", "")).strip()
                    if not task_gid:
                        continue
                    task = self.provider.get_task(task_gid)
                    notes = str(task.get("notes", "") or "")
                    if self.extract_gmail_message_id(notes) != target_message_id:
                        continue
                    matches.append(
                        ExistingAsanaTaskMatch(
                            task_gid=task_gid,
                            classification=self._extract_classification(notes),
                        )
                    )
                if not next_cursor:
                    break
        except Exception as exc:
            raise AsanaTaskPublisherError(f"failed to query existing asana tasks: {exc}") from exc

        if not matches:
            return None
        if len(matches) > 1:
            duplicate_ids = tuple(match.task_gid for match in matches)
            print(
                "gmail auto todo duplicate anomaly: "
                f"message_id={target_message_id} matched existing asana tasks {duplicate_ids}"
            )
            first = matches[0]
            return ExistingAsanaTaskMatch(
                task_gid=first.task_gid,
                classification=first.classification,
                duplicate_task_gids=duplicate_ids,
            )
        return matches[0]

    def _http_error_message(self, exc: error.HTTPError) -> str:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {}
        errors = payload.get("errors") or []
        message = "; ".join(item.get("message", "") for item in errors if item.get("message"))
        if message:
            return f"asana api error {exc.code}: {message}"
        return f"asana api error {exc.code}: {exc.reason}"

    def extract_gmail_message_id(self, notes: str) -> str:
        match = re.search(r"(?im)^Gmail message_id:\s*(\S+)\s*$", notes or "")
        if not match:
            return ""
        return match.group(1).strip()

    def extract_sender_raw_value(self, notes: str) -> str:
        match = re.search(r"(?im)^From:\s*(.+?)\s*$", notes or "")
        if not match:
            return ""
        return match.group(1).strip()

    def _ensure_sender_field_gid(self) -> str:
        if not self.settings.is_configured:
            raise AsanaTaskPublisherError("asana project gid or token is not configured")
        if self.provider is None:
            raise AsanaTaskPublisherError("asana api provider is not configured")
        if self.sender_field_gid:
            return self.sender_field_gid

        matches = []
        try:
            for setting in self.provider.list_project_custom_field_settings(self.settings.project_gid):
                custom_field = setting.get("custom_field") or {}
                name = str(custom_field.get("name", "")).strip()
                if name != "Sender":
                    continue
                field_gid = str(custom_field.get("gid", "")).strip()
                resource_subtype = str(custom_field.get("resource_subtype", "")).strip().lower()
                field_type = str(custom_field.get("type", "")).strip().lower()
                matches.append(
                    {
                        "gid": field_gid,
                        "resource_subtype": resource_subtype,
                        "type": field_type,
                    }
                )
        except Exception as exc:
            raise AsanaTaskPublisherError(f"failed to inspect project custom fields: {exc}") from exc

        if len(matches) > 1:
            duplicate_ids = [match["gid"] for match in matches if match["gid"]]
            raise AsanaTaskPublisherError(
                "multiple 'Sender' custom fields exist in the target Asana project: "
                + ", ".join(duplicate_ids)
            )

        if matches:
            match = matches[0]
            if not self._is_text_field(match["resource_subtype"], match["type"]):
                raise AsanaTaskPublisherError(
                    "existing Asana custom field 'Sender' is not a text field"
                )
            self.sender_field_gid = match["gid"]
            return self.sender_field_gid

        try:
            project = self.provider.get_project(self.settings.project_gid)
        except Exception as exc:
            raise AsanaTaskPublisherError(f"failed to fetch Asana project for Sender field setup: {exc}") from exc
        workspace = project.get("workspace") or {}
        workspace_gid = str(workspace.get("gid", "")).strip()
        if not workspace_gid:
            raise AsanaTaskPublisherError("target Asana project does not expose a workspace gid")

        try:
            custom_field = self.provider.create_text_custom_field(
                workspace_gid=workspace_gid,
                field_name="Sender",
            )
            field_gid = str(custom_field.get("gid", "")).strip()
            if not field_gid:
                raise AsanaTaskPublisherError("asana custom field creation did not return a gid")
            self.provider.add_custom_field_to_project(
                project_gid=self.settings.project_gid,
                custom_field_gid=field_gid,
            )
        except AsanaTaskPublisherError:
            raise
        except Exception as exc:
            raise AsanaTaskPublisherError(f"failed to create project Sender field: {exc}") from exc

        self.sender_field_gid = field_gid
        return self.sender_field_gid

    def _is_text_field(self, resource_subtype: str, field_type: str) -> bool:
        return resource_subtype == "text" or field_type == "text"

    def _extract_classification(self, notes: str) -> str:
        match = re.search(r"(?im)^Classification:\s*(.+?)\s*$", notes or "")
        if not match:
            return ""
        return match.group(1).strip()
