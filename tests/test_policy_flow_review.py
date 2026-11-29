import unittest
from aruba_central.policy_flow_review import flow_review

class PolicyFlowTests(unittest.TestCase):
    def test_supported_and_unknown_predicates_never_establish_action(self):
        anyrole={"type":"ADDRESS_ANY"}
        rule={"position":1,"condition":{"type":"CONDITION_DEFAULT","rule-type":"RULE_ANY","source":anyrole,"destination":anyrole},"action":{"type":"ALLOW"}}
        body={"name":"p","type":"POLICY_TYPE_SECURITY","security-policy":{"type":"SECURITY_POLICY_TYPE_DEFAULT","policy-rule":[rule,{"position":2,"condition":{"unknown":True}}]}}
        data={"results":{},"library":{"modules":{"policies":{"status":"list_parsed","profiles":{"p":body}}}}}
        result=flow_review(data,"Library","","p",source_role="a",destination_role="b",protocol="IP_TCP",source_port=100,destination_port=443,established=False)
        self.assertEqual([r["status"] for r in result["rows"]],["literal_candidate_match","predicate_unqualified"])
        self.assertFalse(result["resultant_action_verified"])
        self.assertFalse(result["safe_to_apply"])
