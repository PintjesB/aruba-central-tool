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
