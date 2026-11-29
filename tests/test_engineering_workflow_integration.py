import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.combined_optimizer import combined_optimization
from aruba_central.engineering_projects import create_project,project_review,list_projects
from aruba_central.review_manifest import validate_selection,reconstruct_selection
from test_consolidation import fixture

class EngineeringWorkflowIntegrationTests(unittest.TestCase):
    def test_combined_scenario_round_trips_through_project_and_review_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            path=Path(directory)/name
            path.write_text(json.dumps(fixture()),encoding="utf-8")
            w=Workspace(directory)
            bundle=w.reviewed_snapshot(name)
            scenario=combined_optimization(w,name,bundle)
            self.assertTrue(scenario["selected"])
            manifest=scenario["manifest"]
            validation=validate_selection(w,manifest)
            self.assertTrue(validation["review_export_gates_passed"])
            self.assertEqual(validation["possible_recipient_overlap_pairs"],0)
            plan=reconstruct_selection(w,manifest)
            self.assertFalse(plan["safe_to_apply"])
            record=create_project(w,"Synthetic project","Review-only",manifest)
            self.assertEqual(list_projects(directory),[record])
            self.assertEqual(project_review(w,record)["state"],"review_gates_passed")
            self.assertIn("Synthetic project",w.assessment({"snapshot":name,"mode":"projects","project":record["id"]}))
            self.assertIn("Combined consolidation scenario",w.assessment({"snapshot":name,"mode":"combined-optimizer"}))
            path.write_text(path.read_text(encoding="utf-8")+" ",encoding="utf-8")
            self.assertEqual(project_review(w,record)["state"],"snapshot_or_selection_unverified")
