import unittest,json,tempfile
from pathlib import Path
from test_consolidation import fixture
from aruba_central.assignment_matrix import assignment_matrix
from aruba_central.config_app import Workspace

class AssignmentMatrixTests(unittest.TestCase):
    def test_exact_library_visibility_and_unknown_are_distinct(self):
        data=fixture()
        report=assignment_matrix(data,"ACCESS_SWITCH","layer2-vlan")
        row=next(r for r in report["rows"] if r["identity"]=="30")
        self.assertEqual([c["state"] for c in row["cells"]],["matching_body","matching_body","unqualified"])
        self.assertFalse(report["safe_to_apply"])
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            self.assertIn("Profile × device evidence",Workspace(d).library({"snapshot":name,"mode":"assignment-matrix"}))

    def test_filter_before_pagination(self):
        report=assignment_matrix(fixture(),"ACCESS_SWITCH","layer2-vlan",profile_filter="30",device_filter="3")
        self.assertEqual(report["profile_total"],1)
        self.assertEqual([r["identity"] for r in report["rows"]],["30"])
        self.assertEqual([d["id"] for d in report["devices"]],["3"])
        self.assertGreater(report["all_devices"],report["device_total"])

    def test_cohort_keeps_unknown_membership_separate(self):
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        report=assignment_matrix(data,"ACCESS_SWITCH","layer2-vlan",cohort="2")
        self.assertEqual([d["id"] for d in report["devices"]],["3"])
        self.assertEqual(report["uncertain_membership"],2)
        with self.assertRaises(ValueError):assignment_matrix(data,"ACCESS_SWITCH","layer2-vlan",cohort="unknown")
