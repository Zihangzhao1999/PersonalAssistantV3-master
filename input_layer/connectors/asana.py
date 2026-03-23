from __future__ import annotations

import json
from typing import Any, Callable
from urllib import error, parse, request

from .base import BaseConnector, ConnectorError


class AsanaConnector(BaseConnector):
    API_BASE_URL = "https://app.asana.com/api/1.0"

    def __init__(self, provider: Any | Callable[[str | None], list[dict]] | None = None, **config):
        super().__init__(name="asana", source_category="project", config=config)
        self.provider = provider

    def fetch_records(self, cursor: str | None = None) -> list[dict]:
        if self.config.get("auth_valid", True) is False:
            raise ConnectorError("asana token is invalid")
        if self.provider is not None:
            return self._fetch_from_provider(self.provider, cursor)
        if self._has_api_config():
            return self._fetch_from_provider(self._build_provider(), cursor)
        return list(self.config.get("tasks", []))

    def _has_api_config(self) -> bool:
        return bool(self.config.get("access_token") and self.config.get("project_gid"))

    def _build_provider(self):
        return AsanaAPIProvider.from_config(self.config)

    def _fetch_from_provider(self, provider, cursor: str | None) -> list[dict]:
        if callable(provider):
            return list(provider(cursor))
        if hasattr(provider, "get_project") and hasattr(provider, "list_project_task_refs") and hasattr(provider, "get_task"):
            return self._fetch_api_records(provider, cursor)
        if hasattr(provider, "fetch_records"):
            return list(provider.fetch_records(cursor=cursor))
        raise ConnectorError("asana provider does not support the expected interface")

    def _fetch_api_records(self, provider, cursor: str | None) -> list[dict]:
        project_gid = self.config.get("project_gid")
        if not project_gid:
            raise ConnectorError("asana project gid is not configured")
        max_results = max(int(self.config.get("max_results", 50)), 1)
        project = provider.get_project(project_gid)
        project_name = project.get("name", "")
        project_owner = self._extract_user_value(project.get("owner"))

        task_refs: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        next_cursor = cursor
        while len(task_refs) < max_results:
            page_size = min(100, max_results - len(task_refs))
            page_items, next_cursor = provider.list_project_task_refs(project_gid=project_gid, cursor=next_cursor, limit=page_size)
            if not page_items:
                break
            for item in page_items:
                task_gid = item.get("gid", "")
                if not task_gid or task_gid in seen_ids:
                    continue
                seen_ids.add(task_gid)
                task_refs.append(item)
                if len(task_refs) >= max_results:
                    break
            if not next_cursor:
                break

        records = []
        for task_ref in task_refs:
            task_gid = task_ref.get("gid", "")
            if not task_gid:
                continue
            details = provider.get_task(task_gid)
            records.append(self._map_task_record(details, project_gid=project_gid, project_name=project_name, project_owner=project_owner))
        return records

    def _map_task_record(self, task: dict[str, Any], project_gid: str, project_name: str, project_owner: str) -> dict[str, str]:
        memberships = task.get("memberships") or []
        selected_project = {}
        for membership in memberships:
            project = membership.get("project") or {}
            if project.get("gid") == project_gid:
                selected_project = project
                break
            if not selected_project and project:
                selected_project = project

        return {
            "task_id": task.get("gid", ""),
            "task_name": task.get("name", ""),
            "project": selected_project.get("name") or project_name,
            "assignee": self._extract_user_value(task.get("assignee")),
            "project_owner": project_owner,
            "status": "completed" if task.get("completed") else "in_progress",
            "due_date": task.get("due_on", ""),
            "description": task.get("notes", ""),
            "permalink_url": task.get("permalink_url", ""),
            "created_at": task.get("created_at", ""),
            "updated_at": task.get("modified_at") or task.get("created_at", ""),
        }

    def _extract_user_value(self, user: dict[str, Any] | None) -> str:
        if not user:
            return ""
        return user.get("email") or user.get("name") or ""


class AsanaAPIProvider:
    def __init__(self, access_token: str, timeout_seconds: int = 30):
        self.access_token = access_token
        self.timeout_seconds = timeout_seconds

    @classmethod
    def from_config(cls, config: dict[str, Any]):
        access_token = config.get("access_token")
        if not access_token:
            raise ConnectorError("asana access token is not configured")
        timeout_seconds = int(config.get("request_timeout_seconds", 30))
        return cls(access_token=access_token, timeout_seconds=timeout_seconds)

    def get_project(self, project_gid: str) -> dict[str, Any]:
        payload = self._request_json(
            f"/projects/{project_gid}",
            {"opt_fields": "gid,name,owner.gid,owner.name,owner.email"},
        )
        return payload.get("data", {})

    def list_project_task_refs(self, project_gid: str, cursor: str | None, limit: int) -> tuple[list[dict[str, Any]], str | None]:
        params = {
            "limit": min(max(limit, 1), 100),
            "opt_fields": "gid",
        }
        if cursor:
            params["offset"] = cursor
        payload = self._request_json(f"/projects/{project_gid}/tasks", params)
        next_page = payload.get("next_page") or {}
        return payload.get("data", []), next_page.get("offset")

    def get_task(self, task_gid: str) -> dict[str, Any]:
        payload = self._request_json(
            f"/tasks/{task_gid}",
            {
                "opt_fields": (
                    "gid,name,notes,permalink_url,completed,due_on,created_at,modified_at,"
                    "assignee.gid,assignee.name,assignee.email,"
                    "memberships.project.gid,memberships.project.name"
                )
            },
        )
        return payload.get("data", {})

    def _request_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        query = ""
        if params:
            query = "?" + parse.urlencode(params)
        req = request.Request(
            AsanaConnector.API_BASE_URL + path + query,
            headers={
                "Authorization": f"Bearer {self.access_token}",
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = self._http_error_message(exc)
            raise ConnectorError(detail) from exc
        except error.URLError as exc:
            raise ConnectorError(f"failed to reach asana api: {exc.reason}") from exc
        except TimeoutError as exc:
            raise ConnectorError("asana api request timed out") from exc
        except json.JSONDecodeError as exc:
            raise ConnectorError(f"failed to decode asana api response: {exc}") from exc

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
