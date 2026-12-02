"""Mobile result-first access workbench interaction acceptance."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode, parse_qs, urlsplit

from aruba_central.config_app import Workspace
from test_toolbox_visual_audit import synthetic_bundle
from test_management_workbench_browser import served, sync_playwright


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class AccessReviewLayoutTests(unittest.TestCase):
    def test_mobile_fleet_results_and_wireless_task_continuity(self):
        bundle=synthetic_bundle()
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory)/name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    errors=[]
                    tab.on("pageerror",lambda exc:errors.append(str(exc)))
                    for mode,persona in (("routing","ACCESS_SWITCH"),("wireless","CAMPUS_AP")):
                        with self.subTest(mode=mode):
                            self.assertEqual(tab.goto(address+"scopes?"+urlencode({"snapshot":name,"mode":mode,"persona":persona})).status,200)
                            worklist=tab.locator("#access-fleet-worklist")
                            self.assertTrue(worklist.is_visible())
                            self.assertLess(worklist.locator("tbody tr:visible").first.bounding_box()["y"],844)
                            self.assertEqual(tab.locator("main .metric-card:visible").count(),0)
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                            disclosure=tab.locator(".access-review-filters")
                            self.assertFalse(disclosure.evaluate("el=>el.open"))
                            disclosure.locator("summary").click()
                            disclosure.locator('[name="body_comparison"]').select_option("different_body")
                            with tab.expect_navigation() as nav:
                                tab.locator('form[data-scope-filters] button[type="submit"]').click()
                            self.assertEqual(nav.value.status,200)
                            self.assertEqual(parse_qs(urlsplit(tab.url).query)["body_comparison"],["different_body"])
                            self.assertIn("1 active",disclosure.locator("summary").inner_text())
                            self.assertEqual(disclosure.locator('[name="body_comparison"]').input_value(),"different_body")
                    tab.get_by_role("link",name="Compare SSIDs",exact=True).click()
                    self.assertEqual(tab.locator("#access-fleet-worklist").count(),0)
                    self.assertEqual(tab.locator("form[data-scope-filters]").count(),0)
                    tab.locator('[name="fleet_identity"]').select_option("Office")
                    with tab.expect_navigation() as nav:
                        tab.get_by_role("button",name="Compare across APs").click()
                    self.assertEqual(nav.value.status,200)
                    self.assertEqual(tab.locator("details.fleet-variant").count(),2)
                    self.assertLess(tab.locator("details.fleet-variant").first.bounding_box()["y"],844)
                    self.assertEqual(tab.locator("main .metric-card:visible").count(),0)
                    self.assertEqual(errors,[])
                finally:
                    browser.close()
