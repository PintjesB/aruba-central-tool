import copy
import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.assignment_plan import assignment_plan_preview
from test_group_review import group_fixture


class AssignmentPlanTests(unittest.TestCase):
    def fixture(self):
        bundle = group_fixture()
        bundle["library"]["assignments"]["rows"] += [
            {"scope-id": "6", "device-function": "ACCESS_SWITCH", "profile-type": "layer2-vlan", "profile-instance": "30"},
            {"scope-id": "7", "device-function": "CAMPUS_AP", "profile-type": "layer2-vlan", "profile-instance": "30"}]
        return bundle

    def test_union_existing_scope_and_unknown_membership(self):
        bundle = self.fixture()
        original = copy.deepcopy(bundle)
        result = assignment_plan_preview(bundle, "ACCESS_SWITCH", "layer2-vlan", "30", ["6", "7", "3"])
        self.assertEqual([row["device"] for row in result["recipients"]], ["3", "4"])
        self.assertEqual(result["additional_observed_recipients"], ["4"])
        self.assertEqual(result["unknown_members"], ["5"])
        self.assertEqual(result["existing_same_profile_unknown"], ["5"])
        recipients = {row["device"]: row for row in result["recipients"]}
        self.assertTrue(recipients["3"]["multiple_proposed_targets"])
        self.assertTrue(recipients["3"]["existing_same_profile_recipient"])
        self.assertEqual(recipients["3"]["status"], "matching_body")
        self.assertFalse(recipients["4"]["existing_same_profile_recipient"])
        self.assertEqual({r["scope"]: r["assignment_observed"] for r in result["targets"]},
                         {"3": False, "6": True, "7": False})
        self.assertFalse(result["safe_to_apply"])
        self.assertFalse(result["assignment_completeness"])
        self.assertEqual(original, bundle)

    def test_conflicting_library_evidence_and_bad_targets(self):
        bundle = self.fixture()
        bundle["keyed_profile_details"] = {"profiles": {"Library": {"": {"layer2-vlan": {"30": {
            "library": {"status": "identity_observed", "profile": {"vlan": 30, "name": "Conflict"}}}}}}}}
        result = assignment_plan_preview(bundle, "ACCESS_SWITCH", "layer2-vlan", "30", ["6"])
        self.assertTrue(result["library_individual_conflict"])
        self.assertEqual(result["recipients"][0]["status"], "individual_evidence_conflict")
        for targets in ([], ["6", "6"], ["unknown"]):
            with self.assertRaises(ValueError):
                assignment_plan_preview(bundle, "ACCESS_SWITCH", "layer2-vlan", "30", targets)
        with self.assertRaises(ValueError):
            assignment_plan_preview(bundle, "ACCESS_SWITCH", "layer2-vlan", "unknown", ["6"])

    def test_private_workbench_renders_scope_selection_and_review(self):
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(self.fixture()))
            workspace = Workspace(directory)
            self.assertIn("Plan bulk assignments", workspace.assignments({"snapshot": name}))
            html = workspace.assignments({"snapshot": name, "mode": "plan", "persona": "ACCESS_SWITCH",
                "module": "layer2-vlan", "identity": "30", "scope_ids": "6,7,3"})
            self.assertIn('data-assignment-target="6"', html)
            self.assertIn("Additional observed recipients", html)
            self.assertIn("Unresolved destination membership", html)
            self.assertIn("No operations generated", html)
