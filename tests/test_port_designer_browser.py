"""Guided port picker acceptance with synthetic evidence."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode
from aruba_central.config_app import Workspace
from test_toolbox_visual_audit import synthetic_bundle
from test_management_workbench_browser import served,sync_playwright

@unittest.skipUnless(sync_playwright,"Browser test dependency unavailable")
class PortDesignerBrowserTests(unittest.TestCase):
    def test_select_multiple_devices_and_recover_invalid_input(self):
        bundle=synthetic_bundle()
        records=bundle["results"]["ACCESS_SWITCH"]["modules"]["ethernet-interfaces"]["scope_results"]
        for sid in ("3","4"):
            row=next(r for r in records if r["scope"]==sid)
            row["effective_view"]={"status":"list_parsed","profiles":{"1/1/1":{"name":"1/1/1","mtu":1500},"1/1/2":{"routing":True}}}
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory)/name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    base={"snapshot":name,"workflow":"port-designer","persona":"ACCESS_SWITCH"}
                    self.assertEqual(tab.goto(address+"advanced?"+urlencode(base)).status,200)
                    search=tab.locator("#port-search-form")
                    design=tab.locator("#port-design-form")
                    self.assertLess(search.bounding_box()["y"],design.bounding_box()["y"])
                    self.assertFalse(design.locator('[name="ports"]').is_visible())
                    review=design.get_by_role("button",name="Review selected ports")
                    self.assertTrue(review.is_disabled())
                    for sid in ("3","4"):
                        search.locator('[name="device"]').select_option(sid)
                        search.get_by_role("button",name="Find ports").click()
                        self.assertEqual(tab.locator("[data-add-port]").count(),1)
                        tab.locator("[data-add-port]").click()
                        self.assertEqual(review.is_enabled(),sid=="4")
                    self.assertEqual(design.locator('[name="ports"]').input_value(),"3:1/1/1\n4:1/1/1")
                    self.assertEqual(tab.locator("#selected-port-list .selected-port").count(),2)
                    for check in design.locator("[data-shared-field]").all():
                        check.uncheck()
                    self.assertTrue(review.is_disabled())
                    self.assertIn("select shared fields",tab.locator("#port-selection-status").inner_text())
                    design.locator('[data-shared-field][value="mtu"]').check()
                    self.assertTrue(review.is_enabled())
                    self.assertEqual(design.locator('[name="fields"]').input_value(),"mtu")
                    design.get_by_role("button",name="Review selected ports").click()
                    self.assertTrue(tab.get_by_role("heading",name="Shared field candidates").is_visible())
                    self.assertEqual(tab.locator("#port-design-form").count(),0)
                    self.assertEqual(tab.goto(address+"advanced?"+urlencode({**base,"action":"review","ports":"3:1/1/1","fields":"mtu"})).status,400)
                    self.assertIn("two to fifty",tab.get_by_role("alert").inner_text())
                    self.assertEqual(design.locator('[name="ports"]').input_value(),"3:1/1/1")
                    self.assertTrue(review.is_disabled())
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                finally:
                    browser.close()
