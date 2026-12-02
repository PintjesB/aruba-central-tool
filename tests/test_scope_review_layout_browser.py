"""Result-first scope review on the shared synthetic capture."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from aruba_central.config_app import Workspace
from test_toolbox_visual_audit import synthetic_bundle, task_surface_metrics
from test_management_workbench_browser import served, sync_playwright


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class ScopeReviewLayoutTests(unittest.TestCase):
    def test_device_group_and_membership_result_first(self):
        bundle=synthetic_bundle()
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory)/name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    for mode,params,selector in (
                        ("device",{"persona":"ACCESS_SWITCH","device":"3"},"#device-module-worklist"),
                        ("groups",{"persona":"ACCESS_SWITCH"},"#captured-group-worklist"),
                        ("membership",{},"#scope-membership-worklist"),
                    ):
                        with self.subTest(mode=mode):
                            response=tab.goto(address+"scopes?"+urlencode({"snapshot":name,"mode":mode,**params}))
                            self.assertEqual(response.status,200)
                            worklist=tab.locator(selector)
                            self.assertTrue(worklist.is_visible())
                            self.assertEqual(tab.locator("main > .metric-grid").count(),0)
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                            self.assertLess(worklist.bounding_box()["y"],720)
                            row=worklist.locator("tbody tr:visible").first
                            self.assertTrue(row.is_visible())
                            self.assertLess(row.bounding_box()["y"],844)
                            if mode=="device":
                                actions=tab.get_by_role("heading",name="Device review actions")
                                self.assertLess(worklist.bounding_box()["y"],actions.bounding_box()["y"])
                                self.assertEqual(tab.locator("main").get_by_text("Saved filters",exact=True).count(),0)
                            if mode=="groups":
                                planning=tab.locator(".group-planning-options")
                                self.assertFalse(planning.evaluate("el=>el.open"))
                                planning.locator("summary").click()
                                self.assertTrue(planning.locator('[name="device"]').is_visible())
                                self.assertTrue(planning.locator('[name="proposed_name"]').is_visible())
                finally:
                    browser.close()
