import unittest
from copy import deepcopy
from aruba_central.policy_predicate_review import explicit_predicate, explicit_predicate_review
from aruba_central.policy_rule_review import rule_review
from aruba_central.workspace_views import policy_rule_detail


def rule(position, source=(0,65535), destination=(0,65535), role=None,
         target=None, protocol="TCP", action="ACTION_PERMIT"):
    def address(value):
        return {"type":"ADDRESS_ANY"} if value is None else {"type":"ADDRESS_ROLE","role":value}
    def ports(interval):
        return {"operator":"COMPARISON_RANGE","min":interval[0],"max":interval[1]}
    transport={"source-port":ports(source),"destination-port":ports(destination)}
    if protocol=="TCP":
        transport["established"]=False
    return {"position":position,"condition":{"type":"CONDITION_DEFAULT","rule-type":"RULE_"+protocol,
            "source":address(role),"destination":address(target),"ip-header":{"protocol":"IP_"+protocol},
            "transport-fields":transport},"action":{"type":action}}


def policy(rules):
    return {"type":"POLICY_TYPE_SECURITY","security-policy":{
            "type":"SECURITY_POLICY_TYPE_DEFAULT","policy-rule":rules}}


class ExplicitPredicateTests(unittest.TestCase):
    def test_two_axes_and_roles_are_compared_together(self):
        a=rule(10,source=(100,200),destination=(400,500),role=None)
        b=rule(20,source=(110,120),destination=(443,443),role="Guest",action="ACTION_DENY")
        c=rule(30,source=(50,150),destination=(420,450),target="Staff")
        d=rule(40,source=(100,200),destination=(600,700))
        result=explicit_predicate_review([d,c,b,a])
        pairs={(r["earlier_position"],r["later_position"]):r for r in result["pairs"]}
        self.assertEqual(pairs[10,20]["relationship"],"earlier_contains_later")
        self.assertFalse(pairs[10,20]["same_action_body"])
        self.assertEqual(pairs[10,30]["relationship"],"partial_overlap")
        self.assertEqual(pairs[10,30]["intersections"],{"source_ports":[100,150],"destination_ports":[420,450]})
        self.assertFalse(any(40 in k for k in pairs))
        self.assertFalse(result["complete_policy_verified"])
        self.assertFalse(result["safe_to_apply"])

    def test_strict_defaults_and_extra_fields(self):
        a=rule(1)
        self.assertIsNotNone(explicit_predicate(a))
        for key in ("source-port","destination-port","established"):
            other=deepcopy(a)
            del other["condition"]["transport-fields"][key]
            self.assertIsNone(explicit_predicate(other))
        for key in ("services","extra"):
            other=deepcopy(a)
            other["condition"][key]={}
            self.assertIsNone(explicit_predicate(other))
        other=rule(2,protocol="UDP")
        self.assertIsNotNone(explicit_predicate(other))
        self.assertFalse(explicit_predicate_review([a,other])["pairs"])
        other=rule(2)
        other["condition"]["transport-fields"]["established"]=True
        self.assertFalse(explicit_predicate_review([a,other])["pairs"])
        self.assertFalse(explicit_predicate_review([a,deepcopy(a)])["order_verified"])
        self.assertTrue(explicit_predicate_review([a,rule(2)],limit=0)["truncated"])

    def test_policy_inspector_and_export_evidence(self):
        body=policy([rule(1),rule(2,role="Guest",destination=(443,443))])
        result=rule_review("policies",body)
        self.assertEqual(result["explicit_predicate_review"]["qualified_rules"],2)
        self.assertEqual(len(result["explicit_predicate_review"]["pairs"]),1)
        html=policy_rule_detail({**result,"locations":[]})
        self.assertIn("Explicit multidimensional transport predicates",html)
        self.assertIn("not resultant device enforcement",html)
        del body["type"]
        self.assertNotIn("explicit_predicate_review",rule_review("policies",body))

    def test_cross_policy_explicit_predicates_keep_order_and_visibility(self):
        from aruba_central.policy_sequence_review import compare_sequence
        from aruba_central.workspace_views import policy_sequence_detail
        parsed={"status":"order_observed","entries":[{"name":"a","position":1},{"name":"b","position":2}]}
        view={"status":"list_parsed","profiles":{
            "a":policy([rule(10,destination=(400,500))]),
            "b":policy([rule(20,destination=(443,443),role="Guest",action="ACTION_DENY")])}}
        result=compare_sequence(parsed,view)
        self.assertEqual(len(result["explicit_predicate_pairs"]),1)
        pair=result["explicit_predicate_pairs"][0]
        self.assertEqual(pair["relationship"],"earlier_contains_later")
        self.assertEqual((pair["earlier_policy"],pair["later_policy"]),("a","b"))
        self.assertFalse(pair["same_action_body"])
        self.assertIn("Cross-policy explicit transport predicates",policy_sequence_detail(result))
        self.assertFalse(compare_sequence(parsed,view,conflicts={"a":{}})["explicit_predicate_pairs"])
        self.assertTrue(compare_sequence(parsed,view,limit=0)["explicit_predicate_truncated"])


    def test_combined_two_axis_port_coverage_preserves_holes_and_action_differences(self):
        a=rule(10,source=(1,5),destination=(10,20))
        b=rule(20,source=(6,10),destination=(10,15),action="ACTION_DENY")
        c=rule(30,source=(6,10),destination=(16,20))
        later=rule(40,source=(1,10),destination=(10,20),role="Guest")
        result=explicit_predicate_review([later,c,b,a])["combined_port_coverage"]
        self.assertEqual(len(result["findings"]),1)
        self.assertEqual(result["findings"][0]["earlier_positions"],[10,20,30])
        self.assertFalse(result["findings"][0]["all_witness_actions_match_later"])
        self.assertFalse(result["safe_to_apply"])
        c["condition"]["transport-fields"]["destination-port"]["min"]=17
        self.assertFalse(explicit_predicate_review([a,b,c,later])["combined_port_coverage"]["findings"])
        c["condition"]["transport-fields"]["destination-port"]["min"]=16
        c["condition"]["source"]={"type":"ADDRESS_ROLE","role":"Other"}
        self.assertFalse(explicit_predicate_review([a,b,c,later])["combined_port_coverage"]["findings"])
        self.assertTrue(explicit_predicate_review([a,b,c,later],comparison_limit=1)["combined_port_coverage"]["truncated"])
        self.assertFalse(explicit_predicate_review([rule(1),later])["combined_port_coverage"]["findings"])

    def test_combined_coverage_is_rendered_in_policy_inspector(self):
        rules=[rule(1,source=(0,9)),rule(2,source=(10,19)),rule(3,source=(0,19))]
        html=policy_rule_detail({**rule_review("policies",policy(rules)),"locations":[]})
        self.assertIn("Combined earlier port coverage",html)
        self.assertIn("All match later action",html)


    def test_combined_cross_policy_coverage_preserves_occurrence_identity(self):
        from aruba_central.policy_sequence_review import compare_sequence
        from aruba_central.workspace_views import policy_sequence_detail
        parsed={"status":"order_observed","entries":[{"name":"a","position":1},{"name":"b","position":2},{"name":"c","position":3}]}
        view={"status":"list_parsed","profiles":{"a":policy([rule(10,source=(0,9))]),
              "b":policy([rule(10,source=(10,19))]),"c":policy([rule(10,source=(0,19))])}}
        report=compare_sequence(parsed,view)
        result=report["combined_cross_policy_coverage"]
        self.assertEqual(len(result["findings"]),1)
        row=result["findings"][0]
        self.assertEqual(row["later_occurrence"]["policy"],"c")
        self.assertEqual([r["policy"] for r in row["earlier_occurrences"]],["a","b"])
        self.assertFalse(result["safe_to_apply"])
        self.assertIn("Combined earlier cross-policy port coverage",policy_sequence_detail(report))
        self.assertFalse(compare_sequence(parsed,view,conflicts={"a":{}})["combined_cross_policy_coverage"]["findings"])
