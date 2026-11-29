import unittest,json,tempfile
from pathlib import Path
from test_consolidation import fixture
from aruba_central.family_consistency import family_consistency
from aruba_central.config_app import Workspace

class FamilyConsistencyTests(unittest.TestCase):
    def test_literal_variants_keep_missing_evidence_separate(self):
        data=fixture()
        report=family_consistency(data,"ACCESS_SWITCH","layer2-vlan",keyword="10")
        self.assertEqual(report["total"],1)
        row=report["rows"][0]
        self.assertEqual(len(row["variants"]),2)
        self.assertEqual(row["states"],{"definition_observed":2,"unqualified":1})
        self.assertFalse(report["safe_to_apply"])
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        report=family_consistency(data,"ACCESS_SWITCH","layer2-vlan",cohort="2",keyword="10")
        self.assertEqual(report["devices"],1)
        self.assertEqual(report["uncertain_membership"],2)
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            html=Workspace(d).assessment({"snapshot":name,"mode":"consistency","persona":"ACCESS_SWITCH","module":"layer2-vlan"})
            self.assertIn("Captured consistency evidence",html)

    def test_variant_difference_requires_qualified_current_window_devices(self):
        from aruba_central.family_consistency import compare_variants
        data=fixture()
        report=family_consistency(data,"ACCESS_SWITCH","layer2-vlan",keyword="10")
        diff=compare_variants(data,"ACCESS_SWITCH","layer2-vlan",report,"10","3","4")
        self.assertTrue(diff["fields"])
        self.assertFalse(diff["safe_to_apply"])
        with self.assertRaises(ValueError):
            compare_variants(data,"ACCESS_SWITCH","layer2-vlan",report,"10","3","5")
