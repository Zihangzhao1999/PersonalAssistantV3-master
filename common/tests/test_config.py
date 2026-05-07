from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from common.config import (
    load_executive_memory_settings,
    load_gmail_auto_reply_settings,
    load_gmail_auto_todo_asana_settings,
    load_gmail_auto_todo_settings,
    load_gmail_settings,
    load_qwen_settings,
)


class GmailQueryConfigTests(unittest.TestCase):
    def test_qwen_settings_enable_when_api_key_and_model_are_available(self):
        with patch.dict(
            os.environ,
            {
                "DASHSCOPE_API_KEY": "dashscope-key",
                "DASHSCOPE_MODEL": "qwen-max",
                "ENABLE_QWEN": "false",
            },
            clear=True,
        ):
            settings = load_qwen_settings()

        self.assertTrue(settings.is_enabled)
        self.assertEqual(settings.model, "qwen-max")

    def test_qwen_settings_disable_without_api_key_or_model(self):
        with patch.dict(os.environ, {"DASHSCOPE_MODEL": "qwen-plus"}, clear=True):
            no_key_settings = load_qwen_settings()
        with patch.dict(os.environ, {"DASHSCOPE_API_KEY": "dashscope-key", "DASHSCOPE_MODEL": ""}, clear=True):
            no_model_settings = load_qwen_settings()

        self.assertFalse(no_key_settings.is_enabled)
        self.assertFalse(no_model_settings.is_enabled)

    def test_gmail_settings_default_to_primary_inbox(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = load_gmail_settings()

        self.assertEqual(settings.query, "in:inbox category:primary")

    def test_gmail_settings_still_respect_explicit_query_override(self):
        with patch.dict(os.environ, {"GMAIL_QUERY": "in:inbox label:important"}, clear=True):
            settings = load_gmail_settings()

        self.assertEqual(settings.query, "in:inbox label:important")

    def test_gmail_auto_todo_defaults_to_primary_unread_inbox(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = load_gmail_auto_todo_settings()

        self.assertEqual(settings.query, "in:inbox category:primary is:unread")

    def test_gmail_auto_todo_still_respects_explicit_query_override(self):
        with patch.dict(os.environ, {"GMAIL_AUTO_TODO_QUERY": "in:inbox is:unread label:starred"}, clear=True):
            settings = load_gmail_auto_todo_settings()

        self.assertEqual(settings.query, "in:inbox is:unread label:starred")

    def test_gmail_auto_reply_defaults_to_primary_unread_inbox(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = load_gmail_auto_reply_settings()

        self.assertEqual(settings.query, "in:inbox category:primary is:unread")
        self.assertFalse(settings.enabled)

    def test_gmail_auto_reply_still_respects_explicit_query_override(self):
        with patch.dict(os.environ, {"GMAIL_AUTO_REPLY_QUERY": "label:customer is:unread"}, clear=True):
            settings = load_gmail_auto_reply_settings()

        self.assertEqual(settings.query, "label:customer is:unread")

    def test_executive_memory_defaults_to_primary_inbox_with_larger_window(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = load_executive_memory_settings()

        self.assertEqual(settings.query, "in:inbox category:primary")
        self.assertEqual(settings.max_results, 100)

    def test_executive_memory_respects_explicit_query_and_limit(self):
        with patch.dict(
            os.environ,
            {
                "EXECUTIVE_MEMORY_GMAIL_QUERY": "from:customer@example.com",
                "EXECUTIVE_MEMORY_GMAIL_MAX_RESULTS": "250",
            },
            clear=True,
        ):
            settings = load_executive_memory_settings()

        self.assertEqual(settings.query, "from:customer@example.com")
        self.assertEqual(settings.max_results, 250)

    def test_gmail_auto_todo_asana_settings_require_project_name_and_do_not_fallback_to_default_gid(self):
        with patch.dict(
            os.environ,
            {
                "ASANA_ACCESS_TOKEN": "token",
                "ASANA_PROJECT_GID": "default-project",
            },
            clear=True,
        ):
            settings = load_gmail_auto_todo_asana_settings()

        self.assertIsNone(settings.project_gid)
        self.assertIsNone(settings.project_name)

    def test_gmail_auto_todo_asana_settings_use_project_name_when_present(self):
        with patch.dict(
            os.environ,
            {
                "ASANA_ACCESS_TOKEN": "token",
                "ASANA_PROJECT_GID": "default-project",
                "GMAIL_AUTO_TODO_ASANA_PROJECT_NAME": "Skylar Test",
            },
            clear=True,
        ):
            settings = load_gmail_auto_todo_asana_settings()

        self.assertIsNone(settings.project_gid)
        self.assertEqual(settings.project_name, "Skylar Test")


if __name__ == "__main__":
    unittest.main()
