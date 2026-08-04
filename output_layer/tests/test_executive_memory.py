from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sqlite3
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib import error, request
from uuid import uuid4

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_executive_memory.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.test_support import reset_runtime_state
from output_layer.backend.api.auth import issue_token
from output_layer.backend.executive_memory import ExecutiveMemoryStore, extract_executive_candidates
from output_layer.backend.server import create_handler
from output_layer.backend.service import OutputCollectorService
from output_layer.backend.store import OutputStore
from http.server import ThreadingHTTPServer


class ExecutiveMemoryTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        temp_parent = Path(__file__).resolve().parents[2] / ".tmp-runtime-env-tests"
        temp_parent.mkdir(parents=True, exist_ok=True)
        self.runtime_dir = temp_parent / f"executive-memory-{uuid4().hex}"
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(self.runtime_dir, ignore_errors=True))
        self.store = ExecutiveMemoryStore(self.runtime_dir / "output_layer.db")

    def _record(
        self,
        message_id: str,
        sender: str,
        body: str,
        *,
        subject: str = "Partnership discussion",
    ) -> dict:
        return {
            "message_id": message_id,
            "sender": sender,
            "receiver": "skylar@example.com",
            "subject": subject,
            "body": body,
            "timestamp": "2026-04-09T00:00:00+00:00",
            "thread_id": f"thread-{message_id}",
        }

    def test_extracts_executive_identity_from_gmail_sender_and_title_keyword(self):
        record = self._record(
            "msg-1",
            "Alice Chen <alice@acme.com>",
            "Alice Chen\nChief Technology Officer\nAcme Corp",
        )

        candidates = extract_executive_candidates(record)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].name, "Alice Chen")
        self.assertEqual(candidates[0].email, "alice@acme.com")
        self.assertEqual(candidates[0].domain, "acme.com")
        self.assertIn("Chief Technology Officer", candidates[0].title)
        self.assertGreaterEqual(candidates[0].confidence, 0.8)

    def test_extracts_plain_gmail_sender_as_contact_without_title_keyword(self):
        record = self._record(
            "msg-contact",
            "Maya Patel <maya@acme.com>",
            "Following up on the pricing conversation from yesterday.",
        )

        candidates = extract_executive_candidates(record)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].name, "Maya Patel")
        self.assertEqual(candidates[0].email, "maya@acme.com")
        self.assertEqual(candidates[0].domain, "acme.com")
        self.assertEqual(candidates[0].title, "")
        self.assertEqual(candidates[0].rule, "sender_contact")

    def test_skips_no_reply_sender_even_when_body_mentions_title_keywords(self):
        record = self._record(
            "msg-reddit",
            "Reddit <noreply@redditmail.com>",
            "A popular post mentioned CEO, Director, and VP templates.",
        )

        candidates = extract_executive_candidates(record)

        self.assertEqual(candidates, [])

    def test_extracts_executive_from_signature_line_when_sender_is_assistant(self):
        record = self._record(
            "msg-signature",
            "Assistant <assistant@acme.com>",
            "Please coordinate with Alice Chen, CEO <alice@acme.com> for the launch plan.",
        )

        candidates = extract_executive_candidates(record)

        self.assertTrue(any(candidate.email == "alice@acme.com" for candidate in candidates))
        signature_candidate = next(candidate for candidate in candidates if candidate.email == "alice@acme.com")
        self.assertIn("CEO", signature_candidate.title)
        self.assertEqual(signature_candidate.rule, "body_signature_with_executive_title_keyword")

    def test_hides_historical_machine_sender_contacts_from_listing(self):
        self.store.sync_gmail_records(
            "user-a",
            [self._record("msg-valid", "Alice Chen <alice@acme.com>", "Alice Chen, CEO\nAcme Corp")],
        )
        with self.store._connect() as connection:
            now = "2026-04-09T00:00:00+00:00"
            connection.execute(
                """
                INSERT INTO executives (
                    id, user_id, identity_key, name, email, title, company, domain,
                    source, gmail_message_id, confidence, notes, hidden,
                    created_at, updated_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 0, ?, ?, ?)
                """,
                (
                    "exec-reddit",
                    "user-a",
                    "email:noreply@redditmail.com",
                    "Reddit",
                    "noreply@redditmail.com",
                    "CEO newsletter",
                    "Redditmail",
                    "redditmail.com",
                    "gmail",
                    "msg-reddit",
                    0.9,
                    now,
                    now,
                    now,
                ),
            )
            connection.commit()

        executives = self.store.list_executives("user-a")["executives"]

        self.assertEqual([executive["email"] for executive in executives], ["alice@acme.com"])

    def test_list_endpoints_recreate_missing_schema_after_local_db_cleanup(self):
        with sqlite3.connect(self.runtime_dir / "output_layer.db") as connection:
            connection.execute("DROP TABLE executives")
            connection.execute("DROP TABLE executive_groups")
            connection.commit()

        self.assertEqual(self.store.list_executives("user-a"), {"executives": []})
        self.assertEqual(self.store.list_groups("user-a"), {"groups": []})

    def test_auto_groups_same_company_domain_idempotently(self):
        records = [
            self._record("msg-1", "Alice Chen <alice@acme.com>", "Planning the launch."),
            self._record("msg-2", "Bob Lee <bob@acme.com>", "Can we meet tomorrow?"),
        ]

        first = self.store.sync_gmail_records("user-a", records)
        second = self.store.sync_gmail_records("user-a", records)
        groups = self.store.list_groups("user-a")["groups"]
        executives = self.store.list_executives("user-a")["executives"]

        self.assertEqual(first["created"], 2)
        self.assertEqual(second["created"], 0)
        self.assertEqual(len(executives), 2)
        self.assertEqual([group["domain"] for group in groups if group["group_type"] == "domain"], ["acme.com"])
        self.assertEqual(len(groups[0]["members"]), 2)

    def test_public_email_domain_does_not_create_company_group(self):
        self.store.sync_gmail_records(
            "user-a",
            [self._record("msg-public", "Founder Person <founder@gmail.com>", "Founder of a new project")],
        )

        groups = self.store.list_groups("user-a")["groups"]

        self.assertEqual(groups, [])

    def test_manual_remove_blocks_future_auto_domain_membership(self):
        record = self._record("msg-1", "Alice Chen <alice@acme.com>", "Alice Chen, CEO\nAcme Corp")
        self.store.sync_gmail_records("user-a", [record])
        group = self.store.list_groups("user-a")["groups"][0]
        executive = self.store.list_executives("user-a")["executives"][0]

        self.store.remove_member("user-a", group["id"], executive["id"], removed_by="manual")
        self.store.sync_gmail_records("user-a", [record])
        refreshed_group = self.store.get_group("user-a", group["id"])

        self.assertEqual(refreshed_group["members"], [])
        self.assertEqual(refreshed_group["suppressed_member_count"], 1)

    def test_manual_group_membership_is_user_scoped_and_retained(self):
        record = self._record("msg-1", "Alice Chen <alice@acme.com>", "Alice Chen, CEO\nAcme Corp")
        self.store.sync_gmail_records("user-a", [record])
        self.store.sync_gmail_records("user-b", [record])
        executive_a = self.store.list_executives("user-a")["executives"][0]
        group_a = self.store.create_group("user-a", {"name": "Board advisors", "description": "Hand-picked executives"})

        self.store.add_member("user-a", group_a["id"], executive_a["id"], added_by="manual")
        self.store.sync_gmail_records("user-a", [record])

        self.assertEqual(len(self.store.get_group("user-a", group_a["id"])["members"]), 1)
        self.assertEqual(self.store.list_groups("user-b")["groups"][0]["name"], "acme.com")

    def test_manual_add_can_place_different_domain_contact_in_domain_group(self):
        self.store.sync_gmail_records(
            "user-a",
            [
                self._record("msg-acme", "Alice Chen <alice@acme.com>", "Planning the launch."),
                self._record("msg-beta", "Bob Lee <bob@beta.com>", "Following up on the roadmap."),
            ],
        )
        groups = self.store.list_groups("user-a")["groups"]
        acme_group = next(group for group in groups if group["domain"] == "acme.com")
        bob = next(executive for executive in self.store.list_executives("user-a")["executives"] if executive["email"] == "bob@beta.com")

        result = self.store.add_member("user-a", acme_group["id"], bob["id"], added_by="manual")
        refreshed_group = self.store.get_group("user-a", acme_group["id"])
        bob_in_acme = next(member for member in refreshed_group["members"] if member["email"] == "bob@beta.com")
        refreshed_bob = self.store.get_executive("user-a", bob["id"])
        acme_memberships = [group for group in refreshed_bob["groups"] if group["id"] == acme_group["id"]]

        self.assertTrue(result["member_added"])
        self.assertEqual(bob_in_acme["domain"], "beta.com")
        self.assertEqual(acme_memberships[0]["added_by"], "manual")

    def test_manual_readd_to_domain_group_clears_auto_add_block(self):
        record = self._record("msg-1", "Alice Chen <alice@acme.com>", "Planning the launch.")
        self.store.sync_gmail_records("user-a", [record])
        group = self.store.list_groups("user-a")["groups"][0]
        executive = self.store.list_executives("user-a")["executives"][0]

        self.store.remove_member("user-a", group["id"], executive["id"], removed_by="manual")
        self.assertEqual(self.store.get_group("user-a", group["id"])["suppressed_member_count"], 1)

        first_readd = self.store.add_member("user-a", group["id"], executive["id"], added_by="manual")
        second_readd = self.store.add_member("user-a", group["id"], executive["id"], added_by="manual")
        refreshed_group = self.store.get_group("user-a", group["id"])

        self.assertTrue(first_readd["member_added"])
        self.assertFalse(second_readd["member_added"])
        self.assertEqual(refreshed_group["suppressed_member_count"], 0)
        self.assertEqual(len(refreshed_group["members"]), 1)

    def test_user_can_create_multiple_manual_groups(self):
        first = self.store.create_group("user-a", {"name": "Strategic Customers"})
        second = self.store.create_group("user-a", {"name": "Product Partners"})
        third = self.store.create_group("user-a", {"name": "University Network"})

        groups = self.store.list_groups("user-a")["groups"]

        self.assertEqual([first["group_type"], second["group_type"], third["group_type"]], ["manual", "manual", "manual"])
        self.assertEqual(
            sorted(group["name"] for group in groups if group["group_type"] == "manual"),
            ["Product Partners", "Strategic Customers", "University Network"],
        )

    def test_duplicate_manual_group_name_is_rejected_case_insensitively(self):
        self.store.create_group("user-a", {"name": "Strategic Customers"})

        with self.assertRaisesRegex(ValueError, "already exists"):
            self.store.create_group("user-a", {"name": " strategic customers "})

    def test_group_rename_to_existing_name_is_rejected(self):
        first = self.store.create_group("user-a", {"name": "Strategic Customers"})
        second = self.store.create_group("user-a", {"name": "Product Partners"})

        with self.assertRaisesRegex(ValueError, "already exists"):
            self.store.update_group("user-a", second["id"], {"name": "STRATEGIC CUSTOMERS"})

        self.assertEqual(self.store.get_group("user-a", first["id"])["name"], "Strategic Customers")
        self.assertEqual(self.store.get_group("user-a", second["id"])["name"], "Product Partners")

    def test_domain_group_can_be_edited(self):
        self.store.sync_gmail_records(
            "user-a",
            [self._record("msg-1", "Alice Chen <alice@acme.com>", "Planning the launch.")],
        )
        domain_group = self.store.list_groups("user-a")["groups"][0]

        updated = self.store.update_group(
            "user-a",
            domain_group["id"],
            {"name": "Acme Relationship Hub", "description": "Edited domain group"},
        )

        self.assertEqual(updated["name"], "Acme Relationship Hub")
        self.assertEqual(updated["description"], "Edited domain group")
        self.assertEqual(updated["group_type"], "domain")
        self.assertEqual(updated["domain"], "acme.com")

    def test_deleted_group_name_can_be_reused(self):
        first = self.store.create_group("user-a", {"name": "University Network"})
        self.store.delete_group("user-a", first["id"])

        second = self.store.create_group("user-a", {"name": " university network "})

        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["name"], "university network")

    def test_manual_group_name_cannot_duplicate_domain_group(self):
        self.store.sync_gmail_records(
            "user-a",
            [self._record("msg-1", "Alice Chen <alice@acme.com>", "Planning the launch.")],
        )

        with self.assertRaisesRegex(ValueError, "already exists"):
            self.store.create_group("user-a", {"name": " ACME.COM "})

    def test_manual_group_name_blocks_auto_domain_group_creation(self):
        self.store.create_group("user-a", {"name": "acme.com"})

        summary = self.store.sync_gmail_records(
            "user-a",
            [self._record("msg-1", "Alice Chen <alice@acme.com>", "Planning the launch.")],
        )
        groups = self.store.list_groups("user-a")["groups"]

        self.assertEqual(summary["groups_created"], 0)
        self.assertEqual(summary["members_added"], 0)
        self.assertEqual([(group["name"], group["group_type"], group["member_count"]) for group in groups], [("acme.com", "manual", 0)])

    def test_weekly_summary_uses_gmail_sources_and_reuses_fresh_record(self):
        self.store.sync_gmail_records(
            "user-a",
            [self._record("msg-1", "Alice Chen <alice@acme.com>", "Planning the launch and partner follow-up.")],
        )
        executive = self.store.list_executives("user-a")["executives"][0]
        self.store.update_executive("user-a", executive["id"], {"notes": "Prefers weekly relationship updates."})

        first = self.store.list_weekly_summaries("user-a")
        second = self.store.list_weekly_summaries("user-a")

        self.assertEqual(first["generated"], 1)
        self.assertEqual(second["generated"], 0)
        self.assertEqual(second["reused"], 1)
        self.assertIn("Planning the launch", first["summaries"][0]["summary"])
        self.assertNotIn("Prefers weekly relationship updates", first["summaries"][0]["summary"])
        self.assertEqual(first["summaries"][0]["sourceTypes"], ["gmail"])
        self.assertNotIn("WeChat", first["summaries"][0]["summary"])

    def test_weekly_summary_uses_llm_generator_when_available(self):
        self.store.sync_gmail_records(
            "user-a",
            [self._record("msg-1", "Alice Chen <alice@acme.com>", "Planning the launch.")],
        )

        result = self.store.list_weekly_summaries(
            "user-a",
            summary_generator=lambda executive: {
                "summary": f"LLM summary for {executive['email']}",
                "source_types": ["gmail"],
                "model": "qwen-plus",
            },
        )

        self.assertEqual(result["summaries"][0]["summary"], "LLM summary for alice@acme.com")
        self.assertEqual(result["summaries"][0]["model"], "qwen-plus")
        self.assertEqual(result["summaries"][0]["sourceTypes"], ["gmail"])

    def test_deleted_weekly_summary_stays_hidden_until_next_refresh_window(self):
        self.store.sync_gmail_records(
            "user-a",
            [self._record("msg-1", "Alice Chen <alice@acme.com>", "Planning the launch.")],
        )
        first = self.store.list_weekly_summaries("user-a")

        self.store.delete_weekly_summary("user-a", first["summaries"][0]["id"])
        second = self.store.list_weekly_summaries(
            "user-a",
            summary_generator=lambda executive: {
                "summary": f"Regenerated summary for {executive['email']}",
                "source_types": ["gmail"],
                "model": "qwen-plus",
            },
        )

        self.assertEqual(second["summaries"], [])
        self.assertEqual(second["generated"], 0)

    def test_executive_group_api_returns_400_for_duplicate_create_and_rename(self):
        collector = OutputCollectorService(store=OutputStore(base_dir=self.runtime_dir / "output-api-duplicates"))
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        token = issue_token("user-api", "user@example.com")

        def send_json(path: str, method: str, payload: dict) -> dict:
            api_request = request.Request(
                f"http://127.0.0.1:{server.server_port}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                method=method,
            )
            with request.urlopen(api_request, timeout=5) as response:
                return json.loads(response.read().decode("utf-8"))

        try:
            first = send_json("/api/executive-groups", "POST", {"name": "Strategic Customers"})["group"]
            second = send_json("/api/executive-groups", "POST", {"name": "Product Partners"})["group"]

            with self.assertRaises(error.HTTPError) as duplicate_create:
                send_json("/api/executive-groups", "POST", {"name": " strategic customers "})
            self.assertEqual(duplicate_create.exception.code, 400)

            with self.assertRaises(error.HTTPError) as duplicate_rename:
                send_json(f"/api/executive-groups/{second['id']}", "PATCH", {"name": "STRATEGIC CUSTOMERS"})
            self.assertEqual(duplicate_rename.exception.code, 400)
            self.assertEqual(collector.store.executive_memory.get_group("user-api", first["id"])["name"], "Strategic Customers")
        finally:
            server.shutdown()
            server.server_close()

    def test_executive_api_requires_auth_when_auth_is_enabled(self):
        with patch.dict(os.environ, {"OUTPUT_AUTH_REQUIRED": "true"}, clear=False):
            collector = OutputCollectorService(store=OutputStore(base_dir=self.runtime_dir / "output-api"))
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(collector))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with self.assertRaises(error.HTTPError) as unauthenticated:
                    request.urlopen(f"http://127.0.0.1:{server.server_port}/api/executives", timeout=5)
                self.assertEqual(unauthenticated.exception.code, 401)

                authenticated_request = request.Request(
                    f"http://127.0.0.1:{server.server_port}/api/executives",
                    headers={"Authorization": f"Bearer {issue_token('user-api', 'user@example.com')}"},
                    method="GET",
                )
                with request.urlopen(authenticated_request, timeout=5) as response:
                    payload = json.loads(response.read().decode("utf-8"))
            finally:
                server.shutdown()
                server.server_close()

        self.assertEqual(payload, {"executives": []})


if __name__ == "__main__":
    unittest.main()
