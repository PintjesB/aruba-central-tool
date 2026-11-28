import copy
import json
import unittest
from unittest.mock import Mock, patch
from aruba_central.vlan_live_baseline import read_only_baseline, view_comparison, assignment_comparison, correlated_local_view


class VlanLiveBaselineTests(unittest.TestCase):
    def test_positive_matches_and_unconfirmed_absence_are_separate(self):
        a = {"status": "list_parsed", "count_confirmed": True,
             "profiles": {"10": {"vlan": 10, "name": "PRIVATE"}, "20": {"vlan": 20}}}
        b = {"status": "list_parsed", "profiles": {"10": {"vlan": 10, "name": "PRIVATE"}}}
        counts = view_comparison(a, b, annotated=True)
        self.assertEqual(counts["matching_bodies"], 1)
        self.assertEqual(counts["saved_only_unqualified"], 1)
        self.assertEqual(counts["saved_only_confirmed"], 0)
        self.assertEqual(counts["source_unqualified"], 1)
        self.assertNotIn("PRIVATE", json.dumps(counts))

    def test_independent_baseline_collects_views_without_write_or_identifiers(self):
        global_scope = {"id": "1", "kind": "global"}
        device = {"id": "2", "kind": "device", "metadata": {"serialNumber": "PRIVATE-serial"}}
        scopes = [global_scope, device]
        view = {"status": "list_parsed", "count_confirmed": True,
                "profiles": {"10": {"vlan": 10, "name": "PRIVATE-vlan"}}}
        rows = [{"scope": s["id"], "local_view": view, "effective_view": view} for s in scopes]
        raw_device = {"serialNumber": "PRIVATE-serial", "deviceFunction": "ACCESS_SWITCH", "scopeId": 2}
        bundle = {"region": "PRIVATE-region", "inventory": [{"inventory": raw_device}],
                  "results": {"ACCESS_SWITCH": {"scopes": scopes, "modules": {"layer2-vlan": {"scope_results": rows}}}},
                  "library": {"modules": {"layer2-vlan": view}, "assignments": {"rows": []}}}
        client = Mock(base=bundle["region"])
        with patch("aruba_central.vlan_live_baseline.inventory", return_value=[raw_device]), \
             patch("aruba_central.vlan_live_baseline.discover_shared_scopes", return_value=[global_scope]), \
             patch("aruba_central.vlan_live_baseline.discover_scopes", return_value=(scopes, [])), \
             patch("aruba_central.vlan_live_baseline.read_module_view", return_value=view) as reads, \
             patch("aruba_central.vlan_live_baseline.recover_local_view", return_value=view), \
             patch("aruba_central.vlan_live_baseline.profile_inventory_view", return_value={"status": "response_received", "rows": []}), \
             patch("aruba_central.vlan_live_baseline.collect_scoped_assignments", return_value={"status": "response_received", "rows": [], "scope_read_outcomes": {"response_received": 2}}) as scoped, \
             patch("aruba_central.vlan_live_baseline.probe_operational_vlans", return_value={"status": "response_received",
                    "payload": {"vlans": [{"id": 10}]}}):
            report = read_only_baseline(client, bundle)
            self.assertEqual(report["status"], "read_only_baseline_collected")
            self.assertEqual(report["scope_coverage"]["attempted_scopes"], 2)
            self.assertEqual(report["by_scope_kind"]["device"]["effective"]["matching_bodies"], 1)
            self.assertEqual(report["operational_observations"]["matching_configured_ids"], 1)
            self.assertEqual(reads.call_count, 5)
            self.assertEqual(report["scoped_assignment_observations"]["attempted_scope_selectors"], 2)
            self.assertEqual(report["scoped_assignment_observations"]["outcomes"], {"response_received": 2})
            self.assertFalse(report["scoped_assignment_observations"]["assignment_completeness_verified"])
            self.assertEqual(len(scoped.call_args.args[2]["ACCESS_SWITCH"]), 2)
            self.assertNotIn("PRIVATE", json.dumps(report))
            self.assertFalse(report["safe_to_apply"])
            client.change.assert_not_called()
            report = read_only_baseline(client, bundle, max_scopes=1)
            self.assertEqual(report["scope_coverage"]["not_attempted_budget"], 1)

    def test_empty_correlation_preserves_unverified_committed_count(self):
        empty = {"status": "empty_object", "profiles": {}}
        effective = {"status": "list_parsed", "count_confirmed": True, "profiles": {
            "10": {"vlan": 10, "@": {"aruba-annotation:inherited": True}}}}
        correlated = correlated_local_view(empty, effective)
        counts = view_comparison(correlated, correlated)
        self.assertEqual(counts["matching_empty_observations"], 1)
        self.assertEqual(counts["both_count_confirmed"], 0)
        self.assertEqual(counts["parsed_view_pairs"], 0)
        effective["count_confirmed"] = False
        self.assertEqual(correlated_local_view(empty, effective), empty)
        effective["count_confirmed"] = True
        effective["profiles"]["10"]["@"] = {"aruba-annotation:inherited": False,
                                              "aruba-annotation:object_type": "LOCAL"}
        self.assertEqual(correlated_local_view(empty, effective), empty)
