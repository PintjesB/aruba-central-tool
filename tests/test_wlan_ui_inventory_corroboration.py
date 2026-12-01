import json
import unittest

from aruba_central.reference_gap_probe import corroborate_wlan_ui_inventory


class WlanUiInventoryTests(unittest.TestCase):
    def setUp(self):
        self.bundle = {"library": {"modules": {"wlan-ssids": {
            "status": "list_parsed", "count_confirmed": False,
            "profiles": {"Private-A": {}, "Private-B": {}}}}}}
        self.row = {"status": "unresolved", "source_module": "policies",
                    "source": "System Default GW Policy", "target_module": "roles",
                    "target": "Private-Old", "persona": "Library", "scope": "",
                    "source_view": "library", "source_scope_kind": "library",
                    "path": ["security-policy", "policy-rule", 0, "condition", "source", "role"],
                    "gateway_lifecycle_evidence": {"role_definition_observations": 0,
                        "wlan_definition_observations": 0, "conflicting_observations": 0,
                        "exact_wlan_role_edges": 0}}

    def test_exact_operator_inventory_does_not_upgrade_api_count_or_graph(self):
        result = corroborate_wlan_ui_inventory(self.bundle, [self.row], ["Private-A", "Private-B"], 2)
        self.assertTrue(result["exact_inventory_match"])
        self.assertFalse(result["api_count_confirmed"])
        self.assertEqual(result["possible_retained_system_policy_observations"], 1)
        self.assertFalse(result["historical_deletion_verified"])
        self.assertFalse(result["safe_to_apply"])
        self.assertNotIn("Private", json.dumps(result))
        self.assertEqual(self.row["status"], "unresolved")

    def test_mismatch_and_positive_or_conflicting_evidence_block_candidate(self):
        result = corroborate_wlan_ui_inventory(self.bundle, [self.row], ["Private-A", "Other"], 2)
        self.assertFalse(result["exact_inventory_match"])
        self.assertEqual(result["possible_retained_system_policy_observations"], 0)
        for key in ("role_definition_observations", "wlan_definition_observations",
                    "conflicting_observations", "exact_wlan_role_edges"):
            row = {**self.row, "gateway_lifecycle_evidence": {**self.row["gateway_lifecycle_evidence"], key: 1}}
            result = corroborate_wlan_ui_inventory(self.bundle, [row], ["Private-A", "Private-B"], 2)
            self.assertEqual(result["possible_retained_system_policy_observations"], 0)

    def test_incomplete_or_duplicate_operator_inventory_rejected(self):
        for names, count in ((["Private-A"], 2), (["Private-A", "Private-A"], 2)):
            with self.assertRaises(ValueError):
                corroborate_wlan_ui_inventory(self.bundle, [self.row], names, count)
