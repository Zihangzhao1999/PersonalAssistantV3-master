from __future__ import annotations

import argparse
import importlib.util
import json
import time
from pathlib import Path
from urllib import request

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for output_layer docker smoke")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import redis

from common.constants import CHANNEL_OUTPUT_EMAIL_DRAFTS, CHANNEL_OUTPUT_TASKS


def _request_json(method: str, url: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def _poll(predicate, timeout_seconds: int, label: str) -> dict:
    deadline = time.time() + timeout_seconds
    last_value: dict = {}
    while time.time() < deadline:
        last_value = predicate()
        if last_value:
            return last_value
        time.sleep(1)
    raise TimeoutError(f"Timed out waiting for {label}")


def _poll_json(url: str, timeout_seconds: int, label: str, key: str) -> dict:
    def _fetch() -> dict:
        payload = _request_json("GET", url)
        return payload if payload.get(key) else {}

    return _poll(
        _fetch,
        timeout_seconds,
        label,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke-test the Output Layer Docker deployment.")
    parser.add_argument("--redis-url", default="redis://127.0.0.1:6379", help="Redis URL for output pub/sub")
    parser.add_argument("--output-base-url", default="http://127.0.0.1:8002", help="Output backend base URL")
    parser.add_argument("--timeout-seconds", type=int, default=30, help="Polling timeout for stored outputs")
    args = parser.parse_args()

    redis_client = redis.Redis.from_url(args.redis_url, decode_responses=True)
    task_payload = {
        "tasks": [
            {
                "task_id": "docker-task-1",
                "title": "Prepare launch readiness recap",
                "description": "Summarize blockers before Friday review.",
                "priority": "high",
                "assignee": "system",
                "due_date": "2026-03-27T00:00:00Z",
            }
        ],
        "reminder_summary": {"requires_attention": 1, "high_priority": 1},
    }
    draft_payload = {
        "drafts": [
            {
                "draft_id": "docker-draft-1",
                "subject": "Launch readiness follow-up",
                "body": "Please review the blockers and confirm the Friday checklist.",
                "to": ["alerts@example.com"],
                "cc": [],
                "requires_review": True,
                "status": "pending_review",
            }
        ]
    }

    health = _request_json("GET", f"{args.output_base_url}/health")
    if health.get("status") != "ok":
        raise RuntimeError(f"Unexpected health payload: {health}")

    redis_client.publish(CHANNEL_OUTPUT_TASKS, json.dumps(task_payload))
    redis_client.publish(CHANNEL_OUTPUT_EMAIL_DRAFTS, json.dumps(draft_payload))

    tasks = _poll_json(f"{args.output_base_url}/api/tasks", args.timeout_seconds, "task payload", "tasks")
    drafts = _poll_json(f"{args.output_base_url}/api/email-drafts", args.timeout_seconds, "draft payload", "drafts")
    notifications = _poll_json(
        f"{args.output_base_url}/api/notifications",
        args.timeout_seconds,
        "notification history",
        "notifications",
    )

    _request_json("POST", f"{args.output_base_url}/api/email-drafts/approve", {"draft_id": "docker-draft-1"})
    sent = _request_json("POST", f"{args.output_base_url}/api/email-drafts/send", {"draft_id": "docker-draft-1"})
    if sent.get("draft", {}).get("status") != "sent":
        raise RuntimeError(f"Expected sent draft, got: {sent}")

    latest_notifications = _request_json("GET", f"{args.output_base_url}/api/notifications")
    summary = {
        "health": health,
        "task_count": len(tasks.get("tasks", [])),
        "draft_count": len(drafts.get("drafts", [])),
        "notification_channels": sorted({item.get("channel") for item in notifications.get("notifications", [])}),
        "latest_draft_status": sent.get("draft", {}).get("status"),
        "latest_notification_count": len(latest_notifications.get("notifications", [])),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
