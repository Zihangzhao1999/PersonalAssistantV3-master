from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for sync_credentials.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from input_layer.main import build_default_service
from input_layer.connectors.base import ConnectorError


MANAGED_CONNECTORS = {"gmail", "google_drive", "asana"}


def main() -> None:
    service = build_default_service()
    summaries: list[dict] = []
    for connector in service.connectors:
        if connector.name not in MANAGED_CONNECTORS:
            continue
        try:
            prepared = service.auth_manager.prepare_connector(connector)
            record = service.auth_manager.credential_store.get(prepared.name) or {}
            summaries.append(
                {
                    "integration_id": prepared.name,
                    "status": record.get("status", prepared.config.get("auth_status", "unmanaged")),
                    "credential_type": record.get("credential_type", prepared.config.get("credential_type")),
                    "credential_ref": record.get("credential_ref", prepared.config.get("credential_ref")),
                    "last_validated_at": record.get("last_validated_at", prepared.config.get("last_validated_at")),
                    "expires_at": record.get("expires_at", prepared.config.get("expires_at")),
                    "last_error": record.get("last_error", prepared.config.get("last_auth_error")),
                }
            )
        except ConnectorError as exc:
            record = service.auth_manager.credential_store.get(connector.name) or {}
            summaries.append(
                {
                    "integration_id": connector.name,
                    "status": record.get("status", "invalid"),
                    "credential_type": record.get("credential_type"),
                    "credential_ref": record.get("credential_ref"),
                    "last_validated_at": record.get("last_validated_at"),
                    "expires_at": record.get("expires_at"),
                    "last_error": str(exc),
                }
            )
    print(json.dumps({"credentials": summaries}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
