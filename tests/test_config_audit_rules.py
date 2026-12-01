import unittest
from test_consolidation import fixture
from aruba_central.config_audit_rules import audit_rule

class ConfigAuditRuleTests(unittest.TestCase):
    def test_typed_rules_distinguish_false_missing_and_unknown_views(self):
        data=fixture()
        report=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","equals",20)
        self.assertEqual(report["counts"]["matches_rule"],2)
        self.assertEqual(report["coverage"]["empty_object"],1)
        report=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","missing","equals",False)
        self.assertTrue(all(r["status"]=="field_unavailable" for r in report["rows"]))
        self.assertFalse(report["safe_to_apply"])
        with self.assertRaises(ValueError):audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","execute")


    def test_cohort_and_exact_identity_do_not_infer_missing_settings(self):
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        result=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","equals",20,scope="2",identity="20")
        self.assertEqual(result["selected_devices"],1)
        self.assertEqual(result["uncertain_membership"],2)
        self.assertEqual([(r["scope"],r["identity"],r["status"]) for r in result["rows"]],[("3","20","matches_rule")])
        result=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","equals",99,scope="3",identity="99")
        self.assertEqual(result["rows"][0]["status"],"unqualified")
        data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]["count_confirmed"]=True
        result=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","equals",99,scope="3",identity="99")
        self.assertEqual(result["rows"][0]["status"],"profile_count_confirmed_absent")

    def test_numeric_thresholds_do_not_coerce_values(self):
        data=fixture()
        result=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","at_least",20,identity="20")
        self.assertEqual(result["counts"]["matches_rule"],2)
        result=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","less_than",20,identity="20")
        self.assertEqual(result["counts"]["does_not_match_rule"],2)
        with self.assertRaises(ValueError):audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","at_least",True)
        with self.assertRaises(ValueError):audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","at_least",float("nan"))

    def test_literal_alternatives_preserve_json_types(self):
        data=fixture()
        for operator,expected,state in (("one_of",[20,30],"matches_rule"),("one_of",["20",True],"does_not_match_rule"),("none_of",["20"],"matches_rule")):
            with self.subTest(operator=operator,expected=expected):
                result=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan",operator,expected,identity="20")
                self.assertEqual(result["counts"][state],2)
        for invalid in ([],20,[float("inf")]):
            with self.assertRaises(ValueError):audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","one_of",invalid)

    def test_custom_rule_can_be_saved_as_reusable_collection(self):
        import json,tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            html=Workspace(directory).assessment({"snapshot":name,"mode":"audit-rules","persona":"ACCESS_SWITCH","module":"layer2-vlan","field":"vlan","operator":"equals","expected":"20"})
            self.assertIn("Save reusable audit check",html)
            self.assertIn("1 not parsed; 1 inspected without result rows; 0 selected devices not inspected",html)
            self.assertIn("A missing result is not a match.",html)
            self.assertIn("audit-collection",html)

    def test_array_membership_preserves_literal_types(self):
        data=fixture()
        profiles=data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]["profiles"]
        profiles["20"]["test-members"]=[20,"30",{"role":"guest"}]
        def evaluate(operator,expected):
            return audit_rule(data,"ACCESS_SWITCH","layer2-vlan","test-members",operator,expected,scope="3",identity="20")["rows"][0]["status"]
        self.assertEqual(evaluate("contains_all",[20,{"role":"guest"}]),"matches_rule")
        self.assertEqual(evaluate("contains_all",[20,30]),"does_not_match_rule")
        self.assertEqual(evaluate("contains_any",[30,"30"]),"matches_rule")
        profiles["20"]["test-members"]="30"
        self.assertEqual(evaluate("contains_any",["30"]),"array_value_unqualified")
        with self.assertRaises(ValueError):evaluate("contains_all",[])

    def test_audit_builder_offers_captured_scope_and_module_selectors(self):
        import json,tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            html=Workspace(directory).assessment({"snapshot":name,"mode":"audit-rules","persona":"ACCESS_SWITCH","module":"layer2-vlan","scope":"2"})
            self.assertIn('data-scope-filters=',html)
            self.assertIn('name="scope" id="scope"',html)
            self.assertIn('<option value="2" selected>',html)

    def test_exact_identity_reports_unavailable_device_context(self):
        data=fixture()
        result=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","equals",30,identity="30")
        self.assertEqual(len(result["rows"]),3)
        self.assertEqual(result["counts"]["matches_rule"],2)
        unknown=next(r for r in result["rows"] if r["scope"]=="5")
        self.assertEqual(unknown["status"],"unqualified")
        self.assertEqual(unknown["collection_state"],"empty_object")
        self.assertEqual(unknown["definition_state"],"unqualified")


    def test_device_evidence_distinguishes_unparsed_uninspected_and_empty_results(self):
        data=fixture()
        result=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","equals",20)
        self.assertEqual(result["device_evidence"],{
            "inspected_collections":3,"parsed_collections":2,"unparsed_collections":1,
            "inspected_without_result_rows":1,"selected_not_inspected":0})
        limited=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","equals",20,limit=1)
        self.assertTrue(limited["truncated"])
        self.assertEqual(limited["device_evidence"],{
            "inspected_collections":1,"parsed_collections":1,"unparsed_collections":0,
            "inspected_without_result_rows":0,"selected_not_inspected":2})
        exact=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","vlan","equals",20,identity="20")
        self.assertEqual(exact["device_evidence"]["unparsed_collections"],1)
        self.assertEqual(exact["device_evidence"]["inspected_without_result_rows"],0)
        self.assertFalse(exact["safe_to_apply"])


    def test_collection_view_discloses_missing_results_and_unavailable_context(self):
        import json,tempfile
        from copy import deepcopy
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from aruba_central.audit_rule_collection_view import collection_view, EXAMPLE
        doc=deepcopy(EXAMPLE)
        doc["rules"].append({**doc["rules"][0],"name":"Unavailable context","scope":"unknown"})
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(fixture()))
            html=collection_view(Workspace(d),{"snapshot":name},document=doc)
            self.assertIn("1 not parsed; 1 inspected without result rows; 0 selected devices not inspected",html)
            self.assertIn("Device coverage unavailable:",html)
            self.assertIn("No literal result is established.",html)


    def test_literal_audit_excludes_credential_paths_and_nested_values(self):
        import json
        data=fixture()
        profile=data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]["profiles"]["20"]
        profile["authentication"]={"mode":"example","client-secret":"SYNTHETIC-CREDENTIAL-MARKER"}
        profile["nested-list"]=[{"shared-secret":"SYNTHETIC-CREDENTIAL-MARKER"}]
        for operator in ("equals","present","absent"):
            with self.assertRaises(ValueError):
                audit_rule(data,"ACCESS_SWITCH","layer2-vlan","authentication/client-secret",operator,None)
        for field in ("authentication","nested-list"):
            report=audit_rule(data,"ACCESS_SWITCH","layer2-vlan",field,"present",None,scope="3",identity="20")
            self.assertEqual(report["rows"][0]["status"],"credential_value_excluded")
            self.assertNotIn("value",report["rows"][0])
            self.assertNotIn("SYNTHETIC-CREDENTIAL-MARKER",json.dumps(report))
        report=audit_rule(data,"ACCESS_SWITCH","layer2-vlan","authentication/mode","equals","example",scope="3",identity="20")
        self.assertEqual(report["rows"][0]["status"],"matches_rule")
        with self.assertRaises(ValueError):
            audit_rule(data,"ACCESS_SWITCH","layer2-vlan","authentication","equals",{"client-secret":"example"})
