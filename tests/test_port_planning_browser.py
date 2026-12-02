"""Exercise the newly integrated offline planning controls with synthetic evidence."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from test_consolidation import fixture

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright=None

@unittest.skipUnless(sync_playwright,"Browser test dependency unavailable")
class PlanningBrowserTests(unittest.TestCase):
    def test_port_picker_and_literal_template_review(self):
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        entry["scopes"][2]["metadata"]={"siteId":2}
        ports={"1/1/1":{"name":"1/1/1","mtu":1500},"1/1/2":{"name":"1/1/2","mtu":9000},"1/1/3":{"name":"1/1/3","routing":True}}
        entry["modules"]["ethernet-interfaces"]["scope_results"][2]["effective_view"]={"status":"list_parsed","profiles":ports}
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(data))
            w=Workspace(directory)
            query={"snapshot":name,"workflow":"port-designer","persona":"ACCESS_SWITCH"}
            html=w.advanced({**query,"device":"3","action":"search"})
            review=w.advanced({**query,"ports":"3:1/1/1\n3:1/1/2","fields":"mtu","template":json.dumps({"mtu":1500})})
            vlan=w.scopes({"snapshot":name,"mode":"vlan-lifecycle","persona":"ACCESS_SWITCH","cohort":"2","identity":"20","expected_name":"Local repeat"})
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    view=browser.new_page(viewport={"width":1440,"height":900})
                    view.set_default_timeout(5000)
                    errors=[]
                    view.on("pageerror",lambda exc:errors.append(str(exc)))
                    view.set_content(html)
                    self.assertEqual(view.locator("[data-add-port]").count(),2)
                    view.locator('[data-add-port="3:1/1/1"]').click()
                    self.assertTrue(view.locator('[data-add-port="3:1/1/1"]').is_disabled())
                    view.locator("#add-visible-ports").click()
                    view.locator("#add-visible-ports").click()
                    self.assertIn("2 selected ports",view.locator("#port-selection-status").inner_text())
                    self.assertEqual(view.locator("#port-design-form textarea[name=ports]").input_value(),"3:1/1/1\n3:1/1/2")
                    view.locator("#port-exact-selectors > summary").click()
                    view.locator("#port-design-form textarea[name=ports]").fill("\n".join("3:2/1/"+str(i) for i in range(50)))
                    before=view.locator("#port-design-form textarea[name=ports]").input_value()
                    view.locator("#add-visible-ports").click()
                    self.assertEqual(view.locator("#port-design-form textarea[name=ports]").input_value(),before)
                    self.assertIn("Selection exceeds",view.locator("#port-selection-status").inner_text())
                    view.set_content(review)
                    self.assertIn("Target comparison",view.locator("main").inner_text())
                    self.assertEqual(view.locator("main [data-export-csv]").count(),0)
                    self.assertEqual(view.locator("main").get_by_text("Saved filters",exact=True).count(),0)
                    self.assertEqual(view.get_by_text("Target prerequisites",exact=True).count(),0)
                    self.assertEqual(view.locator("#port-design-form").count(),0)
                    self.assertNotIn("Shared field candidates",view.locator("main").inner_text())
                    self.assertEqual(view.get_by_role("link",name="Change selection").count(),1)
                    self.assertEqual(view.locator('form[action$="port-template"]').count(),1)
                    self.assertIn("Literal difference",view.locator("main").inner_text())
                    self.assertIn("Literal match",view.locator("main").inner_text())
                    view.set_content(vlan)
                    self.assertIn("Proposed VLAN identity review",view.locator("main").inner_text())
                    self.assertIn("Uncertain membership",view.locator("main").inner_text())
                    self.assertEqual(view.locator("main .metric-card").count(),0)
                    self.assertEqual(view.locator("main").get_by_text("Saved filters",exact=True).count(),0)
                    self.assertIn("Library:",view.locator("main").inner_text())
                    self.assertEqual(errors,[])
                finally:
                    browser.close()
