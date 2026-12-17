"""Guided port picker acceptance with synthetic evidence."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode,urlsplit
from aruba_central.config_app import Workspace
from test_toolbox_visual_audit import audit_browser,synthetic_bundle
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


    def test_removing_a_selected_port_preserves_keyboard_focus(self):
        bundle=synthetic_bundle()
        records=bundle["results"]["ACCESS_SWITCH"]["modules"]["ethernet-interfaces"]["scope_results"]
        for sid in ("3","4"):
            row=next(record for record in records if record["scope"]==sid)
            row["effective_view"]={"status":"list_parsed","profiles":{
                f"1/1/{i}":{"name":f"1/1/{i}","mtu":1500} for i in range(1,4)}}
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as directory:
            capture=Path(directory)/name
            original=json.dumps(bundle).encode()
            capture.write_bytes(original)
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=audit_browser(pw)
                try:
                    for width in (390,1440):
                        with self.subTest(width=width):
                            tab=browser.new_page(viewport={"width":width,"height":844})
                            tab.set_default_timeout(5000)
                            blocked=[]
                            def local_only(route):
                                req=route.request
                                if req.method=="GET" and urlsplit(req.url).netloc==urlsplit(address).netloc:
                                    route.continue_()
                                else:
                                    blocked.append(req.method)
                                    route.abort()
                            tab.route("**/*",local_only)
                            try:
                                query={"snapshot":name,"workflow":"port-designer","persona":"ACCESS_SWITCH",
                                       "device":"3","action":"search"}
                                url=address+"advanced?"+urlencode(query)
                                self.assertEqual(tab.goto(url).status,200)
                                tab.get_by_role("button",name="Add visible qualified ports").press("Enter")
                                labels=lambda:tab.locator("#selected-port-list button")
                                def has_focus(locator):
                                    return locator.evaluate("node => node === document.activeElement")
                                self.assertEqual(labels().count(),3)
                                review=tab.get_by_role("button",name="Review selected ports")
                                self.assertTrue(review.is_enabled())
                                # Press on the real focused control, then continue from the
                                # replacement focus without locating the next button first.
                                labels().nth(1).press("Enter")
                                self.assertEqual(labels().count(),2)
                                self.assertTrue(has_focus(labels().last),tab.evaluate("document.activeElement.tagName"))
                                self.assertTrue(labels().last.get_attribute("aria-label").endswith(" / 1/1/3"))
                                self.assertTrue(review.is_enabled())
                                tab.keyboard.press("Space")
                                self.assertEqual(labels().count(),1)
                                self.assertTrue(has_focus(labels().first))
                                self.assertTrue(labels().first.get_attribute("aria-label").endswith(" / 1/1/1"))
                                self.assertTrue(review.is_disabled())
                                tab.keyboard.press("Enter")
                                self.assertEqual(labels().count(),0)
                                available=tab.locator('[data-add-port="3:1/1/1"]')
                                self.assertTrue(has_focus(available))
                                self.assertTrue(available.is_enabled())
                                self.assertEqual(tab.locator('#port-design-form [name="ports"]').input_value(),"")
                                self.assertEqual(tab.goto(address+"advanced?"+urlencode({**query,"ports":"4:1/1/1"})).status,200)
                                labels().first.press("Enter")
                                self.assertEqual(labels().count(),0)
                                self.assertTrue(has_focus(tab.get_by_role("button",name="Find ports")))
                                self.assertEqual(tab.goto(address+"advanced?"+urlencode({**query,"ports":"3:1/1/1"})).status,200)
                                search=tab.get_by_role("textbox",name="Port identity contains")
                                search.focus()
                                labels().first.evaluate("button => button.click()")
                                self.assertEqual(labels().count(),0)
                                self.assertTrue(has_focus(search))
                                self.assertFalse(blocked)
                            finally:
                                tab.close()
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(),original)
