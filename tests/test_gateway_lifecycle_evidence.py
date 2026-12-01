import unittest

from aruba_central.dependency_evidence import (
    gateway_lifecycle_candidate, qualify_reference_edges, reference_review,
)


class GatewayLifecycleTests(unittest.TestCase):
    def qualify(self, *, wlan=None, role=None, count=True):
        target = "Former-WLAN"
        def view(profiles):
            return {"status": "list_parsed", "count_confirmed": count, "profiles": profiles}
        bundle = {"results": {}, "library": {"modules": {
            "roles": view(role or {}), "wlan-ssids": view(wlan or {}),
            "policies": view({"System Default GW Policy": {}})}}}
        row = {"status": "unresolved", "source_module": "policies",
               "source": "System Default GW Policy", "target_module": "roles",
               "target": target, "persona": "Library", "scope": "",
               "source_view": "library", "source_scope_kind": "library",
               "path": ["security-policy", "policy-rule", 0, "condition", "source", "role"]}
        return qualify_reference_edges(bundle, [row], {})[0]

    def test_candidate_remains_unresolved_and_unsafe(self):
        row = self.qualify()
        self.assertTrue(gateway_lifecycle_candidate(row))
        self.assertEqual(row["status"], "unresolved")
        self.assertEqual(reference_review(row)[0], "Possible retained system gateway policy role")
        self.assertFalse(reference_review(row)[1])
        self.assertEqual(row["gateway_lifecycle_evidence"]["library_wlan_state"], "count_confirmed_absence")

    def test_positive_definitions_and_unknown_coverage_prevent_classification(self):
        self.assertFalse(gateway_lifecycle_candidate(self.qualify(wlan={"Former-WLAN": {"name": "Former-WLAN"}})))
        self.assertFalse(gateway_lifecycle_candidate(self.qualify(role={"Former-WLAN": {"name": "Former-WLAN"}})))
        self.assertFalse(gateway_lifecycle_candidate(self.qualify(count=False)))
        row = self.qualify()
        self.assertFalse(gateway_lifecycle_candidate({**row, "target_individual_status": "identity_observed"}))
        self.assertFalse(gateway_lifecycle_candidate({**row, "source_body_conflict": True}))
