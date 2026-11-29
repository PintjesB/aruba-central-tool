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
