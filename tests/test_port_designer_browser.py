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


    def test_add_port_keeps_keyboard_navigation_in_the_workflow(self):
        from playwright.sync_api import expect

        bundle=synthetic_bundle()
        records=bundle["results"]["ACCESS_SWITCH"]["modules"]["ethernet-interfaces"]["scope_results"]
        for sid in ("3","4"):
            row=next(record for record in records if record["scope"]==sid)
            row["effective_view"]={"status":"list_parsed","profiles":{
                f"1/1/{i}":{"name":f"1/1/{i}","mtu":1500} for i in range(1,4)}}
        with tempfile.TemporaryDirectory() as directory:
            capture=Path(directory)/"config-audit-add-focus.json"
            original=json.dumps(bundle).encode()
            capture.write_bytes(original)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser=audit_browser(pw)
                try:
                    for width,height in ((320,480),(390,844),(1440,900)):
                        with self.subTest(width=width):
                            tab=browser.new_page(viewport={"width":width,"height":height},service_workers="block")
                            denied=[]
                            def local_only(route):
                                req=route.request
                                if req.method=="GET" and urlsplit(req.url).netloc==urlsplit(root).netloc:
                                    route.continue_()
                                else:
                                    denied.append(req.method)
                                    route.abort()
                            tab.route("**/*",local_only)
                            try:
                                query={"snapshot":capture.name,"workflow":"port-designer","persona":"ACCESS_SWITCH",
                                       "device":"3","action":"search"}
                                def open_ports(**extra):
                                    response=tab.goto(root+"advanced?"+urlencode({**query,**extra}))
                                    self.assertEqual(response.status,200)
                                def add(i):
                                    return tab.locator(f'[data-add-port="3:1/1/{i}"]')
                                def visible_focus(control):
                                    expect(control).to_be_focused(timeout=1800)
                                    expect(control).to_be_in_viewport(ratio=0.95)
                                    self.assertTrue(control.evaluate("""el => {
                                        const r=el.getBoundingClientRect();
                                        return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                    }"""))
                                ports=tab.locator('#port-design-form [name="ports"]')
                                review=tab.get_by_role("button",name="Review selected ports")
                                find=tab.get_by_role("button",name="Find ports")
                                open_ports()
                                add(2).press("Enter")
                                visible_focus(add(3))
                                tab.keyboard.press("Space")
                                visible_focus(add(1))
                                tab.keyboard.press("Enter")
                                visible_focus(review)
                                expect(ports).to_have_value("3:1/1/2\n3:1/1/3\n3:1/1/1")
                                open_ports(port_q="1/1/1")
                                add(1).press("Enter")
                                visible_focus(find)
                                expect(review).to_be_disabled()
                                open_ports(port_q="1/1/1",ports="4:1/1/1")
                                search=tab.get_by_role("textbox",name="Port identity contains")
                                search.focus()
                                add(1).evaluate("button => button.click()")
                                visible_focus(search)
                                expect(ports).to_have_value("4:1/1/1\n3:1/1/1")
                                limit="\n".join(f"4:1/2/{i}" for i in range(1,51))
                                open_ports(port_q="1/1/1",ports=limit)
                                add(1).press("Enter")
                                visible_focus(add(1))
                                expect(add(1)).to_be_enabled()
                                expect(ports).to_have_value(limit)
                                expect(tab.locator("#port-selection-status")).to_contain_text("exceeds 50")
                                self.assertEqual(denied,[])
                            finally:
                                tab.close()
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(),original)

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
