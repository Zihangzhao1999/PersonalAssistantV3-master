from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for backfill_gmail_auto_todo_sender.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.local_runtime import bootstrap_gmail_secrets, configure_utf8_io
from common.runtime_env import load_standard_env_defaults
from reasoning_layer.automation.sender_field_backfill import SenderFieldBackfillService


def main() -> int:
    configure_utf8_io()
    load_standard_env_defaults()
    bootstrap_gmail_secrets()

    service = SenderFieldBackfillService()
    if not service.asana_settings.is_configured:
        raise SystemExit("Asana configuration is missing for Gmail Sender backfill.")

    summary = service.run()
    payload = {
        "target_project_gid": service.asana_settings.project_gid,
        "resolved_asana_project_name": service.resolved_asana_project_name,
        **summary,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
