"""Engineer landing pages show findings immediately and offer one-click copy actions."""
import json
import tempfile
import unittest
from pathlib import Path

from aruba_central.config_app import Workspace
from test_consolidation import fixture

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

from test_management_workbench_browser import served
from test_toolbox_visual_audit import audit_browser


class WorkspaceUxActionTests(unittest.TestCase):
    def test_overview_and_worklists_expose_named_findings_and_copy_actions(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()), encoding="utf-8")
            workspace = Workspace(directory)
            overview = workspace.home({"snapshot": name})
            self.assertIn("Actionable findings", overview)
            self.assertIn("Copy steps", overview)
            self.assertIn('data-tool-category open', overview)
            assessment = workspace.assessment({"snapshot": name})
            self.assertIn("Copy steps", assessment)
            self.assertIn("Review finding", assessment)
            advisor = workspace.advisor({"snapshot": name})
            self.assertIn("Copy steps", advisor)
            overrides = workspace.overrides({"snapshot": name})
            self.assertIn("Overridden config", overrides)
            self.assertIn("Global config", overrides)
            self.assertIn("Check before removing", overrides)
            self.assertIn("Why keep", overrides)
            self.assertNotIn("Copy revert plan (verify scope)", overrides)
            self.assertNotIn(">Remove override (use Global)</button>", overrides)
            self.assertIn("Verify before removal", overrides)
            self.assertIn("VLAN 10", overrides)
            self.assertIn("Exception", overrides)
            self.assertIn("override-diff", overrides)
            self.assertIn("Data notes", overrides)
            self.assertNotIn("Global / Global · VLANs", overrides)

    @unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
    def test_copy_steps_confirms_without_leaving_the_worklist(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()), encoding="utf-8")
            with served(Workspace(directory)) as root, sync_playwright() as playwright:
                browser = audit_browser(playwright)
                try:
                    context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
                    tab = context.new_page()
                    self.assertEqual(tab.goto(root + "assessment?snapshot=" + name).status, 200)
                    button = tab.locator("#bulk-review-table [data-copy-text]").first
                    self.assertTrue(button.is_visible())
                    button.click()
                    button.get_by_text("Copied").wait_for()
                    self.assertEqual(button.inner_text(), "Copied")
                    self.assertTrue(tab.get_by_role("link", name="Review finding").first.is_visible())
                    context.close()
                finally:
                    browser.close()
