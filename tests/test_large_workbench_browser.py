"""Exercise compact selectors and worklists with larger synthetic datasets."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from aruba_central.config_app import Workspace
from test_management_workbench_browser import served, sync_playwright
from test_toolbox_visual_audit import synthetic_bundle


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class LargeWorkbenchBrowserTests(unittest.TestCase):
    def test_large_inventory_and_assignment_selection(self):
        bundle = synthetic_bundle()
        entry = bundle["results"]["ACCESS_SWITCH"]
        for i in range(100, 166):
            entry["scopes"].append({"id":str(i), "kind":"device",
                "name":"Repeated name" if i in (100,101) else f"Synthetic switch {i}",
                "metadata":{"deviceGroupId":60}})
        roles=bundle["library"]["modules"]["roles"]["profiles"]
        roles.update({f"synthetic-role-{i:02d}":{"name":f"synthetic-role-{i:02d}"} for i in range(48)})
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-large-synthetic.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    for width in (1440,390):
                        tab=browser.new_page(viewport={"width":width,"height":900})
                        tab.set_default_timeout(5000)
                        errors=[]
                        tab.on("pageerror",lambda exc:errors.append(str(exc)))
                        def go(route, **query):
                            self.assertEqual(tab.goto(address+route+"?"+urlencode({"snapshot":name,**query})).status,200)
                        go("scopes",persona="ACCESS_SWITCH",kind="device")
                        grid=tab.locator("[data-paginated]").first
                        self.assertGreater(grid.locator("tbody tr").count(),60)
                        self.assertTrue(grid.evaluate("el=>el.hasAttribute('data-long-grid')"))
                        grid.locator("[data-table-search]").fill("Synthetic switch 165")
                        self.assertEqual(grid.locator("tbody tr:visible").count(),1)
                        grid.get_by_role("button",name="Clear table search").click()
                        self.assertEqual(grid.locator("tbody tr:visible").count(),30)
                        go("assignments",mode="batch",persona="ACCESS_SWITCH")
                        profile=tab.get_by_role("group",name="Library profiles",exact=True)
                        scopes=tab.get_by_role("group",name="Common destinations",exact=True)
                        profile.locator("[data-choice-search]").fill("synthetic-role")
                        for i in range(12):
                            profile.get_by_role("checkbox",name=f"roles / synthetic-role-{i:02d}",exact=True).check()
                        self.assertEqual(tab.locator("#batch-selection-count").inner_text(),"12 / 12 selected")
                        self.assertTrue(profile.get_by_role("checkbox",name="roles / synthetic-role-12",exact=True).is_disabled())
                        profile.get_by_role("checkbox",name="roles / synthetic-role-00",exact=True).uncheck()
                        self.assertTrue(profile.get_by_role("checkbox",name="roles / synthetic-role-12",exact=True).is_enabled())
                        profile.get_by_role("checkbox",name="roles / synthetic-role-12",exact=True).check()
                        profile.get_by_role("checkbox",name="Selected only").check()
                        self.assertEqual(profile.locator("[data-choice-row]:visible").count(),12)
                        scopes.locator("[data-choice-search]").fill("Repeated name")
                        self.assertEqual(scopes.locator("[data-choice-row]:visible").count(),2)
                        self.assertTrue(scopes.get_by_text("Repeated name (100)",exact=True).is_visible())
                        self.assertTrue(scopes.get_by_text("Repeated name (101)",exact=True).is_visible())
                        scopes.get_by_role("checkbox",name="Select Repeated name (100)",exact=True).check()
                        scopes.locator("[data-choice-search]").fill("165")
                        scopes.locator('[data-batch-target="165"]').check()
                        self.assertEqual(set(tab.locator("#batch-targets").input_value().split(",")),{"100","165"})
                        self.assertTrue(tab.get_by_role("button",name="Review selected profiles and scopes",exact=True).is_enabled())
                        self.assertEqual(len(json.loads(tab.locator("#batch-profiles").input_value())),12)
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                        self.assertEqual(errors,[])
                        tab.close()
                finally:
                    browser.close()
