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


    def test_destination_dependencies_use_each_recipient_and_retain_conflicts(self):
        bundle = self.fixture()
        library = bundle["library"]["modules"]
        library["roles"] = {"status": "list_parsed", "profiles": {
            "example": {"name": "example", "vlan-parameters": {"wired-access-vlan-id": 10}}}}
        vlan_rows = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        left = next(r for r in vlan_rows if r["scope"] == "3")["effective_view"]
        right = next(r for r in vlan_rows if r["scope"] == "4")["effective_view"]
        left["profiles"]["10"] = {"vlan": 10, "name": "Observed"}
        right["profiles"].pop("10", None)
        right["count_confirmed"] = True
        result = assignment_plan_preview(bundle, "ACCESS_SWITCH", "roles", "example", ["6", "7"])
        rows = {r["device"]: r for r in result["dependencies"]["rows"] if r["target"] == "10"}
        self.assertEqual(rows["3"]["status"], "observed")
        self.assertEqual(rows["4"]["status"], "not_observed")
        self.assertFalse(result["dependencies"]["complete"])
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {
            "4": {"layer2-vlan": {"10": {"effective": {
                "status": "identity_observed", "profile": {"vlan": 10}}}}}}}}
        result = assignment_plan_preview(bundle, "ACCESS_SWITCH", "roles", "example", ["7"])
        self.assertTrue(any(r["status"] == "evidence_conflict" for r in result["dependencies"]["rows"]))
        right["count_confirmed"] = False
        result = assignment_plan_preview(bundle, "ACCESS_SWITCH", "roles", "example", ["7"])
        self.assertTrue(any(r["status"] == "individual_only" for r in result["dependencies"]["rows"]))

    def test_destination_dependency_section_is_rendered(self):
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            bundle = self.fixture()
            bundle["library"]["modules"]["roles"] = {"status": "list_parsed", "profiles": {
                "example": {"name": "example", "vlan-parameters": {"wired-access-vlan-id": 10}}}}
            (Path(directory) / name).write_text(json.dumps(bundle))
            html = Workspace(directory).assignments({"snapshot": name, "mode": "plan",
                "persona": "ACCESS_SWITCH", "module": "roles", "identity": "example", "scope_ids": "6,7"})
            self.assertIn("Destination dependency evidence", html)
            self.assertIn("wired-access-vlan-id", html)
            self.assertIn("Open target", html)
