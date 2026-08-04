from __future__ import annotations

import unittest
from pathlib import Path


class FrontendContactMemoryUiTests(unittest.TestCase):
    def test_name_column_exposes_delete_contact_action(self):
        source = (Path(__file__).resolve().parents[2] / "output_layer/frontend/src/pages/ExecutiveMemory.tsx").read_text(
            encoding="utf-8"
        )

        self.assertIn("hideExecutive", source)
        self.assertIn("Delete contact", source)
        self.assertIn("Contact deleted from memory.", source)

    def test_sidebar_hides_doc_drafts_navigation_item(self):
        source = (Path(__file__).resolve().parents[2] / "output_layer/frontend/src/components/Layout/index.tsx").read_text(
            encoding="utf-8"
        )

        self.assertNotIn('{ key: "doc-drafts", label: "Doc Drafts" }', source)

    def test_summary_panel_exposes_delete_summary_action(self):
        source = (Path(__file__).resolve().parents[2] / "output_layer/frontend/src/pages/ExecutiveMemory.tsx").read_text(
            encoding="utf-8"
        )

        self.assertIn("deleteExecutiveSummary", source)
        self.assertIn("Delete summary", source)
        self.assertIn("Summary deleted.", source)


if __name__ == "__main__":
    unittest.main()
