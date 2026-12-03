"""Typed audit rules and evidence-specific empty states."""
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode, parse_qs, urlsplit

from aruba_central.config_app import Workspace
from aruba_central.local_audit_collections import list_collections,read_collection
from test_consolidation import fixture
from test_management_workbench_browser import served,sync_playwright
from test_toolbox_visual_audit import audit_browser


class EvidenceEmptyStateTests(unittest.TestCase):
    def test_collection_empty_states_do_not_infer_absence(self):
        for module,mode,noun in (("net-services","services","service definitions"),
                                 ("net-groups","network-groups","network group definitions")):
            for status,confirmed,pagination,title in (
                ("list_parsed",True,"complete","No "+noun+" in the count-confirmed capture"),
                ("list_parsed",True,"incomplete","No "+noun+" returned"),
                ("list_parsed",False,"complete","No "+noun+" returned"),
                ("empty_object",False,None,noun.capitalize()+" unavailable")):
                with self.subTest(module=module,status=status,confirmed=confirmed,pagination=pagination),tempfile.TemporaryDirectory() as d:
                    bundle=fixture()
                    bundle["library"]["modules"][module]={"status":status,"count_confirmed":confirmed,
                        "pagination_status":pagination,"profiles":{}}
                    name="config-audit-example.json"
                    capture=Path(d)/name
                    capture.write_text(json.dumps(bundle))
                    original=capture.read_bytes()
                    html=Workspace(d).library({"snapshot":name,"mode":mode})
                    self.assertIn(title,html)
                    self.assertIn("Review capture coverage",html)
                    self.assertNotIn("Captured definitions</h2>",html)
                    self.assertNotIn("Captured service definitions</h2>",html)
                    if status!="list_parsed" or not confirmed or pagination!="complete":
                        self.assertIn("Absence is not established.",html)
                    self.assertEqual(capture.read_bytes(),original)

    def test_no_individual_observations_and_no_filtered_matches_are_distinct(self):
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as d:
            capture=Path(d)/name
            bundle=fixture()
            capture.write_text(json.dumps(bundle))
            w=Workspace(d)
            html=w.assessment({"snapshot":name,"mode":"keyed"})
            self.assertIn("No individual profile observations are available",html)
            self.assertIn("Review capture coverage",html)
            identity=w.assessment({"snapshot":name,"mode":"identities"})
            self.assertIn("No identity groups identified in captured evidence",identity)
            self.assertIn("does not establish complete identity coverage",identity)
            bundle["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"3":{"layer2-vlan":{"20":{
                "effective":{"status":"identity_observed","differences":[],"profile":{"vlan":20,"name":"Local repeat"}}}}}}}}
            capture.write_text(json.dumps(bundle))
            html=w.assessment({"snapshot":name,"mode":"keyed","q":"nonexistent"})
            self.assertIn("No captured observations match the selected filters",html)
            self.assertIn("Show all observations",html)
            self.assertNotIn("No individual profile observations are available",html)


@unittest.skipUnless(sync_playwright,"Browser dependency unavailable")
class CustomAuditBrowserTests(unittest.TestCase):
    def test_typed_rule_result_edit_recovery_and_exact_local_save(self):
        bundle=fixture()
        profile=bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]["profiles"]["20"]
        profile["test-number"]=9007199254740993
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as d:
            capture=Path(d)/name
            capture.write_text(json.dumps(bundle))
            original=capture.read_bytes()
            base={"snapshot":name,"mode":"audit-rules","persona":"ACCESS_SWITCH","module":"layer2-vlan","scope":"3","identity":"20"}
            with served(Workspace(d)) as address,sync_playwright() as pw:
                browser=audit_browser(pw)
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    tab.set_default_timeout(5000)
                    errors=[]
                    tab.on("pageerror",lambda exc:errors.append(str(exc)))
                    self.assertEqual(tab.goto(address+"assessment?"+urlencode(base)).status,200)
                    form=tab.locator("#custom-audit-form")
                    kind=form.locator("#audit-value-kind")
                    literal=form.locator("#audit-value-text")
                    raw=form.locator('[name="expected"]')
                    self.assertFalse(raw.is_visible())
                    form.locator('[name="field"]').fill("vlan")
                    kind.select_option("string")
                    literal.fill("20")
                    form.get_by_role("button",name="Evaluate rule").click()
                    result=tab.locator("#custom-audit-results")
                    self.assertIn("Does not match rule",result.inner_text())
                    self.assertEqual(result.locator("[data-audit-expected]").inner_text(),'"20"')
                    self.assertEqual(form.count(),0)
                    tab.get_by_role("link",name="Change rule").click()
                    self.assertEqual(kind.input_value(),"string")
                    self.assertEqual(literal.input_value(),"20")
                    self.assertEqual(form.locator('[name="identity"]').input_value(),"20")
                    form.locator('[name="field"]').fill("test-number")
                    form.locator('[name="operator"]').select_option("at_least")
                    self.assertEqual(kind.input_value(),"number")
                    self.assertEqual(kind.evaluate("el=>Array.from(el.options,o=>o.value)"),["number"])
                    literal.fill("true")
                    form.get_by_role("button",name="Evaluate rule").click()
                    self.assertIn("valid JSON number",form.locator("#audit-value-error").inner_text())
                    form.locator('[name="operator"]').select_option("one_of")
                    self.assertEqual(kind.input_value(),"json")
                    self.assertEqual(kind.evaluate("el=>Array.from(el.options,o=>o.value)"),["json"])
                    literal.fill("{}")
                    form.get_by_role("button",name="Evaluate rule").click()
                    self.assertIn("one to fifty values",form.locator("#audit-value-error").inner_text())
                    form.locator('[name="operator"]').select_option("at_least")
                    literal.fill("9007199254740993")
                    form.get_by_role("button",name="Evaluate rule").click()
                    self.assertIn("Matches rule",result.inner_text())
                    self.assertEqual(result.locator("[data-audit-expected]").inner_text(),"9007199254740993")
                    self.assertEqual(parse_qs(urlsplit(tab.url).query)["expected"],["9007199254740993"])
                    tab.get_by_role("button",name="Save reusable audit check").click()
                    saved=list_collections(d)
                    self.assertEqual(len(saved),1)
                    self.assertEqual(read_collection(d,saved[0]["id"])["rules"][0]["expected"],9007199254740993)
                    tab.goto(address+"assessment?"+urlencode({**base,"field":"vlan","operator":"equals","expected":"20","audit_task":"edit"}))
                    literal.fill("not JSON")
                    with tab.expect_navigation() as response:
                        form.get_by_role("button",name="Evaluate rule").click()
                    self.assertEqual(response.value.status,400)
                    self.assertIn("valid JSON",tab.get_by_role("alert").first.inner_text())
                    self.assertEqual(literal.input_value(),"not JSON")
                    form.locator('[name="operator"]').select_option("present")
                    self.assertFalse(form.locator("#audit-typed-value").is_visible())
                    form.get_by_role("button",name="Evaluate rule").click()
                    self.assertIn("Matches rule",result.inner_text())
                    self.assertEqual(result.locator("[data-audit-expected]").count(),0)
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    self.assertEqual(errors,[])
                    self.assertEqual(capture.read_bytes(),original)
                    self.assertEqual(len(list_collections(d)),1)
                    # No-JS entry still accepts the original literal query contract.
                    fallback=browser.new_page(java_script_enabled=False)
                    fallback.goto(address+"assessment?"+urlencode(base))
                    fallback.locator('#custom-audit-form [name="field"]').fill("vlan")
                    fallback.locator('#custom-audit-form [name="expected"]').fill("20")
                    fallback.get_by_role("button",name="Evaluate rule").click()
                    self.assertIn("Matches rule",fallback.locator("#custom-audit-results").inner_text())
                finally:
                    browser.close()

    def test_service_and_group_scope_choices_update_without_submission(self):
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as d:
            capture=Path(d)/name
            capture.write_text(json.dumps(fixture()))
            original=capture.read_bytes()
            with served(Workspace(d)) as address,sync_playwright() as pw:
                browser=audit_browser(pw)
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    for mode,action in (("services","Review services"),("network-groups","Review groups")):
                        tab.goto(address+"library?"+urlencode({"snapshot":name,"mode":mode}))
                        self.assertTrue(tab.locator(".evidence-empty").is_visible())
                        before=tab.url
                        tab.locator('main select[name="persona"]').select_option("ACCESS_SWITCH")
                        self.assertEqual(tab.url,before)
                        tab.locator('main select[name="scope"]').select_option("3")
                        tab.get_by_role("button",name=action).click()
                        self.assertIn("Absence is not established",tab.locator(".evidence-empty").inner_text())
                        self.assertEqual(parse_qs(urlsplit(tab.url).query)["scope"],["3"])
                    self.assertEqual(capture.read_bytes(),original)
                finally:
                    browser.close()
