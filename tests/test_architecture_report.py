import unittest,json,tempfile
from pathlib import Path
from test_consolidation import fixture
from aruba_central.architecture_report import architecture_report
from aruba_central.config_app import Workspace

class ArchitectureReportTests(unittest.TestCase):
    def test_private_inventory_reports_names_but_not_configuration_values(self):
        data=fixture()
        view=data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]
        view["profiles"]["20"]["secret"]="never-export"
        result=architecture_report(data)
        self.assertEqual(len(result["functions"][0]["devices"]),3)
        self.assertNotIn("never-export",json.dumps(result))
        family=next(r for r in result["functions"][0]["families"] if r["module"]=="layer2-vlan")
        self.assertEqual(next(r["device_count"] for r in family["profiles"] if r["identity"]=="20"),2)
        self.assertFalse(result["safe_to_apply"])
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            html=Workspace(d).assessment({"snapshot":name,"mode":"architecture"})
            self.assertIn("Captured network architecture",html)
            self.assertIn("Print / save PDF",html)
            self.assertNotIn("never-export",html)
