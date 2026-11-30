import unittest,json,tempfile
from pathlib import Path
from test_consolidation import fixture
from aruba_central.profile_template import profile_template
from aruba_central.audit_rule_collections import evaluate_collection
from aruba_central.config_app import Workspace

class ProfileTemplateTests(unittest.TestCase):
    def test_explicit_library_fields_and_exact_target_identity(self):
        data=fixture()
        doc=profile_template(data,"Library","","layer2-vlan","30",["name"],"ACCESS_SWITCH")
        self.assertEqual(doc["rules"][0]["expected"],"Reuse")
        self.assertEqual(doc["rules"][0]["identity"],"30")
        self.assertEqual(evaluate_collection(data,doc)["rules"][0]["counts"]["matches_rule"],2)
        with self.assertRaises(ValueError):profile_template(data,"Library","","layer2-vlan","30",["missing"],"ACCESS_SWITCH")
        with self.assertRaises(ValueError):profile_template(data,"ACCESS_SWITCH","5","layer2-vlan","30",["name"],"ACCESS_SWITCH")
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            html=Workspace(d).assessment({"snapshot":name,"mode":"profile-template","identity":"30","fields":"name"})
            self.assertIn("Save reusable field template",html)


    def test_field_picker_lists_paths_not_values(self):
        from aruba_central.profile_template import template_field_choices
        data=fixture()
        result=template_field_choices(data,"Library","","layer2-vlan","30")
        self.assertIn("name",result["paths"])
        self.assertNotIn("Reuse",result["paths"])
        self.assertFalse(result["truncated"])
        self.assertTrue(template_field_choices(data,"Library","","layer2-vlan","30",limit=1)["truncated"])
        self.assertEqual(template_field_choices(data,"ACCESS_SWITCH","5","layer2-vlan","30")["paths"],[])

    def test_explicit_target_identity_does_not_change_source(self):
        data=fixture()
        doc=profile_template(data,"Library","","layer2-vlan","30",["name"],"ACCESS_SWITCH",target_identity="20")
        self.assertEqual(doc["rules"][0]["expected"],"Reuse")
        self.assertEqual(doc["rules"][0]["identity"],"20")
        with self.assertRaises(ValueError):
            profile_template(data,"Library","","layer2-vlan","30",["name"],"ACCESS_SWITCH",target_identity="")

    def test_credential_paths_and_nested_credential_values_cannot_be_reused(self):
        from aruba_central.profile_template import template_field_choices
        data=fixture()
        body=data["library"]["modules"]["layer2-vlan"]["profiles"]["30"]
        body["auth"]={"password":"synthetic","mode":"example"}
        body["array"]=[{"client-secret":"synthetic"}]
        for field in ("auth/password","auth","array"):
            with self.assertRaises(ValueError):profile_template(data,"Library","","layer2-vlan","30",[field],"ACCESS_SWITCH")
        choices=template_field_choices(data,"Library","","layer2-vlan","30")["paths"]
        self.assertNotIn("auth/password",choices)
        self.assertNotIn("array",choices)
        self.assertIn("auth/mode",choices)

    def test_cross_customer_rebinding_is_explicit_and_preserves_literal_checks(self):
        from aruba_central.audit_rule_collections import rebind_collection
        from copy import deepcopy
        data=fixture()
        original=profile_template(data,"Library","","layer2-vlan","30",["name"],"ACCESS_SWITCH",cohort="1")
        saved=deepcopy(original)
        key=original["rules"][0]["name"]
        mapping={key:{"persona":"ACCESS_SWITCH","scope":"2","identity":"20"}}
        result=rebind_collection(data,original,mapping,"Customer B")
        self.assertEqual(result["rules"][0]["identity"],"20")
        self.assertEqual(result["rules"][0]["scope"],"2")
        self.assertEqual(result["rules"][0]["expected"],"Reuse")
        self.assertEqual(original,saved)
        with self.assertRaises(ValueError):rebind_collection(data,original,{},"Customer B")
        with self.assertRaises(ValueError):rebind_collection(data,original,{key:{**mapping[key],"scope":"missing"}},"Customer B")
