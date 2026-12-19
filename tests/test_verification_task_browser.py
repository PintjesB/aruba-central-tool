"""Independent verification tasks, without concurrent unrelated forms."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode,parse_qs,urlsplit
from aruba_central.config_app import Workspace
from test_toolbox_visual_audit import synthetic_bundle
from test_management_workbench_browser import served,sync_playwright

@unittest.skipUnless(sync_playwright,"Browser test dependency unavailable")
class VerificationTaskTests(unittest.TestCase):
    def test_mobile_task_switch_and_snapshot_continuity(self):
        name="config-audit-example.json"
        other="config-audit-other.json"
        with tempfile.TemporaryDirectory() as directory:
            for filename in (name,other):
                (Path(directory)/filename).write_text(json.dumps(synthetic_bundle()))
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    self.assertEqual(tab.goto(address+"remediation?"+urlencode({"snapshot":name})).status,200)
                    self.assertTrue(tab.locator("#verify-exported-plan").is_visible())
                    self.assertEqual(tab.locator('main [name="previous"]').count(),0)
                    tab.get_by_role("link",name="Prior opportunity",exact=True).click()
                    self.assertEqual(tab.locator("#verify-exported-plan").count(),0)
                    self.assertTrue(tab.locator('main [name="previous"]').is_visible())
                    picker = tab.locator(".snapshot-picker")
                    picker.locator("select").select_option(other)
                    with tab.expect_navigation(wait_until="load"):
                        picker.get_by_role("button", name="Open snapshot").press("Enter")
                    self.assertEqual(parse_qs(urlsplit(tab.url).query)["task"],["opportunity"])
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    self.assertEqual(tab.goto(address+"standards?"+urlencode({"snapshot":name})).status,200)
                    self.assertFalse(tab.locator(".baseline-choice").evaluate("e=>e.open"))
                    self.assertTrue(tab.locator('main [name="reference"]').is_visible())
                    self.assertEqual(tab.locator('main [name="standard"]').count(),0)
                    tab.get_by_role("link",name="Saved standards",exact=True).click()
                    self.assertIn("No saved standards",tab.locator("main").inner_text())
                    self.assertEqual(tab.locator('main [name="reference"]').count(),0)
                    tab.get_by_role("link",name="New assessment",exact=True).click()
                    tab.locator(".baseline-choice > summary").click()
                    self.assertTrue(tab.locator('main [name="baseline"]').first.is_visible())
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                finally:
                    browser.close()
