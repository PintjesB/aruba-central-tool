import unittest
from aruba_central.role_acl_review import literal_destination, acl_prefix_review
from aruba_central.policy_rule_review import rule_review
from aruba_central.advanced_review import explicit_references


def rule(position, destination, action="PERMIT", role="Guest", vrf="default", **fields):
    return {"position": position, "src-role": role, "vrf": vrf, "action": action,
            "destination": destination, **fields}


class RoleACLTests(unittest.TestCase):
    def test_ipv4_literal_host_network_and_role_context(self):
        net = {"address-type": "ADDRESS_NETWORK", "ipv4-subnet-address": "10.0.0.0", "ipv4-prefix": "24"}
        host = {"address-type": "ADDRESS_HOST", "ipv4-address": "10.0.0.5"}
        body = {"acl-type": "ACL_IPV4", "rules": [
            rule(30, host, action="DENY", count=True),
            rule(10, net, count=False),
            rule(40, host, role="Staff"),
            rule(50, host, vrf="other")]}
        result = rule_review("role-acls", body)
        self.assertTrue(result["order_verified"])
        self.assertEqual(result["unsupported_rules"], 0)
        self.assertEqual(len(result["findings"]), 1)
        finding = result["findings"][0]
        self.assertEqual(finding["status"], "acl_prefix_overlap_different_action")
        self.assertEqual(finding["coverage"], "earlier_contains_later")
        self.assertEqual(finding["counter_setting"], "different")
        self.assertFalse(result["safe_to_apply"])

    def test_ipv6_reverse_containment(self):
        host = {"address-type": "ADDRESS_HOST", "ipv6-address": "2001:db8::1"}
        net = {"address-type": "ADDRESS_NETWORK", "ipv6-subnet-address": "2001:db8::", "ipv6-prefix": "64"}
        result = acl_prefix_review({"acl-type": "ACL_IPV6", "rules": [rule(1, host), rule(2, net)]})
        self.assertEqual(result["findings"][0]["coverage"], "later_contains_earlier")
        self.assertEqual(result["findings"][0]["counter_setting"], "unverified")

    def test_unknown_or_inconsistent_predicates_not_interpreted(self):
        host = {"address-type": "ADDRESS_HOST", "ipv4-address": "10.0.0.1"}
        self.assertIsNone(literal_destination({**host, "ipv6-address": "::1"}, 4))
        self.assertIsNone(literal_destination({"address-type": "ADDRESS_NETWORK", "ipv4-subnet-address": "10.0.0.1", "ipv4-prefix": "24"}, 4))
        self.assertIsNone(literal_destination(host, 6))
        result = acl_prefix_review({"acl-type": "ACL_IPV4", "rules": [rule(1, host, vrf=""), rule(2, host, service="tcp")]})
        self.assertEqual(result["unsupported_rules"], 2)
        self.assertFalse(result["findings"])
        result = acl_prefix_review({"acl-type": "ACL_IPV4", "rules": [rule(1, host), rule(1, host)]})
        self.assertFalse(result["order_verified"])
        self.assertFalse(result["findings"])

    def test_role_dependency_paths(self):
        refs = list(explicit_references({"rules": [{"src-role": "Guest"}]}, module="role-acls"))
        self.assertIn(("roles", "Guest", ("rules", 0, "src-role")), refs)
        self.assertEqual(list(explicit_references({"source": {"type": "ADDRESS_ROLE", "role": "Guest"}}, module="policies")),
                         [("roles", "Guest", ("source", "role"))])

    def test_literal_values_require_unscoped_address_strings(self):
        for value in (1, True, None, ["10.0.0.1"]):
            self.assertIsNone(literal_destination({"address-type":"ADDRESS_HOST","ipv4-address":value},4))
        self.assertIsNone(literal_destination({"address-type":"ADDRESS_HOST","ipv6-address":"fe80::1%eth0"},6))
        self.assertIsNone(literal_destination({"address-type":"ADDRESS_NETWORK","ipv4-subnet-address":1,"ipv4-prefix":32},4))

    def test_acl_rejection_reasons_reconcile_without_promoting_unsupported_rules(self):
        host={"address-type":"ADDRESS_HOST","ipv4-address":"10.0.0.1"}
        result=rule_review("role-acls",{"acl-type":"ACL_IPV4","rules":[rule(1,host),
            rule(2,host,vrf=""),rule(3,host,role=""),rule(4,host,action="OTHER"),
            rule(5,host,service="tcp"),rule(6,{"address-type":"ADDRESS_HOST","ipv4-address":1})]})
        self.assertEqual(result["qualified_match_rules"],1)
        self.assertEqual(result["unsupported_rules"],5)
        self.assertEqual(result["acl_unsupported_reasons"],{"vrf_unqualified":1,"source_role_unqualified":1,
            "action_unqualified":1,"additional_rule_fields":1,"literal_destination_unqualified":1})
        self.assertFalse(result["findings"])
        self.assertEqual(result["unsupported_reasons"],{"acl_predicate_unqualified":5})
        invalid=acl_prefix_review({"acl-type":"OTHER","rules":[rule(1,host)]})
        self.assertEqual(invalid["acl_unsupported_reasons"],{"family_unqualified":1})


    def test_combined_prefix_coverage_requires_same_context_and_complete_union(self):
        def network(address,prefix):
            return {"address-type":"ADDRESS_NETWORK","ipv4-subnet-address":address,"ipv4-prefix":prefix}
        rules=[rule(10,network("192.0.2.0",25)),rule(20,network("192.0.2.128",25),action="DENY"),
               rule(30,network("192.0.2.0",24))]
        body={"acl-type":"ACL_IPV4","rules":rules}
        result=rule_review("role-acls",body)
        rows=result["combined_prefix_coverage"]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["later_position"],30)
        self.assertEqual([r["position"] for r in rows[0]["earlier_components"]],[10,20])
        self.assertFalse(rows[0]["all_observed_actions_match"])
        self.assertFalse(rows[0]["resultant_behavior_verified"])
        self.assertFalse(rows[0]["safe_to_apply"])
        rules[1]["vrf"]="other"
        self.assertFalse(acl_prefix_review(body)["combined_prefix_coverage"])
        rules[1]["vrf"]="default"
        rules[1]["destination"]=network("192.0.2.128",26)
        self.assertFalse(acl_prefix_review(body)["combined_prefix_coverage"])
        rules[1]["destination"]=network("192.0.2.128",25)
        self.assertTrue(acl_prefix_review(body,limit=0)["combined_prefix_coverage_truncated"])

    def test_malformed_acl_family_is_unqualified(self):
        result=acl_prefix_review({"acl-type":[],"rules":[rule(1,{"address-type":"ADDRESS_HOST","ipv4-address":"192.0.2.1"})]})
        self.assertFalse(result["order_verified"])
        self.assertEqual(result["acl_unsupported_reasons"],{"family_unqualified":1})
