import unittest
from aruba_central.policy_network_group_review import network_group_evidence
from aruba_central.policy_rule_review import policy_rule_groups
from aruba_central.workspace_views import policy_rule_detail, policy_evidence_count


def policy():
    return {"name": "example", "security-policy": {"type": "SECURITY_POLICY_TYPE_DEFAULT",
            "policy-rule": [{"position": 1, "condition": {"type": "CONDITION_DEFAULT",
                "rule-type": "RULE_ANY", "source": {"type": "ADDRESS_ROLE",
                    "role-options": {"net-group": "outer"}}, "destination": {"type": "ADDRESS_ANY"}},
                "action": {"type": "ACTION_PERMIT"}}]}}


def collection():
    return {"status": "list_parsed", "count_confirmed": True, "profiles": {
        "outer": {"name": "outer", "exclude": "inner", "items": [{"opaque": "private"}],
                  "netdestination-type": "IPV4_ONLY"},
        "inner": {"name": "inner", "invert": True, "items": []}}}


class NetworkGroupEvidenceTests(unittest.TestCase):
    def test_exclusion_chain_preserves_inversion_and_omission(self):
        view = collection()
        ref = network_group_evidence({}, "Library", "", policy(), view)[0]
        self.assertEqual(ref["status"], "chain_observed")
        self.assertEqual([v["identity"] for v in ref["chain"]], ["outer", "inner"])
        self.assertIsNone(ref["chain"][0]["components"]["invert"])
        self.assertFalse(ref["chain"][0]["components"]["invert_returned"])
        self.assertTrue(ref["chain"][1]["components"]["invert"])
        self.assertFalse(ref["match_set_verified"])
        view["profiles"]["inner"]["exclude"] = "outer"
        self.assertEqual(network_group_evidence({}, "Library", "", policy(), view)[0]["status"], "exclusion_cycle")

    def test_no_fallback_and_conflicting_target(self):
        view = collection()
        view["profiles"].pop("inner")
        self.assertEqual(network_group_evidence({}, "Library", "", policy(), view)[0]["status"], "target_not_observed")
        view["count_confirmed"] = False
        self.assertEqual(network_group_evidence({}, "Library", "", policy(), view)[0]["status"], "target_unqualified")
        view = collection()
        bundle = {"keyed_profile_details": {"profiles": {"Library": {"": {"net-groups": {"inner": {
            "library": {"status": "identity_observed", "profile": {"name": "inner", "invert": False}}}}}}}}}
        self.assertEqual(network_group_evidence(bundle, "Library", "", policy(), view)[0]["status"], "individual_evidence_conflict")

    def test_policy_review_filter_and_inspector(self):
        bundle = {"results": {}, "library": {"modules": {"policies": {"status": "list_parsed",
                   "profiles": {"example": policy()}}, "net-groups": collection()}}}
        group = policy_rule_groups(bundle)[0]
        self.assertEqual(policy_evidence_count(group, "network_group:chain_observed"), 1)
        self.assertEqual(policy_evidence_count(group, "network_group:exclusion_cycle"), 0)
        html = policy_rule_detail(group)
        self.assertIn("Referenced network groups", html)
        self.assertIn("outer → inner", html)
        self.assertIn("match semantics remain unverified", html)
