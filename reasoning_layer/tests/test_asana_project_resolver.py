from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_asana_project_resolver.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import AsanaSettings
from reasoning_layer.automation.asana_project_resolver import AsanaProjectResolutionError, AsanaProjectResolver


class FakeAsanaProvider:
    def __init__(self, workspaces: list[dict], projects_by_workspace: dict[str, list[dict]]):
        self.workspaces = workspaces
        self.projects_by_workspace = projects_by_workspace

    def list_workspaces(self) -> list[dict]:
        return list(self.workspaces)

    def list_workspace_projects(self, workspace_gid: str) -> list[dict]:
        return list(self.projects_by_workspace.get(workspace_gid, []))


class AsanaProjectResolverTests(unittest.TestCase):
    def test_resolves_unique_project_name_case_insensitively(self):
        resolver = AsanaProjectResolver(
            settings=AsanaSettings(
                access_token="token",
                project_gid=None,
                max_results=50,
                request_timeout_seconds=30,
                project_name="  skylar launch plan  ",
            ),
            provider=FakeAsanaProvider(
                workspaces=[{"gid": "ws-1", "name": "Primary"}],
                projects_by_workspace={
                    "ws-1": [
                        {"gid": "project-1", "name": "Skylar Launch Plan", "archived": False},
                    ]
                },
            ),
        )

        resolved = resolver.resolve()

        self.assertEqual(resolved.project_gid, "project-1")
        self.assertEqual(resolved.project_name, "Skylar Launch Plan")
        self.assertEqual(resolved.workspace_name, "Primary")

    def test_ignores_archived_projects(self):
        resolver = AsanaProjectResolver(
            settings=AsanaSettings(
                access_token="token",
                project_gid=None,
                max_results=50,
                request_timeout_seconds=30,
                project_name="Skylar Launch Plan",
            ),
            provider=FakeAsanaProvider(
                workspaces=[{"gid": "ws-1", "name": "Primary"}],
                projects_by_workspace={
                    "ws-1": [
                        {"gid": "project-archived", "name": "Skylar Launch Plan", "archived": True},
                        {"gid": "project-active", "name": "Skylar Launch Plan", "archived": False},
                    ]
                },
            ),
        )

        resolved = resolver.resolve()

        self.assertEqual(resolved.project_gid, "project-active")

    def test_raises_when_project_name_is_missing(self):
        resolver = AsanaProjectResolver(
            settings=AsanaSettings(
                access_token="token",
                project_gid=None,
                max_results=50,
                request_timeout_seconds=30,
                project_name=None,
            ),
            provider=FakeAsanaProvider(workspaces=[], projects_by_workspace={}),
        )

        with self.assertRaises(AsanaProjectResolutionError):
            resolver.resolve()

    def test_raises_when_project_name_is_not_found(self):
        resolver = AsanaProjectResolver(
            settings=AsanaSettings(
                access_token="token",
                project_gid=None,
                max_results=50,
                request_timeout_seconds=30,
                project_name="Skylar Launch Plan",
            ),
            provider=FakeAsanaProvider(
                workspaces=[{"gid": "ws-1", "name": "Primary"}],
                projects_by_workspace={"ws-1": [{"gid": "other", "name": "Another Project", "archived": False}]},
            ),
        )

        with self.assertRaises(AsanaProjectResolutionError) as ctx:
            resolver.resolve()

        self.assertIn("was not found", str(ctx.exception))

    def test_raises_when_multiple_active_projects_match(self):
        resolver = AsanaProjectResolver(
            settings=AsanaSettings(
                access_token="token",
                project_gid=None,
                max_results=50,
                request_timeout_seconds=30,
                project_name="Skylar Launch Plan",
            ),
            provider=FakeAsanaProvider(
                workspaces=[
                    {"gid": "ws-1", "name": "Primary"},
                    {"gid": "ws-2", "name": "Secondary"},
                ],
                projects_by_workspace={
                    "ws-1": [{"gid": "project-1", "name": "Skylar Launch Plan", "archived": False}],
                    "ws-2": [{"gid": "project-2", "name": "Skylar Launch Plan", "archived": False}],
                },
            ),
        )

        with self.assertRaises(AsanaProjectResolutionError) as ctx:
            resolver.resolve()

        self.assertIn("matched multiple active projects", str(ctx.exception))
        self.assertIn("project-1", str(ctx.exception))
        self.assertIn("project-2", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
