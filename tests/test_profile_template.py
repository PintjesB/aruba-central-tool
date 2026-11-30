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
