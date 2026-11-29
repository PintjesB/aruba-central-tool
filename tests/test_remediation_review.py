import copy
import unittest
from unittest.mock import patch

from aruba_central.remediation_review import verify_override, verify_library_migration, comparable
from test_configuration_history import snapshot


class RemediationTests(unittest.TestCase):
    def captures(self):
        before, after = snapshot(), snapshot()
        before["captured_at"] = "2026-01-01T12:00:00+00:00"
        after["captured_at"] = "2026-01-02T12:00:00+00:00"
        return before, after

    def test_override_requires_newer_capture_and_confirmed_absence(self):
        before, after = self.captures()
        candidate = {"id": "candidate", "persona": "ACCESS_SWITCH", "module": "layer2-vlan",
                     "identity": "20", "sources": [{"scope": "4", "name": "Target", "kind": "device"}]}
        target = after["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]
        target["local_view"] = {"status": "list_parsed", "count_confirmed": True, "profiles": {}}
        target["effective_view"]["profiles"]["20"]["@"] = {"aruba-annotation:inherited": True}
        with patch("aruba_central.remediation_review.override_candidates", return_value=[candidate]):
            result = verify_override(before, after, "candidate", confirmed=True)
            self.assertEqual(result["rows"][0]["status"], "observed_goal_met")
            self.assertFalse(result["safe_to_apply"])
            self.assertEqual(result["rows"][0]["rollback_review"]["saved_body"]["name"], "Office")
            target["local_view"]["count_confirmed"] = False
            self.assertEqual(verify_override(before, after, "candidate", confirmed=True)["rows"][0]["status"], "verification_required")
            target["local_view"]["count_confirmed"] = True
            target["effective_view"]["profiles"]["20"]["name"] = "Different"
            self.assertEqual(verify_override(before, after, "candidate", confirmed=True)["rows"][0]["status"], "effective_configuration_changed")
            with self.assertRaises(ValueError):
                verify_override(after, before, "candidate", confirmed=True)

    def test_duplicate_migration_preserves_observed_remaining_references(self):
        before, after = self.captures()
        persona, module = "ACCESS_SWITCH", "sw-port-profiles"
        def view(profiles):
            return {"status": "list_parsed", "count_confirmed": True, "profiles": profiles}
        keep, old = {"profile-name": "keep", "enable": True}, {"profile-name": "old", "enable": True}
        for bundle, profiles in ((before, {"old": old, "keep": keep}), (after, {"keep": keep})):
            bundle["library"]["modules"][module] = view(profiles)
            bundle["results"][persona]["modules"][module] = {"scope_results": [
                {"scope": "4", "effective_view": view(profiles)}]}
        common = {"assignments": [], "references": [], "different_devices": [], "unknown_devices": []}
        group = {"module": module, "identities": ["keep", "old"], "usage": {
            "keep": dict(common), "old": {**common, "matching_other_devices": [{"persona": persona, "scope": "4", "name": "Target"}]}}}
        after["library"]["assignments"] = {"rows": [{"profile-type": module, "profile-instance": "old"}]}
        with patch("aruba_central.remediation_review.duplicate_candidates", return_value=[group]), patch("aruba_central.remediation_review.advanced_analysis", return_value={"references": [{"target_module": module, "target": "old"}]}):
            report = verify_library_migration(before, after, module, "keep", confirmed=True)
        self.assertEqual(report["rows"][0]["status"], "observed_profiles_match_goal")
        self.assertEqual(len(report["remaining_references"]), 1)
        self.assertEqual(len(report["remaining_assignments"]), 1)
        self.assertEqual(report["rollback_review"]["prior_library"]["old"]["body"], old)
        self.assertEqual(report["library_cleanup"][0]["status"], "observed_library_removal")
        self.assertEqual(report["assignment_capture_status"], "not_collected")
        self.assertFalse(report["complete"])
        with patch("aruba_central.remediation_review.duplicate_candidates", return_value=[group]), patch("aruba_central.remediation_review.advanced_analysis", return_value={"references": []}):
            after["library"]["modules"][module]["count_confirmed"] = False
            self.assertEqual(verify_library_migration(before, after, module, "keep", confirmed=True)["library_cleanup"][0]["status"],
                             "library_removal_unverified")
            after["library"]["modules"][module]["profiles"]["old"] = old
            self.assertEqual(verify_library_migration(before, after, module, "keep", confirmed=True)["library_cleanup"][0]["status"],
                             "old_definition_still_present")

    def test_page_renders_timestamp_guard_and_candidates(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        before, after = self.captures()
        with tempfile.TemporaryDirectory() as directory:
            for name, data in (("before", before), ("after", after)):
                (Path(directory) / ("config-audit-" + name + ".json")).write_text(json.dumps(data))
            html = Workspace(directory).remediation({"snapshot": "config-audit-after.json",
                                                     "previous": "config-audit-before.json", "confirmed": "yes"})
            self.assertIn("Prior opportunity", html)
            self.assertIn("Verify observed outcome", html)


    def test_promotion_verifies_source_removal_destination_and_outside_recipient(self):
        from aruba_central.promotion_verification import verify_promotion
        before, after = self.captures()
        persona, module = "ACCESS_SWITCH", "layer2-vlan"
        candidate = {"id": "promote", "persona": persona, "module": module, "identity": "20",
                     "local": {"vlan": 20, "name": "Office"},
                     "sources": [{"scope": "3", "name": "Reference", "kind": "device"},
                                 {"scope": "4", "name": "Target", "kind": "device"}],
                     "placement_options": [{"scope": "1", "kind": "global"}]}
        for row in after["results"][persona]["modules"][module]["scope_results"]:
            if row["scope"] in ("3", "4"):
                row["local_view"] = {"status": "list_parsed", "count_confirmed": True, "profiles": {}}
        before["results"][persona]["modules"][module]["scope_results"].append({
            "scope": "5", "effective_view": {"status": "list_parsed", "count_confirmed": True, "profiles": {}}})
        after["results"][persona]["modules"][module]["scope_results"].append({
            "scope": "5", "effective_view": {"status": "list_parsed", "count_confirmed": True,
                                            "profiles": {"20": candidate["local"]}}})
        after["library"]["assignments"] = {"status": "response_received", "rows": [
            {"profile-type": module, "profile-instance": "20", "device-function": persona, "scope-id": sid}
            for sid in ("3", "4")]}
        with patch("aruba_central.promotion_verification.promotion_candidates", return_value=[candidate]):
            for destination in ("library", "1"):
                report = verify_promotion(before, after, "promote", destination, confirmed=True)
                self.assertTrue(report["destination_and_assignments_observed"])
                self.assertEqual({r["status"] for r in report["source_rows"]}, {"observed_local_removal"})
                self.assertEqual({r["scope"]: r["status"] for r in report["rows"]},
                    {"3": "observed_intended_effective_match", "4": "observed_intended_effective_match",
                     "5": "outside_effective_changed"})
                self.assertFalse(report["safe_to_apply"])
                self.assertFalse(report["complete"])
            after["library"]["assignments"]["rows"].pop()
            self.assertFalse(verify_promotion(before, after, "promote", "library", confirmed=True)["destination_and_assignments_observed"])
            after["results"][persona]["modules"][module]["scope_results"][1]["local_view"]["count_confirmed"] = False
            self.assertEqual(verify_promotion(before, after, "promote", "library", confirmed=True)["source_rows"][0]["status"],
                             "source_removal_unverified")
            with self.assertRaises(ValueError):
                verify_promotion(before, after, "promote", "unknown", confirmed=True)


    def test_real_library_reuse_candidate_is_verified_without_mocking_recommendations(self):
        from aruba_central.promotion_verification import promotion_candidates, verify_promotion
        from aruba_central.central_tool import refresh_configuration_review
        before, after = self.captures()
        persona, module, identity = "ACCESS_SWITCH", "layer2-vlan", "20"
        for bundle in (before, after):
            data = bundle["results"][persona]["modules"][module]["scope_results"]
            # Different global definition prevents the Global-match removal path.
            data[0]["local_view"]["profiles"][identity]["name"] = "Global different"
            data[0]["effective_view"]["profiles"][identity]["name"] = "Global different"
            refresh_configuration_review(bundle)
        prior = next(f for f in promotion_candidates(before)
                     if f["action"] == "reuse_library" and f["identity"] == identity)
        for row in after["results"][persona]["modules"][module]["scope_results"]:
            if row["scope"] in {source["scope"] for source in prior["sources"]}:
                row["local_view"] = {"status": "list_parsed", "count_confirmed": True, "profiles": {}}
                row["effective_view"]["profiles"][identity]["@"] = {"aruba-annotation:object_type": "SHARED"}
        after["library"]["assignments"] = {"status": "response_received", "rows": [
            {"profile-type": module, "profile-instance": identity, "device-function": persona, "scope-id": r["scope"]}
            for r in prior["sources"]]}
        report = verify_promotion(before, after, prior["id"], "library", confirmed=True)
        self.assertEqual(report["workflow"], "library_reuse")
        self.assertTrue(report["destination_and_assignments_observed"])
        self.assertTrue(all(r["status"] == "observed_local_removal" for r in report["source_rows"]))
        self.assertFalse(report["safe_to_apply"])
        self.assertFalse(report["complete"])
        with self.assertRaises(ValueError):
            verify_promotion(before, after, prior["id"], "1", confirmed=True)
        after["library"]["modules"][module]["profiles"][identity]["name"] = "Changed"
        self.assertFalse(verify_promotion(before, after, prior["id"], "library", confirmed=True)["destination_and_assignments_observed"])


    def test_partial_and_duplicate_cleanup_observations_never_qualify_removal(self):
        from aruba_central.remediation_review import captured_observation
        before, after = self.captures()
        persona, module = "ACCESS_SWITCH", "layer2-vlan"
        candidate = {"id":"candidate","persona":persona,"module":module,"identity":"20",
                     "sources":[{"scope":"4","kind":"device","name":"Target"}]}
        rows = after["results"][persona]["modules"][module]["scope_results"]
        target = rows[-1]
        target["local_view"] = {"status":"list_parsed","count_confirmed":True,"pagination_status":"request_failed","profiles":{}}
        target["effective_view"]["profiles"]["20"]["@"] = {"aruba-annotation:inherited":True}
        with patch("aruba_central.remediation_review.override_candidates",return_value=[candidate]):
            self.assertEqual(verify_override(before,after,"candidate",confirmed=True)["rows"][0]["status"],"verification_required")
            target["local_view"].pop("pagination_status")
            rows.append(copy.deepcopy(target))
            report = verify_override(before,after,"candidate",confirmed=True)
            self.assertEqual(report["rows"][0]["status"],"verification_required")
            self.assertEqual(report["rows"][0]["after_local"]["state"],"ambiguous_collection")
            after["keyed_profile_details"]={"profiles":{persona:{"4":{module:{"20":{"local":{
                "status":"identity_observed","profile":{"vlan":20,"name":"Office"}}}}}}}}
            evidence = captured_observation(after,persona,module,"4","local","20")
            self.assertEqual(evidence["state"],"individual_only")
            self.assertEqual(evidence["collection_state"],"ambiguous_collection")
            self.assertEqual(verify_override(before,after,"candidate",confirmed=True)["rows"][0]["status"],"verification_required")
