from __future__ import annotations

import importlib.util
import json
import threading
import unittest
from pathlib import Path
from urllib import request

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_mail_reply_api.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.test_support import reset_runtime_state
from output_layer.backend.server import create_handler
from output_layer.backend.service import OutputCollectorService
from http.server import ThreadingHTTPServer


class FakeGmailReplySender:
    def __init__(self):
        self.deleted: list[str] = []

    def send(self, draft: dict) -> dict:
        return dict(draft) | {
            "status": "sent",
            "last_error": None,
            "sent_at": "2026-04-09T00:00:00+00:00",
            "updated_at": "2026-04-09T00:00:00+00:00",
        }

    def delete_source_message(self, draft: dict) -> dict:
        self.deleted.append(draft["gmail_message_id"])
        return {"id": draft["gmail_message_id"], "labelIds": ["TRASH"]}


class MailReplyApiTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()

    def test_save_and_send_mail_reply_endpoints(self):
        collector = OutputCollectorService()
        collector.store.gmail_reply_sender = FakeGmailReplySender()
        collector.store.save_mail_replies(
            {
                "drafts": [
                    {
                        "draft_id": "reply-1",
                        "gmail_message_id": "message-1",
                        "gmail_thread_id": "thread-1",
                        "sender_name": "Alice",
                        "sender_email": "alice@example.com",
                        "original_subject": "Hello",
                        "subject": "Re: Hello",
                        "body": "Initial body",
                        "source_excerpt": "Hello there",
                        "status": "pending_review",
                        "edited_by_user": False,
                        "generated_at": "2026-04-09T00:00:00+00:00",
                        "updated_at": "2026-04-09T00:00:00+00:00",
                        "sent_at": None,
                        "last_error": None,
                    }
                ]
            }
        )
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            save_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/mail-replies/save",
                data=json.dumps({"draft_id": "reply-1", "subject": "Edited subject", "body": "Edited body"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(save_req, timeout=5) as response:
                saved = json.loads(response.read().decode("utf-8"))

            send_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/mail-replies/send",
                data=json.dumps({"draft_id": "reply-1"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(send_req, timeout=5) as response:
                sent = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()

        self.assertEqual(saved["draft"]["status"], "edited")
        self.assertEqual(saved["draft"]["subject"], "Edited subject")
        self.assertEqual(sent["draft"]["status"], "sent")

    def test_to_memory_and_delete_mail_reply_endpoints(self):
        collector = OutputCollectorService()
        fake_sender = FakeGmailReplySender()
        collector.store.gmail_reply_sender = fake_sender
        collector.store.save_mail_replies(
            {
                "drafts": [
                    {
                        "draft_id": "reply-memory",
                        "gmail_message_id": "message-memory",
                        "gmail_thread_id": "thread-memory",
                        "sender_name": "Alice",
                        "sender_email": "alice@example.com",
                        "original_subject": "Hello",
                        "subject": "Re: Hello",
                        "body": "Initial body",
                        "source_excerpt": "Hello there",
                        "source_details": "Hello there\nFull original message.",
                        "status": "pending_review",
                        "edited_by_user": False,
                        "generated_at": "2026-04-09T00:00:00+00:00",
                        "updated_at": "2026-04-09T00:00:00+00:00",
                        "sent_at": None,
                        "last_error": None,
                    }
                ]
            }
        )
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            memory_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/mail-replies/to-memory",
                data=json.dumps({"draft_id": "reply-memory"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(memory_req, timeout=5) as response:
                remembered = json.loads(response.read().decode("utf-8"))

            delete_req = request.Request(
                f"http://127.0.0.1:{server.server_port}/api/mail-replies/delete",
                data=json.dumps({"draft_id": "reply-memory"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(delete_req, timeout=5) as response:
                deleted = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()

        self.assertEqual(remembered["executive"]["email"], "alice@example.com")
        self.assertTrue(remembered["draft"]["sender_in_memory"])
        self.assertEqual(fake_sender.deleted, ["message-memory"])
        self.assertEqual(deleted["draft"]["status"], "deleted")


if __name__ == "__main__":
    unittest.main()
