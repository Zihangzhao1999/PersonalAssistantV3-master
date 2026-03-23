from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_realtime_and_distribution.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import json
import os
import shutil
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib import request

from common.constants import DATA_DIR
from common.test_support import reset_runtime_state
from memory_layer.api.query_service import QueryService
from output_layer.backend.api.auth import issue_token
from output_layer.backend.distributors.websocket_manager import WebSocketManager
from output_layer.backend.memory_client import MemorySearchClient
from output_layer.backend.reasoning_client import ReasoningClient
from output_layer.backend.server import create_handler
from output_layer.backend.service import OutputCollectorService
from output_layer.backend.store import OutputStore


class _MockWebhookHandler(BaseHTTPRequestHandler):
    requests: list[dict] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = self.rfile.read(length).decode("utf-8")
        self.__class__.requests.append(
            {
                "path": self.path,
                "body": json.loads(payload or "{}"),
                "headers": dict(self.headers),
            }
        )
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format, *args):
        return


class _MockMemoryHandler(BaseHTTPRequestHandler):
    response_payload: dict = {"total": 0, "results": [], "query_time_ms": 1}

    def do_POST(self):
        if self.path != "/search/structured":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        body = json.dumps(self.__class__.response_payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class _SMTPStub:
    def __init__(self, should_fail: bool = False):
        self.should_fail = should_fail
        self.started_tls = False
        self.logged_in = False
        self.sent_messages = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def starttls(self):
        self.started_tls = True

    def login(self, username: str, password: str):
        self.logged_in = True

    def send_message(self, message):
        if self.should_fail:
            raise TimeoutError("mock smtp failure")
        self.sent_messages += 1


class _SMTPSequenceFactory:
    def __init__(self, failures: list[bool]):
        self.failures = list(failures)
        self.instances: list[_SMTPStub] = []

    def __call__(self, *args, **kwargs):
        should_fail = self.failures.pop(0) if self.failures else False
        instance = _SMTPStub(should_fail=should_fail)
        self.instances.append(instance)
        return instance


class OutputRealtimeAndDistributionTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()

    def _make_store(self, name: str = "output_notification_test") -> OutputStore:
        test_dir = DATA_DIR / name
        shutil.rmtree(test_dir, ignore_errors=True)
        test_dir.mkdir(parents=True, exist_ok=True)
        store = OutputStore(base_dir=test_dir / "output")
        store.notification_path = test_dir / "notifications.json"
        return store

    def _seed_draft(self, store: OutputStore, status: str = "pending_review") -> dict:
        draft = {
            "draft_id": "draft-123",
            "subject": "Launch follow-up",
            "body": "Please follow up with the customer by tomorrow.",
            "to": ["owner@example.com"],
            "cc": ["manager@example.com"],
            "requires_review": True,
            "status": status,
        }
        store.save_drafts({"drafts": [draft]})
        return draft

    def test_websocket_manager_keeps_recent_messages(self):
        manager = WebSocketManager()
        manager.broadcast("risks", {"total_risks": 2})
        manager.broadcast("tasks", {"tasks": []})
        self.assertEqual(len(manager.sent_messages), 2)
        self.assertEqual(manager.sent_messages[-1]["channel"], "tasks")

    def test_webhook_distribution_records_skipped_notification_when_unconfigured(self):
        store = self._make_store("output_notification_skipped")
        with patch.dict(os.environ, {"SLACK_WEBHOOK_URL": ""}, clear=False):
            result = store.send_webhook_notification("slack", {"text": "hello"})
        notifications = store.get_notifications()
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(len(notifications["notifications"]), 1)
        entry = notifications["notifications"][0]
        self.assertEqual(entry["channel"], "slack")
        self.assertEqual(entry["status"], "skipped")
        self.assertEqual(entry["metadata"]["delivery_mode"], "webhook")

    def test_webhook_distribution_sends_to_mock_server_and_records_notification(self):
        _MockWebhookHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _MockWebhookHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        store = self._make_store("output_notification_webhook")
        webhook_url = f"http://127.0.0.1:{server.server_port}/hook"
        try:
            with patch.dict(os.environ, {"SLACK_WEBHOOK_URL": webhook_url}, clear=False):
                result = store.send_webhook_notification("slack", {"text": "delivery smoke"})
        finally:
            server.shutdown()
            server.server_close()
        notifications = store.get_notifications()
        self.assertEqual(result["status"], "sent")
        self.assertEqual(len(_MockWebhookHandler.requests), 1)
        self.assertEqual(_MockWebhookHandler.requests[0]["body"]["text"], "delivery smoke")
        self.assertEqual(notifications["notifications"][0]["metadata"]["status"], "sent")
        self.assertEqual(notifications["notifications"][0]["metadata"]["delivery_mode"], "webhook")

    def test_default_system_profile_auto_distributes_tasks_to_web_email_and_slack(self):
        _MockWebhookHandler.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _MockWebhookHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        webhook_url = f"http://127.0.0.1:{server.server_port}/slack"
        try:
            with patch.dict(
                os.environ,
                {
                    "DEFAULT_NOTIFICATION_EMAIL": "alerts@example.com",
                    "DEFAULT_DELIVERY_CHANNELS": "web,email,slack",
                    "SLACK_WEBHOOK_URL": webhook_url,
                    "EMAIL_DELIVERY_MODE": "simulated_send",
                },
                clear=False,
            ):
                store = self._make_store("output_notification_system_profile")
                store.save_tasks(
                    {
                        "tasks": [{"task_id": "task-2", "title": "Call the renewal owner", "priority": "high"}],
                        "reminder_summary": {"requires_attention": 1},
                    }
                )
        finally:
            server.shutdown()
            server.server_close()
        notifications = store.get_notifications()["notifications"]
        channels = [entry["channel"] for entry in notifications]
        self.assertIn("web", channels)
        self.assertIn("email", channels)
        self.assertIn("slack", channels)
        self.assertEqual(store.get_user_preference("system")["email"], "alerts@example.com")
        self.assertEqual(len(_MockWebhookHandler.requests), 1)

    def test_send_requires_approval_before_delivery(self):
        store = self._make_store("output_notification_guardrail")
        self._seed_draft(store)
        with self.assertRaisesRegex(ValueError, "approved before sending"):
            store.update_draft_status("draft-123", "send")

    def test_smtp_failure_then_retry_succeeds_and_notifications_track_attempts(self):
        store = self._make_store("output_notification_retry")
        self._seed_draft(store)
        factory = _SMTPSequenceFactory([True, False])
        with patch.dict(
            os.environ,
            {
                "EMAIL_DELIVERY_MODE": "smtp",
                "SMTP_HOST": "smtp.mock.local",
                "SMTP_PORT": "2525",
                "SMTP_USE_TLS": "true",
                "SMTP_USERNAME": "tester",
                "SMTP_PASSWORD": "secret",
                "SMTP_TIMEOUT_SECONDS": "7",
            },
            clear=False,
        ):
            store.email_sender = store.email_sender.__class__()
            approved = store.update_draft_status("draft-123", "approve")
            with patch("output_layer.backend.distributors.email_sender.smtplib.SMTP", new=factory):
                failed = store.update_draft_status("draft-123", "send")
                retried = store.update_draft_status("draft-123", "retry")
        notifications = store.get_notifications()["notifications"]
        self.assertEqual(approved["status"], "approved")
        self.assertEqual(failed["status"], "send_failed")
        self.assertIn("TimeoutError", failed["last_error"])
        self.assertEqual(retried["status"], "sent")
        self.assertEqual(retried["retry_count"], 1)
        self.assertEqual(retried["delivery_mode"], "smtp")
        self.assertIsNotNone(retried["attempted_at"])
        self.assertIsNotNone(retried["delivered_at"])
        self.assertEqual(factory.instances[0].started_tls, True)
        self.assertEqual(factory.instances[0].logged_in, True)
        self.assertEqual(factory.instances[1].sent_messages, 1)
        self.assertEqual([item["status"] for item in notifications], ["approved", "failed", "sent"])
        self.assertEqual(notifications[-1]["metadata"]["retry"], True)
        self.assertEqual(notifications[-1]["metadata"]["retry_count"], 1)
        self.assertEqual(notifications[-1]["metadata"]["delivery_mode"], "smtp")

    def test_retry_endpoint_retries_failed_draft_and_exposes_notifications(self):
        store = self._make_store("output_notification_retry_endpoint")
        self._seed_draft(store)
        collector = OutputCollectorService(store=store)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, QueryService()))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        factory = _SMTPSequenceFactory([True, False])
        try:
            with patch.dict(
                os.environ,
                {
                    "EMAIL_DELIVERY_MODE": "smtp",
                    "SMTP_HOST": "smtp.mock.local",
                    "SMTP_PORT": "2525",
                    "SMTP_TIMEOUT_SECONDS": "5",
                },
                clear=False,
            ):
                store.email_sender = store.email_sender.__class__()
                with patch("output_layer.backend.distributors.email_sender.smtplib.SMTP", new=factory):
                    for action in ("approve", "send", "retry"):
                        req = request.Request(
                            f"http://127.0.0.1:{server.server_port}/api/email-drafts/{action}",
                            data=json.dumps({"draft_id": "draft-123"}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with request.urlopen(req, timeout=5) as response:
                            payload = json.loads(response.read().decode("utf-8"))
                    with request.urlopen(f"http://127.0.0.1:{server.server_port}/api/notifications", timeout=5) as response:
                        notifications = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(payload["draft"]["status"], "sent")
        self.assertGreaterEqual(len(notifications["notifications"]), 3)
        self.assertEqual(notifications["notifications"][-1]["metadata"]["action"], "retry")

    def test_auth_is_optional_by_default_for_notifications_endpoint(self):
        store = self._make_store("output_notification_auth_optional")
        store.send_webhook_notification("slack", {"text": "hello"})
        collector = OutputCollectorService(store=store)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, QueryService()))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with request.urlopen(f"http://127.0.0.1:{server.server_port}/api/notifications", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(len(payload["notifications"]), 1)

    def test_search_endpoint_uses_memory_http_client(self):
        _MockMemoryHandler.response_payload = {
            "total": 1,
            "results": [{"source": "gmail", "content_preview": "Acme renewal is delayed"}],
            "query_time_ms": 4,
        }
        memory_server = ThreadingHTTPServer(("127.0.0.1", 0), _MockMemoryHandler)
        memory_thread = threading.Thread(target=memory_server.serve_forever, daemon=True)
        memory_thread.start()
        store = self._make_store("output_search_proxy")
        collector = OutputCollectorService(store=store)
        search_backend = MemorySearchClient(base_url=f"http://127.0.0.1:{memory_server.server_port}")
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, search_backend))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with request.urlopen(f"http://127.0.0.1:{server.server_port}/api/search?q=Acme", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            memory_server.shutdown()
            memory_server.server_close()
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["results"][0]["source"], "gmail")

    def test_search_endpoint_returns_503_when_memory_api_is_unavailable(self):
        store = self._make_store("output_search_proxy_failure")
        collector = OutputCollectorService(store=store)
        search_backend = MemorySearchClient(base_url="http://127.0.0.1:9")
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, search_backend))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(request.HTTPError) as exc:
                request.urlopen(f"http://127.0.0.1:{server.server_port}/api/search?q=Acme", timeout=5)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(exc.exception.code, 503)

    def test_auth_can_be_enforced_explicitly(self):
        store = self._make_store("output_notification_auth_required")
        store.send_webhook_notification("slack", {"text": "hello"})
        collector = OutputCollectorService(store=store)
        with patch.dict(os.environ, {"OUTPUT_AUTH_REQUIRED": "true"}, clear=False):
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, QueryService()))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(request.HTTPError) as exc:
                request.urlopen(f"http://127.0.0.1:{server.server_port}/api/notifications", timeout=5)
            self.assertEqual(exc.exception.code, 401)

            auth_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/notifications",
                headers={"Authorization": f"Bearer {issue_token('tester')}"},
                method="GET",
            )
            with request.urlopen(auth_req, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(len(payload["notifications"]), 1)

    def test_preferences_require_authenticated_user_and_can_be_saved_after_login(self):
        store = self._make_store("output_preferences_auth")
        collector = OutputCollectorService(store=store)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, QueryService()))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            unauthenticated = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/preferences",
                data=json.dumps({"channels": ["web", "email"]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(request.HTTPError) as exc:
                request.urlopen(unauthenticated, timeout=5)
            self.assertEqual(exc.exception.code, 401)

            login_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/auth/login",
                data=json.dumps({"user_id": "analyst", "password": "secret", "email": "analyst@example.com"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(login_req, timeout=5) as response:
                login_payload = json.loads(response.read().decode("utf-8"))
            token = login_payload["token"]

            save_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/preferences",
                data=json.dumps(
                    {
                        "email": "analyst@example.com",
                        "channels": ["email", "slack"],
                        "receive_risks": True,
                        "receive_tasks": True,
                        "receive_briefings": False,
                        "slack_webhook_url": "https://hooks.slack.test/123",
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
                method="POST",
            )
            with request.urlopen(save_req, timeout=5) as response:
                saved = json.loads(response.read().decode("utf-8"))

            get_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/preferences",
                headers={"Authorization": f"Bearer {token}"},
                method="GET",
            )
            with request.urlopen(get_req, timeout=5) as response:
                fetched = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(saved["preference"]["email"], "analyst@example.com")
        self.assertIn("web", saved["preference"]["channels"])
        self.assertIn("slack", fetched["preference"]["channels"])

    def test_ask_endpoint_proxies_reasoning_answer_shape(self):
        class _ReasoningStub:
            def ask(self, question: str, user_id: str | None = None):
                return {
                    "answer_id": "ans-1",
                    "question": question,
                    "answer": "Acme renewal is at moderate risk.",
                    "confidence": 0.84,
                    "sources": [{"source": "gmail", "source_category": "email", "content_preview": "Renewal concern"}],
                    "follow_up_questions": ["What changed this week?"],
                }

        store = self._make_store("output_ask_proxy")
        collector = OutputCollectorService(store=store)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, QueryService(), reasoning_client=_ReasoningStub()))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/ask",
                data=json.dumps({"question": "What is the risk with Acme renewal?"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(req, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(payload["question"], "What is the risk with Acme renewal?")
        self.assertEqual(payload["sources"][0]["source_category"], "email")
        self.assertGreater(payload["confidence"], 0.8)

    def test_ask_endpoint_returns_503_when_reasoning_api_is_unavailable(self):
        store = self._make_store("output_ask_failure")
        collector = OutputCollectorService(store=store)
        reasoning_client = ReasoningClient(base_url="http://127.0.0.1:9", timeout_seconds=1)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector, QueryService(), reasoning_client=reasoning_client))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/ask",
                data=json.dumps({"question": "What changed?"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(request.HTTPError) as exc:
                request.urlopen(req, timeout=5)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(exc.exception.code, 503)

    def test_auto_distribution_uses_saved_preferences_and_records_results(self):
        store = self._make_store("output_auto_distribution")
        store.login_user("owner", "secret", "owner@example.com")
        store.update_user_preference(
            "owner",
            {
                "email": "owner@example.com",
                "channels": ["web", "email", "slack", "mobile"],
                "receive_risks": True,
                "receive_tasks": True,
                "receive_briefings": True,
                "slack_webhook_url": "",
                "mobile_endpoint": "",
            },
        )

        with patch.dict(os.environ, {"EMAIL_DELIVERY_MODE": "simulated_send"}, clear=False):
            store.email_sender = store.email_sender.__class__()
            store.save_tasks(
                {
                    "tasks": [
                        {
                            "task_id": "task-1",
                            "title": "Review launch plan",
                            "priority": "high",
                            "assignee": "owner",
                            "due_date": "2026-03-22",
                        }
                    ],
                    "reminder_summary": {"requires_attention": 1},
                }
            )

        notifications = store.get_notifications()["notifications"]
        channels = [entry["channel"] for entry in notifications]
        self.assertIn("web", channels)
        self.assertIn("email", channels)
        self.assertIn("slack", channels)
        self.assertIn("mobile", channels)
        self.assertTrue(any(entry["metadata"].get("auto_dispatched") for entry in notifications))


if __name__ == "__main__":
    unittest.main()
