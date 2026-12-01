"""Regression coverage for bounded, anonymous reference qualification."""
import json
import unittest
from unittest.mock import patch, Mock
from aruba_central.reference_gap_probe import selector_plan, qualification


def ap(scope, field, target):
    return {"status": "unresolved", "target_module": "layer2-vlan",
            "source_module": "ap-port-profiles", "source": "private-ap-profile", "source_scope_kind": "device",
            "source_view": "effective", "persona": "CAMPUS_AP", "scope": scope,
            "path": ["switchport", field], "target": target,
            "target_evidence": "target_view_unqualified"}


def library_role():
    return {"status": "unresolved", "source_module": "policies", "source": "private-policy", "target_module": "roles",
            "source_scope_kind": "library", "source_view": "library", "persona": "Library",
            "scope": "Library", "path": ["security-policy", "policy-rule", 1, "condition", "source", "role"],
            "target": "private-role", "target_evidence": "target_collection_incomplete"}


class ReferenceGapProbeTests(unittest.TestCase):
    def test_exact_target_deduplication_does_not_conflate_observations(self):
        rows = [ap("123", "native-vlan", "1"), ap("124", "native-vlan", "1"),
                ap("123", "access-vlan", "1"), ap("123", "access-vlan", "20"),
                library_role(), {**ap("125", "native-vlan", "1"), "status": "observed"}]
        plan = selector_plan(rows)
        self.assertEqual(len(plan["library"]), 3)
        self.assertEqual(len(plan["devices"]), 2)
        self.assertIn(("CAMPUS_AP", "layer2-vlan", "1", "123", 2), plan["devices"])
        self.assertEqual(sum(r["observations"] for r in plan["summary"]), 5)
        report = qualification({}, rows)
        self.assertEqual(report["logical_get_attempts"], 0)
        self.assertEqual(report["remaining_investigation_observations"], 5)
        self.assertEqual(report["grouped_investigations"], 4)
        self.assertEqual(len(report["ap_access_profile_context"]), 2)
        self.assertNotIn("private-ap-profile", json.dumps(report))
        self.assertNotIn("private-policy", json.dumps(report))
        self.assertNotIn("private-role", json.dumps(report))
        self.assertNotIn('"123"', json.dumps(report))
        self.assertFalse(report["safe_to_apply"])

    def test_residual_candidate_counts_are_anonymous_and_reconcile(self):
        named = {**ap("123", "access-vlan", None), "source_module": "roles",
                 "path": ["vlan-parameters", "access-vlan-name"],
                 "role_vlan_name_review": {"configured_name": "private-vlan",
                     "status": "no_observed_candidate", "numeric_access_vlan": "37",
                     "named_vlan_observations": [{"status": "identity_observed", "profile": "private-name"}],
                     "operational_name_observations": [{"status": "identity_observed", "vlan_id": "37"}]}}
        policy = {**library_role(), "default_gateway_role_context": [
            {"persona": "CAMPUS_AP", "scope": "123", "profile": "private-wlan"}]}
        nac = {**library_role(), "source_module": "authz-policies",
               "source_evidence": "nac_enforcement", "status": "conditional_enforcement_candidate",
               "policy_enabled": True, "rule_enabled": False, "enforcement_qualified": True,
               "nac_target_visibility": {"library_status": "observed",
                   "device_states": {"observed": 4, "count_confirmed_absence": 1}}}
        rows = [named, policy, nac, {**named, "status": "observed"}]
        before = json.dumps(rows, sort_keys=True)
        report = qualification({}, rows)
        evidence = report["residual_candidate_evidence"]
        self.assertEqual(sum(evidence["investigation_categories"].values()), 3)
        self.assertEqual(report["remaining_investigation_observations"], 3)
        counts = evidence["role_vlan_candidates"][0]
        self.assertEqual(counts["observations"], 1)
        self.assertEqual(counts["named_vlan_candidate"], 1)
        self.assertEqual(counts["operational_name_candidate"], 1)
        self.assertEqual(counts["numeric_access_vlan_sibling"], 1)
        self.assertEqual(counts["configured_layer2_name_candidate"], 0)
        self.assertEqual(evidence["policy_role_context"]["exact_wlan_role_reference"], 1)
        self.assertEqual(evidence["conditional_nac_context"]["policy_enabled"], 1)
        self.assertEqual(evidence["conditional_nac_context"]["rule_disabled"], 1)
        self.assertEqual(evidence["conditional_nac_context"]["qualified_candidate_attributes"], 1)
        self.assertEqual(evidence["conditional_nac_context"]["library_target_observed"], 1)
        self.assertEqual(evidence["conditional_nac_context"]["target_observed_on_at_least_one_device"], 1)
        self.assertEqual(evidence["conditional_nac_context"]["target_count_confirmed_absent_on_at_least_one_device"], 1)
        self.assertEqual(evidence["conditional_nac_context"]["target_without_device_observations"], 0)
        self.assertEqual(json.dumps(rows, sort_keys=True), before)
        self.assertNotIn("private", json.dumps(report))
        self.assertNotIn('"37"', json.dumps(report))
        self.assertNotIn('"123"', json.dumps(report))
        self.assertFalse(report["safe_to_apply"])

    def test_gateway_only_and_membership_edges_do_not_request_scalar_lookups(self):
        row = {**ap("123", "access-vlan", None), "source_module": "roles",
               "path": ["access-vlan-name"], "role_vlan_name_review": {
                   "status": "no_observed_candidate", "configured_name": "private-vlan"}}
        nested = {**row, "path": ["vlan-parameters", "access-vlan-name"]}
        membership = ap("123", "trunk-vlan-ranges", "20")
        plan = selector_plan([row, nested, membership])
        self.assertEqual(plan["library"], [])
        self.assertEqual(plan["devices"], [])
        self.assertEqual(plan["names"], {"private-vlan"})

    @patch("aruba_central.reference_gap_probe.keyed_profile_contracts", return_value={"layer2-vlan": "vlan", "roles": "name"})
    @patch("aruba_central.reference_gap_probe.target_scope")
    @patch("aruba_central.reference_gap_probe.keyed_profile_read")
    def test_live_exact_scoped_and_library_reads(self, read, scope, contracts):
        client = Mock(base="region")
        bundle = {"region": "region", "results": {}}
        scope.return_value = ({}, "same-device")
        discover = Mock(return_value={})
        def perform(reader, module, key, target, params, profile):
            reader.get("/test")
            return {"status": "identity_observed", "profile": {"private": "do-not-export"}}
        read.side_effect = perform
        report = qualification(bundle, [ap("123", "native-vlan", "1"),
                                        ap("124", "access-vlan", "1"), library_role()],
                               client, discover=discover)
        self.assertEqual(report["logical_get_attempts"], 3)
        self.assertEqual(read.call_count, 3)
        self.assertEqual(read.call_args_list[-1].args[4], {"view-type": "LOCAL", "scope-id": "123",
                         "device-function": "CAMPUS_AP", "effective": "true", "detailed": "true"})
        self.assertNotIn("do-not-export", json.dumps(report))
        self.assertNotIn("private-role", json.dumps(report))
        self.assertFalse(report["complete"])
        scope.side_effect = [({}, "old"), ({}, "new")]
        read.reset_mock()
        report = qualification(bundle, [ap("123", "native-vlan", "1")], client, discover=discover)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(report["device_reads"][0]["outcome"], "scope_unqualified")


    @patch("aruba_central.reference_gap_probe.keyed_profile_contracts", return_value={"layer2-vlan": "vlan"})
    @patch("aruba_central.reference_gap_probe.target_scope", return_value=({}, "same"))
    @patch("aruba_central.reference_gap_probe.keyed_profile_read", return_value={
        "status": "schema_unresolved", "raw": {}})
    @patch("aruba_central.reference_gap_probe.read_module_view")
    def test_empty_keyed_response_uses_one_collection_per_exact_context(self, collection, read, scope, contracts):
        collection.return_value = {"status": "list_parsed", "count_confirmed": False,
                                   "profiles": {"1": {"vlan": "1"}},
                                   "raw": {"vlans": [{"vlan": "1"}]}}
        client = Mock(base="region")
        bundle = {"region": "region", "results": {}}
        rows = [ap("123", "native-vlan", "1"), ap("123", "access-vlan", "20")]
        report = qualification(bundle, rows, client, discover=Mock(return_value={}))
        self.assertEqual(collection.call_count, 2)
        self.assertEqual(len(report["selector_evidence"]), 4)
        self.assertEqual(len(report["collection_fallbacks"]), 2)
        for evidence in report["selector_evidence"]:
            self.assertEqual(evidence["response_shape"], "empty_object")
            self.assertEqual(evidence["collection_outcome"],
                             "identity_observed" if evidence["is_vlan_1"] else "collection_unqualified")
        self.assertNotIn('"123"', json.dumps(report))
        self.assertNotIn('"20"', json.dumps(report))
        self.assertFalse(report["safe_to_apply"])


    def test_exact_conditional_role_target_counts_do_not_hide_runtime_or_conflicts(self):
        from aruba_central.dependency_evidence import qualified_conditional_role_target
        row = {**library_role(), "source_module":"authz-policies",
               "source_evidence":"nac_enforcement", "status":"conditional_enforcement_candidate",
               "attribute_status":"explicit_role_attribute", "nac_source_attributes_qualified":True,
               "enforcement_qualified":False, "nac_default_profile_state":"omitted",
               "nac_target_visibility":{"library_status":"observed",
                   "device_states":{"observed":1,"count_confirmed_absence":2}}}
        self.assertTrue(qualified_conditional_role_target(row))
        report=qualification({},[row])
        self.assertEqual(report["remaining_investigation_observations"],1)
        self.assertEqual(report["qualified_conditional_role_targets"],1)
        self.assertEqual(report["remaining_reference_investigations_excluding_qualified_conditional_targets"],0)
        self.assertEqual(report["conditional_runtime_investigation_observations"],1)
        self.assertFalse(report["safe_to_apply"])
        for change in ({"attribute_status":"exact_role_name_candidate_not_attribute_semantics"},
                       {"target":None},{"nac_source_attributes_qualified":False},
                       {"nac_target_visibility":{"library_status":"unverified"}},
                       {"nac_target_visibility":{"library_status":"observed","device_states":{"individual_evidence_conflict":1}}},
                       {"source_body_conflict":True}):
            self.assertFalse(qualified_conditional_role_target({**row,**change}))
