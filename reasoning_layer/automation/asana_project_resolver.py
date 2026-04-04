from __future__ import annotations

from dataclasses import dataclass, field

from common.config import AsanaSettings, load_gmail_auto_todo_asana_settings
from common.utils import sanitize_text
from input_layer.connectors.asana import AsanaAPIProvider
from input_layer.connectors.base import ConnectorError


class AsanaProjectResolutionError(RuntimeError):
    """Raised when an Asana project name cannot be resolved to a unique gid."""


@dataclass(frozen=True)
class ResolvedAsanaProject:
    project_gid: str
    project_name: str
    workspace_gid: str
    workspace_name: str


@dataclass
class AsanaProjectResolver:
    settings: AsanaSettings = field(default_factory=load_gmail_auto_todo_asana_settings)
    provider: AsanaAPIProvider | None = None

    def __post_init__(self) -> None:
        if self.provider is None:
            access_token = (self.settings.access_token or "").strip()
            if access_token:
                self.provider = AsanaAPIProvider(
                    access_token=access_token,
                    timeout_seconds=self.settings.request_timeout_seconds,
                )

    def resolve(self) -> ResolvedAsanaProject:
        project_name = sanitize_text(self.settings.project_name or "").strip()
        if not project_name:
            raise AsanaProjectResolutionError("asana project name is not configured")
        if self.provider is None:
            raise AsanaProjectResolutionError("asana access token is not configured")

        normalized_target = self._normalize_name(project_name)
        try:
            workspaces = self.provider.list_workspaces()
        except ConnectorError as exc:
            raise AsanaProjectResolutionError(str(exc)) from exc

        matches: list[ResolvedAsanaProject] = []
        for workspace in workspaces:
            workspace_gid = str(workspace.get("gid", "")).strip()
            if not workspace_gid:
                continue
            workspace_name = sanitize_text(str(workspace.get("name", "")).strip())
            try:
                projects = self.provider.list_workspace_projects(workspace_gid)
            except ConnectorError as exc:
                raise AsanaProjectResolutionError(str(exc)) from exc
            for project in projects:
                if bool(project.get("archived")):
                    continue
                candidate_name = sanitize_text(str(project.get("name", "")).strip())
                if self._normalize_name(candidate_name) != normalized_target:
                    continue
                candidate_gid = str(project.get("gid", "")).strip()
                if not candidate_gid:
                    continue
                matches.append(
                    ResolvedAsanaProject(
                        project_gid=candidate_gid,
                        project_name=candidate_name or project_name,
                        workspace_gid=workspace_gid,
                        workspace_name=workspace_name,
                    )
                )

        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise AsanaProjectResolutionError(f"asana project named {project_name!r} was not found in accessible workspaces")

        candidates = "; ".join(
            f"{item.project_name} [{item.project_gid}] in {item.workspace_name or item.workspace_gid}"
            for item in matches
        )
        raise AsanaProjectResolutionError(
            f"asana project name {project_name!r} matched multiple active projects: {candidates}"
        )

    def _normalize_name(self, value: str) -> str:
        return sanitize_text(value).strip().casefold()
