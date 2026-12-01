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
            selection = {"snapshot": name, "mode": "plan", "persona": "ACCESS_SWITCH",
                "module": "layer2-vlan", "identity": "30", "scope_ids": "6,7,3"}
            editor = workspace.assignments({**selection, "edit": "1"})
            self.assertIn('data-assignment-target="6"', editor)
            self.assertNotIn("data-placement-results data-no-section-index", editor)
            html = workspace.assignments(selection)
            self.assertNotIn('data-assignment-target="6"', html)
            self.assertIn("additional recipients", html)
            self.assertIn("Change selection", html)
            self.assertNotIn("Export filtered CSV</button>", html)
            self.assertLess(html.index("<h2>Recipient review</h2>"), html.index("<h2>Scope placement review</h2>"))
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


    def test_dependency_chain_follows_only_captured_recipient_profiles(self):
        from aruba_central.assignment_dependencies import assignment_dependency_review
        bundle = self.fixture()
        library = bundle["library"]["modules"]
        library["net-groups"] = {"status": "list_parsed", "profiles": {
            "root": {"name": "root", "exclude": "inner"},
            "inner": {"name": "inner", "exclude": "library-only"}}}
        entry = bundle["results"]["ACCESS_SWITCH"]
        entry["modules"]["net-groups"] = {"scope_results": [
            {"scope": "3", "effective_view": {"status": "list_parsed", "count_confirmed": True,
                "profiles": {"inner": {"name": "inner", "exclude": "leaf"},
                             "leaf": {"name": "leaf", "exclude": "inner"}}}},
            {"scope": "4", "effective_view": {"status": "list_parsed", "count_confirmed": True,
                "profiles": {}}}]}
        recipients = [{"device": "3", "name": "First"}, {"device": "4", "name": "Second"}]
        result = assignment_dependency_review(bundle, "ACCESS_SWITCH", "net-groups", "root", recipients)
        first = [r for r in result["rows"] if r["device"] == "3"]
        self.assertEqual([r["target"] for r in first], ["inner", "leaf", "inner"])
        self.assertEqual([r["depth"] for r in first], [1, 2, 3])
        self.assertEqual(first[0]["library_comparison"], "different")
        self.assertEqual(first[1]["source_context"], "captured_effective")
        self.assertEqual(first[2]["traversal"], "returns_to_chain")
        second = [r for r in result["rows"] if r["device"] == "4"]
        self.assertEqual(len(second), 1)
        self.assertEqual(second[0]["status"], "not_observed")
        self.assertFalse(result["complete"])
        limited = assignment_dependency_review(bundle, "ACCESS_SWITCH", "net-groups", "root", recipients, max_depth=1)
        self.assertEqual(limited["truncated_devices"], ["3"])
        self.assertEqual(limited["rows"][0]["traversal"], "depth_limit")
        capped = assignment_dependency_review(bundle, "ACCESS_SWITCH", "net-groups", "root", recipients, max_rows_per_device=1)
        self.assertEqual(capped["truncated_devices"], ["3"])
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {
            "3": {"net-groups": {"inner": {"effective": {"status": "identity_observed",
                "profile": {"name": "inner", "exclude": "contradiction"}}}}}}}}
        conflict = assignment_dependency_review(bundle, "ACCESS_SWITCH", "net-groups", "root", recipients)
        self.assertEqual([r["status"] for r in conflict["rows"]], ["evidence_conflict", "not_observed"])


    def test_destination_local_review_separates_effective_match_from_committed_collision(self):
        bundle = self.fixture()
        rows = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        group = next(row for row in rows if row["scope"] == "6")
        group["local_view"]["profiles"]["30"] = {"vlan": 30, "name": "Conflicting local"}
        result = assignment_plan_preview(bundle, "ACCESS_SWITCH", "layer2-vlan", "30", ["6"])
        self.assertEqual(result["recipients"][0]["status"], "matching_body")
        local = result["targets"][0]["local_definition_review"]
        self.assertEqual(local["observations"][0]["state"], "different_local_body")
        self.assertFalse(local["coexistence_verified"])
        self.assertEqual(result["recipients"][0]["local_definition_review"]["observations"][0]["state"], "matching_local_body")
        group["local_view"]["profiles"].pop("30")
        group["local_view"]["pagination_status"] = "request_failed"
        self.assertEqual(assignment_plan_preview(bundle, "ACCESS_SWITCH", "layer2-vlan", "30", ["6"])["targets"][0]["local_definition_review"]["observations"][0]["state"], "unqualified")

    def test_atomic_destination_review_retains_other_local_and_individual_identities(self):
        bundle = self.fixture()
        bundle["library"]["modules"]["dns"] = {"status": "list_parsed", "profiles": {"desired": {"name": "desired"}}}
        entry = bundle["results"]["ACCESS_SWITCH"]
        entry["modules"]["dns"] = {"scope_results": [{"scope": "6", "local_view": {
            "status": "list_parsed", "count_confirmed": True, "profiles": {"other": {"name": "other"}}}}]}
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {"6": {"dns": {"direct": {
            "local": {"status": "identity_observed", "profile": {"name": "direct"}}}}}}}}
        result = assignment_plan_preview(bundle, "ACCESS_SWITCH", "dns", "desired", ["6"])
        local = result["targets"][0]["local_definition_review"]
        self.assertEqual({r["identity"]: r["state"] for r in local["observations"]},
                         {"desired": "count_confirmed_absent", "other": "other_atomic_identity_observed",
                          "direct": "individual_evidence_conflict"})
        self.assertFalse(result["safe_to_apply"])


    def test_conflicting_assignment_rows_retained_as_explicit_review_evidence(self):
        bundle=self.fixture()
        row=next(r for r in bundle["library"]["assignments"]["rows"]
                 if r.get("scope-id")=="6" and r.get("profile-instance")=="30")
        bundle["library"]["assignments"]["rows"].append({**row,"additional-field":"contradiction"})
        report=assignment_plan_preview(bundle,"ACCESS_SWITCH","layer2-vlan","30",["6"])
        self.assertIn(["6","ACCESS_SWITCH","layer2-vlan","30"],report["conflicting_assignment_identities"])
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            html=Workspace(directory).assignments({"snapshot":name,"mode":"plan","persona":"ACCESS_SWITCH","module":"layer2-vlan","identity":"30","scope_ids":"6"})
            self.assertIn("Conflicting assignment records",html)
        self.assertFalse(report["assignment_completeness"])
        self.assertFalse(report["safe_to_apply"])
