from __future__ import annotations

import importlib.util
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_mail_reply_store.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.test_support import reset_runtime_state
from output_layer.backend.store import OutputStore


class FakeGmailReplySender:
    def __init__(self):
        self.calls: list[str] = []
        self.deleted: list[str] = []

    def send(self, draft: dict) -> dict:
        self.calls.append(draft["draft_id"])
        return dict(draft) | {
            "status": "sent",
            "last_error": None,
            "sent_at": "2026-04-09T00:00:00+00:00",
            "updated_at": "2026-04-09T00:00:00+00:00",
            "delivery_mode": "gmail_reply_api",
            "gmail_sent_message_id": "gmail-sent-1",
        }

    def delete_source_message(self, draft: dict) -> dict:
        self.deleted.append(draft["gmail_message_id"])
        return {"id": draft["gmail_message_id"], "labelIds": ["TRASH"]}


class MailReplyStoreTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        temp_parent = Path(__file__).resolve().parents[2] / ".tmp-runtime-env-tests"
        temp_parent.mkdir(parents=True, exist_ok=True)
        self.runtime_dir = temp_parent / f"mail-reply-store-{uuid4().hex}"
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self.runtime_dir, ignore_errors=True))
        self.store = OutputStore(base_dir=self.runtime_dir / "output")

    def _draft(self, draft_id: str, *, subject: str = "Re: Hello", body: str = "Thanks") -> dict:
        return {
            "draft_id": draft_id,
            "gmail_message_id": f"message-{draft_id}",
            "gmail_thread_id": f"thread-{draft_id}",
            "sender_name": "Alice",
            "sender_email": "alice@example.com",
            "original_subject": "Hello",
            "subject": subject,
            "body": body,
            "source_excerpt": "Original email excerpt",
            "source_details": "Original email excerpt\nFull original email body.",
            "status": "pending_review",
            "edited_by_user": False,
            "generated_at": "2026-04-09T00:00:00+00:00",
            "updated_at": "2026-04-09T00:00:00+00:00",
            "sent_at": None,
            "last_error": None,
        }

    def test_save_mail_replies_preserves_user_edits_and_drops_stale_unsent_drafts(self):
        self.store.save_mail_replies({"drafts": [self._draft("a"), self._draft("b")]})
        edited = self.store.save_mail_reply_edit("a", "Edited subject", "Edited body")
        self.assertEqual(edited["status"], "edited")

        self.store.save_mail_replies({"drafts": [self._draft("a", subject="Fresh subject", body="Fresh body")]})
        payload = self.store.get_mail_replies()

        self.assertEqual(len(payload["drafts"]), 1)
        self.assertEqual(payload["drafts"][0]["draft_id"], "a")
        self.assertEqual(payload["drafts"][0]["subject"], "Edited subject")
        self.assertEqual(payload["drafts"][0]["body"], "Edited body")

    def test_send_mail_reply_hides_sent_draft_from_default_listing(self):
        sender = FakeGmailReplySender()
        self.store.gmail_reply_sender = sender
        self.store.save_mail_replies({"drafts": [self._draft("send-me")]})

        updated = self.store.send_mail_reply("send-me")

        self.assertEqual(updated["status"], "sent")
        self.assertEqual(sender.calls, ["send-me"])
        self.assertEqual(self.store.get_mail_replies()["drafts"], [])
        self.assertEqual(len(self.store.get_mail_replies(include_sent=True)["drafts"]), 1)

    def test_mail_reply_sender_can_be_saved_to_executive_memory(self):
        self.store.save_mail_replies({"drafts": [self._draft("memory")]})

        initial = self.store.get_mail_replies(user_id="local")["drafts"][0]
        self.assertFalse(initial["sender_in_memory"])
        self.assertIsNone(initial["memory_contact_id"])

        result = self.store.save_mail_reply_sender_to_memory("local", "memory")

        self.assertEqual(result["executive"]["email"], "alice@example.com")
        updated = self.store.get_mail_replies(user_id="local")["drafts"][0]
        self.assertTrue(updated["sender_in_memory"])
        self.assertEqual(updated["memory_contact_id"], result["executive"]["id"])

    def test_delete_mail_reply_trashes_source_message_and_hides_draft(self):
        sender = FakeGmailReplySender()
        self.store.gmail_reply_sender = sender
        self.store.save_mail_replies({"drafts": [self._draft("delete-me")]})

        updated = self.store.delete_mail_reply("delete-me")

        self.assertEqual(sender.deleted, ["message-delete-me"])
        self.assertEqual(updated["status"], "deleted")
        self.assertEqual(self.store.get_mail_replies()["drafts"], [])
        self.assertEqual(self.store.get_mail_replies(include_sent=True)["drafts"][0]["status"], "deleted")


if __name__ == "__main__":
    unittest.main()
