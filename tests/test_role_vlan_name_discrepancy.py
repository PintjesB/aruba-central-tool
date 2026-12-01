import unittest

from aruba_central.dependency_evidence import (
    qualify_reference_edges, reference_review, wired_vlan_name_discrepancy,
)


class RoleVlanDiscrepancyTests(unittest.TestCase):
    def test_exact_numeric_target_name_is_compared_without_promoting_edge(self):
        def view(profiles):
            return {"status": "list_parsed", "count_confirmed": True, "profiles": profiles}

        role = {"vlan-parameters": {"access-vlan-name": "Old-name", "wired-access-vlan-id": 37}}
        roles = view({"Test-role": role})
        vlans = view({"37": {"vlan": 37, "name": "New-name"}})
        bundle = {"results": {}, "library": {"modules": {"roles": roles, "layer2-vlan": vlans}}}
        ref = {"persona": "Library", "scope": "", "source_module": "roles",
               "source": "Test-role", "source_view": "library", "source_scope_kind": "library",
               "target_module": "layer2-vlan", "target": None,
               "path": ["vlan-parameters", "access-vlan-name"], "status": "unresolved"}
        result = qualify_reference_edges(bundle, [ref], {})[0]
        self.assertTrue(wired_vlan_name_discrepancy(result))
        self.assertEqual(result["status"], "unresolved")
        self.assertIsNone(result["target"])
        self.assertEqual(result["role_vlan_name_review"]["wired_numeric_target_name"], "New-name")
        category, qualified, _ = reference_review(result)
        self.assertEqual(category, "Role VLAN name differs from verified wired VLAN ID")
        self.assertFalse(qualified)

    def test_conflicts_and_positive_name_candidates_remain_separate(self):
        row = {"status": "unresolved", "source_module": "roles", "target_module": "layer2-vlan",
               "target": None, "path": ["vlan-parameters", "access-vlan-name"],
               "role_vlan_name_review": {"status": "no_observed_candidate",
                   "wired_numeric_target_state": "different_configured_name"}}
        self.assertTrue(wired_vlan_name_discrepancy(row))
        self.assertFalse(wired_vlan_name_discrepancy({**row, "collection_conflict": True}))
        for update in ({"status": "single_candidate_id"},
                       {"wired_numeric_target_state": "same_configured_name"},
                       {"operational_name_observations": [{"status": "identity_observed"}]},
                       {"named_vlan_observations": [{"status": "identity_observed"}]}):
            self.assertFalse(wired_vlan_name_discrepancy(
                {**row, "role_vlan_name_review": {**row["role_vlan_name_review"], **update}}))
