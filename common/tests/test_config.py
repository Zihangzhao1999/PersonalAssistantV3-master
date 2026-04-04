from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from common.config import load_gmail_auto_todo_settings, load_gmail_settings


class GmailQueryConfigTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
