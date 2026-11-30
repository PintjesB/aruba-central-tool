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

    def test_context_choices_only_suggest_observed_exact_profiles(self):
        from aruba_central.policy_flow_view import policy_context_choices
        data={"results":{},"library":{"modules":{
            "policies":{"status":"list_parsed","profiles":{"p":{"name":"p"}}},
            "roles":{"status":"list_parsed","profiles":{"r":{"name":"r"}}},
            "vrfs":{"status":"empty_object","profiles":{"unverified":{"name":"unverified"}}}}}}
        choices=policy_context_choices(data,"Library","","policies")
        self.assertEqual(choices["identity"],[("p","p")])
        self.assertEqual(choices["source_role"],[("r","r")])
        self.assertEqual(choices["vrf"],[])
        self.assertEqual(choices["scope"],[])
        data["results"]["ACCESS_SWITCH"]={"scopes":[{"id":"1","kind":"device"},{"id":"1","kind":"site"}],"modules":{}}
        choices=policy_context_choices(data,"ACCESS_SWITCH","1","policies")
        self.assertEqual(choices["identity"],[])
        self.assertEqual(choices["scope"],[])

    def test_explicit_predicate_reports_independent_literal_criteria(self):
        rule={"position":1,"condition":{"type":"CONDITION_DEFAULT","rule-type":"RULE_TCP",
             "source":{"type":"ADDRESS_ROLE","role":"staff"},"destination":{"type":"ADDRESS_ANY"},
             "ip-header":{"protocol":"IP_TCP"},"transport-fields":{"established":False,
             "source-port":{"operator":"COMPARISON_EQ","min":100},
             "destination-port":{"operator":"COMPARISON_EQ","min":443}}},"action":{"type":"ALLOW"}}
        body={"name":"p","type":"POLICY_TYPE_SECURITY","security-policy":{"type":"SECURITY_POLICY_TYPE_DEFAULT","policy-rule":[rule]}}
        bundle={"results":{},"library":{"modules":{"policies":{"status":"list_parsed","profiles":{"p":body}}}}}
        report=flow_review(bundle,"Library","","p",source_role="guest",destination_role="any",
            protocol="IP_TCP",source_port=100,destination_port=80,established=False)
        row=report["rows"][0]
        self.assertEqual(row["status"],"literal_criteria_differ")
        self.assertEqual({k for k,v in row["criteria"].items() if v=="differs"},{"source_role","destination_port"})
        self.assertFalse(report["resultant_action_verified"])
        with self.assertRaises(ValueError):
            flow_review(bundle,"Library","","p",source_role="guest",destination_role="any",
                protocol="IP_UDP",source_port=100,destination_port=80,established=False)


    def test_literal_action_type_does_not_qualify_additional_action_fields(self):
        from aruba_central.policy_flow_review import action_evidence
        evidence=action_evidence({"action":{"type":"ALLOW","log":True,"other-effect":{"enabled":False}}})
        self.assertEqual(evidence["state"],"additional_action_fields")
        self.assertEqual(evidence["additional_fields"],["log","other-effect"])
        self.assertFalse(evidence["side_effects_verified"])
        self.assertEqual(action_evidence({"action":{"type":"ALLOW"}})["state"],"literal_action_type_observed")
        self.assertEqual(action_evidence({"action":{"log":True}})["state"],"action_unqualified")
        self.assertEqual(action_evidence(None)["state"],"action_unqualified")
