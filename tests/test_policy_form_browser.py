"""Browser acceptance for recoverable policy context and literal flow inputs."""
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
class PolicyFormBrowserTests(unittest.TestCase):
    def test_policy_context_protocol_and_validation_recovery(self):
        bundle=synthetic_bundle()
        anyrole={"type":"ADDRESS_ANY"}
        rule={"position":1,"condition":{"type":"CONDITION_DEFAULT","rule-type":"RULE_ANY","source":anyrole,"destination":anyrole},"action":{"type":"ALLOW"}}
        bundle["library"]["modules"]["policies"]={"status":"list_parsed","profiles":{"synthetic-policy":{"name":"synthetic-policy","type":"POLICY_TYPE_SECURITY","security-policy":{"type":"SECURITY_POLICY_TYPE_DEFAULT","policy-rule":[rule]}}}}
        acl_rule={"position":1,"src-role":"source","vrf":"default","action":"PERMIT","destination":{"address-type":"ADDRESS_NETWORK","ipv4-subnet-address":"192.0.2.0","ipv4-prefix":24}}
        bundle["library"]["modules"]["role-acls"]={"status":"list_parsed","profiles":{"synthetic-acl":{"acl-type":"ACL_IPV4","rules":[acl_rule]}}}
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory)/name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    errors=[]
                    tab.on("pageerror",lambda exc:errors.append(str(exc)))
                    base={"snapshot":name,"workflow":"flow"}
                    tab.goto(address+"advanced?"+urlencode(base))
                    form=tab.locator(".policy-query")
                    self.assertEqual(form.locator("button.primary").count(),1)
                    self.assertFalse(form.locator("details").evaluate("el=>el.open"))
                    form.locator("details > summary").click()
                    form.locator('[name="protocol"]').select_option("IP_UDP")
                    self.assertFalse(form.locator('[name="established"]').is_visible())
                    self.assertTrue(form.locator('[name="established"]').is_disabled())
                    form.locator('[name="protocol"]').select_option("IP_TCP")
                    self.assertTrue(form.locator('[name="established"]').is_visible())
                    self.assertFalse(form.locator('[name="established"]').is_disabled())
                    self.assertEqual(form.locator('[name="destination_port"]').get_attribute("max"),"65535")
                    # Captured names are choices. A role this snapshot never returned stays usable by hand.
                    self.assertEqual(form.locator('select[name="identity"] option').all_inner_texts(),["Choose a policy","synthetic-policy"])
                    form.locator('[name="identity"]').select_option("synthetic-policy")
                    function=next(iter(bundle["results"]))
                    with tab.expect_navigation():
                        form.locator('[name="persona"]').select_option(function)
                    self.assertEqual(form.locator('[name="persona"]').input_value(),function)
                    self.assertTrue(form.locator('[name="persona"]').evaluate("el=>el===document.activeElement"))
                    self.assertEqual(form.locator('[name="identity"]').input_value(),"")
                    self.assertGreater(form.locator('select[name="scope"] option').count(),1)
                    with tab.expect_navigation():
                        form.locator('[name="persona"]').select_option("Library")
                    self.assertEqual(form.locator('[name="scope"]').count(),0)
                    with tab.expect_navigation():
                        form.get_by_role("link",name="Type it instead").click()
                    self.assertEqual(form.locator('input[name="source_role"]').count(),1)
                    response=tab.goto(address+"advanced?"+urlencode({**base,"operation":"review","identity":"synthetic-policy","source_role":"source","destination_role":"destination","destination_port":"70000"}))
                    self.assertEqual(response.status,400)
                    self.assertIn("65535",tab.get_by_role("alert").inner_text())
                    self.assertEqual(form.locator('[name="destination_port"]').input_value(),"70000")
                    self.assertEqual(form.locator('[name="identity"]').input_value(),"synthetic-policy")
                    form.locator('[name="destination_port"]').fill("443")
                    with tab.expect_navigation() as navigation:
                        form.get_by_role("button",name="Check rules").click()
                    self.assertEqual(navigation.value.status,200)
                    self.assertIn("Rule-by-rule flow evidence",tab.locator("main").inner_text())
                    self.assertEqual(form.count(),0)
                    self.assertEqual(tab.locator("main .metric-card:visible").count(),0)
                    self.assertLess(tab.locator("#policy-flow-results tbody tr").first.bounding_box()["y"],844)
                    result=tab.locator("#policy-flow-results")
                    self.assertEqual(result.locator("[data-mobile-records]").count(),1)
                    self.assertEqual(result.locator("td table").count(),0)
                    self.assertIn("ALLOW",result.locator("tbody").inner_text())
                    self.assertTrue(result.locator(".table-scroll").evaluate("el=>el.scrollWidth<=el.clientWidth+2"))
                    tab.get_by_role("link",name="Edit criteria").click()
                    self.assertEqual(form.locator('[name="identity"]').input_value(),"synthetic-policy")
                    self.assertEqual(form.locator('[name="destination_port"]').input_value(),"443")
                    self.assertEqual(tab.locator("#policy-flow-results").count(),0)
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    response=tab.goto(address+"advanced?"+urlencode({"snapshot":name,"workflow":"acl-flow","operation":"review","identity":"synthetic-acl","source_role":"source","vrf":"default","destination":"192.0.2.1/24"}))
                    self.assertEqual(response.status,400)
                    self.assertIn("exact CIDR",tab.get_by_role("alert").inner_text())
                    self.assertEqual(form.locator('[name="destination"]').input_value(),"192.0.2.1/24")
                    form.locator('[name="destination"]').fill("192.0.2.0/24")
                    with tab.expect_navigation() as navigation:
                        form.get_by_role("button",name="Check address").click()
                    self.assertEqual(navigation.value.status,200)
                    self.assertIn("Captured rule occurrences",tab.locator("main").inner_text())
                    self.assertEqual(form.count(),0)
                    self.assertLess(tab.locator("#acl-coverage-results tbody tr").first.bounding_box()["y"],844)
                    tab.get_by_role("link",name="Edit criteria").click()
                    self.assertEqual(form.locator('[name="destination"]').input_value(),"192.0.2.0/24")
                    self.assertEqual(tab.locator("#acl-rule-results").count(),0)
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    self.assertEqual(errors,[])
                finally:
                    browser.close()
