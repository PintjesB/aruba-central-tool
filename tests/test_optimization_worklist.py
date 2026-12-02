import json
import tempfile
import unittest
from pathlib import Path

from aruba_central.config_app import Workspace
from aruba_central.consolidation import profile_recommendations
from aruba_central.optimization_worklist import optimization_worklist, engineering_group_id
from test_consolidation import fixture


class OptimizationWorklistTests(unittest.TestCase):
    def test_worklist_preserves_exact_finding_identity_and_explicit_units(self):
        bundle = fixture()
        findings = profile_recommendations(bundle)
        port_group = {"persona": "ACCESS_SWITCH", "ports": [{"scope": "3", "port": "1/1/1"}, {"scope": "4", "port": "1/1/2"}]}
        duplicate_group = {"module": "dns", "identities": ["A", "B"], "usage": {
            "A": {"shared_devices": [{"persona": "ACCESS_SWITCH", "scope": "3"}], "unknown_devices": []},
            "B": {"shared_devices": [{"persona": "ACCESS_SWITCH", "scope": "3"}], "unknown_devices": []}}}
        rows = optimization_worklist(bundle, findings, {"port_groups": [port_group], "library_duplicates": [duplicate_group]})
        by_category = {row["category"]: row for row in rows}
        self.assertEqual(by_category["remove_override"]["next_step"], "Evidence blocks preview")
        self.assertEqual(by_category["promote_local"]["instances"], 2)
        self.assertEqual(by_category["ports"]["known"], 2)
        self.assertIsNone(by_category["ports"]["unknown"])
        self.assertEqual(by_category["duplicates"]["known"], 1)
        self.assertEqual(by_category["duplicates"]["unit"], "Library names")
        self.assertEqual(by_category["ports"]["params"]["group"], engineering_group_id("ports", port_group))
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            html = workspace.assessment({"snapshot": name})
            self.assertIn('id="optimization-worklist"', html)
            self.assertNotIn("Prioritized optimization worklist", html)
            self.assertIn("Review finding", html)
            reviewed = workspace.reviewed_snapshot(name)
            finding = next(f for f in profile_recommendations(reviewed) if f["action"] == "promote_local")
            advisor = workspace.advisor({"snapshot": name, "group": finding["id"], "finding": "promote_local"})
            self.assertEqual(advisor.count('data-action="promote_local"'), 1)
            self.assertNotIn('data-action="remove_override"', advisor)


    def test_reduction_scenarios_are_conditional_and_exclude_ports(self):
        from aruba_central.optimization_worklist import reduction_scenario
        def estimate(category, instances=4, next_step="Inspect change preview"):
            return reduction_scenario({"category": category, "instances": instances, "next_step": next_step})
        self.assertEqual(estimate("remove_override")["count"], 4)
        self.assertIsNone(estimate("remove_override", next_step="Evidence blocks preview")["count"])
        self.assertEqual(estimate("promote_local")["count"], 3)
        self.assertEqual(estimate("reuse_library")["count"], 4)
        for category in ("promote_local", "reuse_library"):
            blocked = estimate(category, next_step="Evidence blocks preview")
            self.assertIsNone(blocked["count"])
            self.assertIn("blocked", blocked["reason"])
        self.assertEqual(estimate("duplicates")["count"], 3)
        self.assertEqual(estimate("duplicates")["unit"], "Library names")
        self.assertIsNone(estimate("ports")["count"])


class PreviewBlockerGuidanceTests(unittest.TestCase):
    def test_blocker_reasons_are_specific_and_do_not_override_eligibility(self):
        from aruba_central.optimization_worklist import preview_blocker_reasons
        self.assertEqual(preview_blocker_reasons({"preview_selectable":True,"individual_conflicts":[1]}),[])
        self.assertEqual(preview_blocker_reasons({"preview_selectable":False,"action":"remove_override","fallbacks":[{"status":"different_fallback"},{"status":"candidate_unverified"}]}),
                         ["different_fallback","unqualified_fallback"])
        self.assertEqual(preview_blocker_reasons({"preview_selectable":False,"action":"promote_local","protected_svi_review":{"observed":True},"individual_conflicts":[{}],"blocked_destinations":[{}]}),
                         ["protected_routing","contradictory_reads","destination_conflict"])
        self.assertEqual(preview_blocker_reasons({"preview_selectable":False}),["other_evidence"])


    def test_partial_destination_exclusions_are_visible_without_changing_eligibility(self):
        from aruba_central.optimization_worklist import promotion_destination_guidance
        finding = {"action": "promote_local", "preview_selectable": True,
                   "placement_options": [{"scope": "7"}],
                   "blocked_destinations": [
                       {"destination": "library", "individual_conflicts": [{}]},
                       {"destination": "3", "existing_definition_conflicts": [{}]},
                       {"destination": "4", "ambiguous_collection": True}]}
        result = promotion_destination_guidance(finding)
        self.assertEqual(result["blocked_scopes"], 2)
        self.assertTrue(result["library_blocked"])
        self.assertEqual(result["remaining_scope_options"], 1)
        self.assertTrue(result["contradictory_reads"])
        self.assertTrue(result["different_definitions"])
        self.assertTrue(result["ambiguous_collections"])
        self.assertTrue(finding["preview_selectable"])
        self.assertIsNone(promotion_destination_guidance({"action": "promote_local"}))
