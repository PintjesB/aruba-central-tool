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

    def test_literal_group_components_keep_source_destination_distinct(self):
        def group(name,prefix):
            return {"name":name,"netdestination-type":"IPV4_ONLY","invert":False,"preemptive-failover":False,
                    "items":[{"index":1,"type":"NETWORK","prefix":prefix}]}
        rule={"position":1,"condition":{"type":"CONDITION_DEFAULT","rule-type":"RULE_ANY",
            "source":{"type":"ADDRESS_ROLE","role-options":{"net-group":"a"}},
            "destination":{"type":"ADDRESS_ROLE","role-options":{"net-group":"b"}}},"action":{"type":"ALLOW"}}
        body={"name":"p","type":"POLICY_TYPE_SECURITY","security-policy":{"type":"SECURITY_POLICY_TYPE_DEFAULT","policy-rule":[rule]}}
        data={"results":{},"library":{"modules":{"policies":{"status":"list_parsed","profiles":{"p":body}},
              "net-groups":{"status":"list_parsed","profiles":{"a":group("a","192.0.2.0/24"),"b":group("b","198.51.100.0/24")}}}}}
        report=flow_review(data,"Library","","p",source_role="a",destination_role="b",protocol="IP_TCP",
             source_port=100,destination_port=443,established=False,source_ip="192.0.2.1",destination_ip="203.0.113.1")
        refs={r["address_axis"]:r["membership"] for r in report["rows"][0]["references"] if "address_axis" in r}
        self.assertEqual(refs,{"source":"literal_group_member","destination":"literal_group_nonmember"})
        self.assertEqual(report["unqualified_predicate_positions"],[1])
        self.assertEqual(report["literal_candidate_positions"],[])
        self.assertFalse(report["resultant_action_verified"])
