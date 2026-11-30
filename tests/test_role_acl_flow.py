import unittest
from aruba_central.role_acl_flow import role_acl_flow

class RoleACLFlowTests(unittest.TestCase):
    def test_exact_role_vrf_and_prefix_without_permission_inference(self):
        rule={"position":1,"src-role":"guest","vrf":"default","action":"PERMIT","destination":{"address-type":"ADDRESS_NETWORK","ipv4-subnet-address":"192.0.2.0","ipv4-prefix":24}}
        body={"acl-type":"ACL_IPV4","rules":[rule,{**rule,"position":2,"vrf":"other"},{**rule,"position":3,"extra":True}]}
        bundle={"results":{},"library":{"modules":{"role-acls":{"status":"list_parsed","profiles":{"acl":body}}}}}
        result=role_acl_flow(bundle,"Library","","acl",source_role="guest",vrf="default",destination="192.0.2.10")
        self.assertEqual([r["status"] for r in result["rows"]],["literal_candidate_match","literal_criteria_differ","predicate_unqualified"])
        self.assertFalse(result["resultant_action_verified"])

    def test_network_query_distinguishes_full_partial_and_disjoint_prefixes(self):
        rule={"position":1,"src-role":"guest","vrf":"default","action":"PERMIT","destination":{"address-type":"ADDRESS_NETWORK","ipv4-subnet-address":"192.0.2.0","ipv4-prefix":24}}
        narrower={**rule,"position":2,"destination":{**rule["destination"],"ipv4-prefix":25}}
        disjoint={**rule,"position":3,"destination":{**rule["destination"],"ipv4-subnet-address":"198.51.100.0"}}
        bundle={"results":{},"library":{"modules":{"role-acls":{"status":"list_parsed","profiles":{"acl":{"acl-type":"ACL_IPV4","rules":[rule,narrower,disjoint]}}}}}}
        result=role_acl_flow(bundle,"Library","","acl",source_role="guest",vrf="default",destination="192.0.2.0/24")
        self.assertEqual([r["status"] for r in result["rows"]],["literal_candidate_match","literal_partial_destination_overlap","literal_criteria_differ"])
        self.assertFalse(result["resultant_action_verified"])
        with self.assertRaises(ValueError):role_acl_flow(bundle,"Library","","acl",source_role="guest",vrf="default",destination="192.0.2.1/24")

    def test_literal_coverage_keeps_overlapping_actions_separate(self):
        rule={"position":1,"src-role":"guest","vrf":"default","action":"PERMIT","destination":{"address-type":"ADDRESS_NETWORK","ipv4-subnet-address":"192.0.2.0","ipv4-prefix":24}}
        deny={**rule,"position":2,"action":"DENY","destination":{**rule["destination"],"ipv4-prefix":25}}
        bundle={"results":{},"library":{"modules":{"role-acls":{"status":"list_parsed","profiles":{"acl":{"acl-type":"ACL_IPV4","rules":[rule,deny]}}}}}}
        result=role_acl_flow(bundle,"Library","","acl",source_role="guest",vrf="default",destination="192.0.2.0/24")
        coverage=result["literal_coverage"]
        self.assertEqual(coverage["PERMIT"]["addresses"],256)
        self.assertEqual(coverage["DENY"]["addresses"],128)
        self.assertEqual(coverage["overlap_addresses"],128)
        self.assertFalse(result["resultant_action_verified"])

    def test_partition_includes_uncovered_addresses_without_default_action(self):
        rule={"position":1,"src-role":"guest","vrf":"default","action":"PERMIT","destination":{"address-type":"ADDRESS_NETWORK","ipv4-subnet-address":"192.0.2.0","ipv4-prefix":26}}
        deny={**rule,"position":2,"action":"DENY","destination":{**rule["destination"],"ipv4-prefix":27}}
        bundle={"results":{},"library":{"modules":{"role-acls":{"status":"list_parsed","profiles":{"acl":{"acl-type":"ACL_IPV4","rules":[rule,deny]}}}}}}
        result=role_acl_flow(bundle,"Library","","acl",source_role="guest",vrf="default",destination="192.0.2.0/24")
        self.assertEqual(result["literal_coverage"]["partition"],{"permit_only":32,"deny_only":0,"both":32,"no_qualified_predicate_observed":192})
        self.assertFalse(result["resultant_action_verified"])
        result=role_acl_flow(bundle,"Library","","acl",source_role="guest",vrf="default",destination="2001:db8::/64")
        self.assertFalse(result["query_family_matches"])


    def test_ipv6_coverage_is_collapsed_without_enumerating_addresses(self):
        rule={"position":1,"src-role":"guest","vrf":"default","action":"PERMIT","destination":{"address-type":"ADDRESS_NETWORK","ipv6-subnet-address":"2001:db8::","ipv6-prefix":65}}
        second={**rule,"position":2,"destination":{**rule["destination"],"ipv6-subnet-address":"2001:db8:0:0:8000::"}}
        bundle={"results":{},"library":{"modules":{"role-acls":{"status":"list_parsed","profiles":{"acl":{"acl-type":"ACL_IPV6","rules":[rule,second]}}}}}}
        result=role_acl_flow(bundle,"Library","","acl",source_role="guest",vrf="default",destination="2001:db8::/64")
        self.assertEqual(result["literal_coverage"]["PERMIT"]["prefixes"],["2001:db8::/64"])
        self.assertEqual(result["literal_coverage"]["PERMIT"]["addresses"],2**64)
        self.assertFalse(result["resultant_action_verified"])

    def test_literal_mismatches_keep_role_vrf_and_destination_separate(self):
        rule={"position":1,"src-role":"guest","vrf":"default","action":"PERMIT","destination":{"address-type":"ADDRESS_NETWORK","ipv4-subnet-address":"192.0.2.0","ipv4-prefix":24}}
        body={"acl-type":"ACL_IPV4","rules":[rule]}
        bundle={"results":{},"library":{"modules":{"role-acls":{"status":"list_parsed","profiles":{"acl":body}}}}}
        report=role_acl_flow(bundle,"Library","","acl",source_role="staff",vrf="other",destination="192.0.2.10")
        self.assertEqual(report["rows"][0]["criteria"],{"source_role":"differs","vrf":"differs","destination":"contained"})
        self.assertEqual(report["rows"][0]["status"],"literal_criteria_differ")
        report=role_acl_flow(bundle,"Library","","acl",source_role="guest",vrf="default",destination="2001:db8::1")
        self.assertEqual(report["rows"][0]["criteria"]["destination"],"family_differs")
        self.assertFalse(report["resultant_action_verified"])
