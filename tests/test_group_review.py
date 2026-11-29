import copy
import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.group_review import group_inventory, rename_review, group_move_review
from test_consolidation import fixture


def group_fixture():
    bundle = fixture()
    entry = bundle["results"]["ACCESS_SWITCH"]
    entry["scopes"] += [{"id": "6", "kind": "group", "name": "Source", "metadata": {"id": 60}},
                        {"id": "7", "kind": "group", "name": "Destination", "metadata": {"id": 70}}]
    for device, group in (("3", 60), ("4", 70)):
        next(s for s in entry["scopes"] if s["id"] == device)["metadata"] = {"deviceGroupId": group}
    module = entry["modules"]["layer2-vlan"]
    for group, profiles in (("6", {"10": {"vlan": 10, "name": "Old"}, "20": {"vlan": 20}}),
                            ("7", {"10": {"vlan": 10, "name": "New"}, "30": {"vlan": 30}})):
        row = copy.deepcopy(module["scope_results"][0])
        row.update(scope=group, scope_kind="group",
                   local_view={"status": "list_parsed", "profiles": profiles, "count_confirmed": True},
                   effective_view={"status": "list_parsed", "profiles": profiles, "count_confirmed": True})
        module["scope_results"].append(row)
    bundle["library"]["assignments"]["rows"] += [
        {"scope-id": 6, "device-function": "ACCESS_SWITCH", "profile-type": "roles", "profile-instance": "source-role"},
        {"scope-id": 7, "device-function": "ACCESS_SWITCH", "profile-type": "roles", "profile-instance": "target-role"},
        {"scope-id": 7, "device-function": "CAMPUS_AP", "profile-type": "roles", "profile-instance": "other-function"}]
    return bundle


class GroupReviewTests(unittest.TestCase):
    def test_membership_uses_exact_ids_and_keeps_unknown(self):
        bundle = group_fixture()
        result = group_inventory(bundle, "ACCESS_SWITCH")
        self.assertEqual(result["members"], {"6": ["3"], "7": ["4"]})
        self.assertEqual(result["unknown"], ["5"])
        self.assertFalse(result["safe_to_apply"])
        self.assertEqual(group_move_review(bundle, "ACCESS_SWITCH", "5", "7")["status"], "source_unresolved")
        self.assertEqual(group_move_review(bundle, "ACCESS_SWITCH", "4", "7")["status"], "same_group")
        with self.assertRaises(ValueError):
            group_move_review(bundle, "ACCESS_SWITCH", "3", "2")

    def test_compare_count_qualified_absence_and_assignments_without_simulation(self):
        bundle = group_fixture()
        original = copy.deepcopy(bundle)
        result = group_move_review(bundle, "ACCESS_SWITCH", "3", "7")
        row = next(r for r in result["modules"] if r["module"] == "layer2-vlan" and r["view"] == "effective")
        self.assertEqual(row["counts"], {"different": 1, "source_only": 1, "target_only": 1})
        self.assertTrue(row["count_confirmed"])
        self.assertEqual({r["identity"]: r["state"] for r in result["assignments"]},
                         {"source-role": "source_observed_only", "target-role": "target_observed_only"})
        self.assertFalse(result["assignment_completeness"])
        self.assertFalse(result["effective_behavior_verified"])
        self.assertFalse(result["safe_to_apply"])
        self.assertEqual(bundle, original)
        target = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]
        target["effective_view"]["count_confirmed"] = False
        result = group_move_review(bundle, "ACCESS_SWITCH", "3", "7")
        row = next(r for r in result["modules"] if r["module"] == "layer2-vlan" and r["view"] == "effective")
        self.assertEqual(row["counts"], {"different": 1, "unqualified": 1, "target_only": 1})
        self.assertFalse(row["count_confirmed"])

    def test_rename_collision_is_observed_only(self):
        bundle = group_fixture()
        self.assertEqual(rename_review(bundle, "ACCESS_SWITCH", "6", "destination")["conflicts"], [("7", "Destination")])
        result = rename_review(bundle, "ACCESS_SWITCH", "6", "New group")
        self.assertFalse(result["conflicts"])
        self.assertFalse(result["name_availability_verified"])
        self.assertFalse(result["safe_to_apply"])
        with self.assertRaises(ValueError):
            rename_review(bundle, "ACCESS_SWITCH", "6", " ")

    def test_workbench_links_group_and_exact_comparison(self):
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(group_fixture()))
            workspace = Workspace(directory)
            self.assertIn("Review device groups", workspace.scopes({"snapshot": name}))
            query = {"snapshot": name, "mode": "groups", "persona": "ACCESS_SWITCH",
                     "group": "7", "device": "3", "proposed_name": "Source",
                     "group_module": "layer2-vlan", "group_view": "effective"}
            html = workspace.scopes(query)
            self.assertIn("Membership change review", html)
            self.assertIn("Observed case-insensitive name collision", html)
            self.assertIn("Compare source, target and device", html)
            self.assertIn("scope1=6", html)
            self.assertIn("scope2=7", html)
            self.assertIn("scope3=3", html)
            self.assertIn("Assignment coverage is incomplete", html)


    def test_group_move_retains_conflicting_and_individual_only_profiles(self):
        bundle = group_fixture()
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {
            "6": {"layer2-vlan": {"10": {"effective": {"status": "identity_observed",
                                                        "profile": {"vlan": 10, "name": "Conflict"}}}}},
            "7": {"layer2-vlan": {"999": {"effective": {"status": "identity_observed",
                                                        "profile": {"vlan": 999}}}}}}}}
        result = group_move_review(bundle, "ACCESS_SWITCH", "3", "7")
        row = next(r for r in result["modules"] if r["module"] == "layer2-vlan" and r["view"] == "effective")
        records = {r["identity"]: r for r in row["identities"]}
        self.assertEqual(records["10"]["state"], "individual_evidence_conflict")
        self.assertEqual(records["10"]["conflicting_scopes"], ["6"])
        self.assertEqual(records["999"]["state"], "individual_evidence_conflict")
        self.assertEqual(records["999"]["individual_only_scopes"], ["7"])
        self.assertEqual(row["counts"]["individual_evidence_conflict"], 2)
        target = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]
        target["effective_view"]["count_confirmed"] = False
        result = group_move_review(bundle, "ACCESS_SWITCH", "3", "7")
        row = next(r for r in result["modules"] if r["module"] == "layer2-vlan" and r["view"] == "effective")
        self.assertEqual(next(r for r in row["identities"] if r["identity"] == "999")["state"], "unqualified")


    def test_group_comparison_keeps_device_context_separate_from_group_changes(self):
        bundle = group_fixture()
        result = group_move_review(bundle, "ACCESS_SWITCH", "3", "7")
        row = next(r for r in result["modules"] if r["module"] == "layer2-vlan" and r["view"] == "effective")
        identity = next(r for r in row["identities"] if r["identity"] == "10")
        self.assertEqual(identity["device_context"]["local"]["state"], "observed")
        self.assertEqual(identity["device_context"]["effective"]["collection_body"]["name"], "Shared")
        self.assertEqual(identity["device_group_comparison"], {"source_group": "different_body", "destination_group": "different_body"})
        self.assertEqual(row["device_local_evidence_counts"]["observed"], 3)
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {"3": {"layer2-vlan": {"10": {
            "effective": {"status": "identity_observed", "profile": {"vlan": 10, "name": "Conflicting"}}}}}}}}
        result = group_move_review(bundle, "ACCESS_SWITCH", "3", "7")
        row = next(r for r in result["modules"] if r["module"] == "layer2-vlan" and r["view"] == "effective")
        identity = next(r for r in row["identities"] if r["identity"] == "10")
        self.assertEqual(identity["state"], "different")
        self.assertEqual(identity["device_context"]["effective"]["state"], "individual_conflict")
        self.assertEqual(identity["device_group_comparison"]["destination_group"], "unqualified")
        self.assertFalse(result["safe_to_apply"])


    def test_ambiguous_group_cannot_be_selected_for_movement_or_rename(self):
        bundle=group_fixture()
        scopes=bundle["results"]["ACCESS_SWITCH"]["scopes"]
        scopes.append({"id":"7","kind":"group","name":"Other","metadata":{"id":71}})
        self.assertNotIn("7",group_inventory(bundle,"ACCESS_SWITCH")["groups"])
        with self.assertRaises(ValueError):
            group_move_review(bundle,"ACCESS_SWITCH","3","7")
