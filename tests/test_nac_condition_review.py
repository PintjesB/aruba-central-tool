import unittest
from aruba_central.nac_condition_review import condition_relationships

class NACConditionReviewTests(unittest.TestCase):
    def test_exact_structural_context_not_authorization(self):
        def rule(i,value):
            return {"captured_index":i,"position":i,"enabled":True,"conditions":[{"attr":"a","value":"x"}],
                    "status":"candidate_if_rule_matches","combined_candidate_attributes":[{"value":value}]}
        p={"id":"p","position":1,"enabled":True,"type":"type","conditions":{"pre":"x"},"identity_stores":{"references":[]},
           "rules":[rule(0,"one"),rule(1,"two")]}
        report=condition_relationships({"policies":[p,{**p,"id":"q","conditions":{"pre":"y"}}]})
        self.assertEqual(len(report["pairs"]),2)
        self.assertFalse(report["pairs"][0]["same_candidate_attributes"])
        self.assertFalse(report["selection_verified"])
        self.assertTrue(condition_relationships({"policies":[p,{**p,"id":"q"}]},limit=1)["truncated"])

    def test_focus_is_not_starved_by_unrelated_pairs(self):
        def policy(pid,condition,count):
            return {"id":pid,"position":1,"enabled":True,"type":"type","conditions":{"pre":condition},"identity_stores":{"references":[]},"rules":[{"captured_index":i,"position":i,"enabled":True,"conditions":[{"value":"x"}],"status":"candidate_if_rule_matches","combined_candidate_attributes":[{"value":i}]} for i in range(count)]}
        data={"policies":[policy("large","a",30),policy("selected","z",2)]}
        report=condition_relationships(data,limit=1,focus=("selected",1))
        self.assertEqual(len(report["pairs"]),1)
        self.assertEqual(report["pairs"][0]["left"]["policy_id"],"selected")
        self.assertEqual(report["pairs"][0]["right"]["rule_index"],1)
        self.assertFalse(report["truncated"])


    def test_difference_filter_does_not_spend_result_budget_on_same_attributes(self):
        def rule(i,value):
            return {"captured_index":i,"position":i,"enabled":True,"conditions":[{"attr":"a","value":"x"}],"status":"candidate_if_rule_matches","combined_candidate_attributes":[{"value":value}]}
        p={"id":"p","position":1,"enabled":True,"type":"type","conditions":{"pre":"x"},"identity_stores":{"references":[]},"rules":[rule(0,"one"),rule(1,"one"),rule(2,"two")]}
        report=condition_relationships({"policies":[p]},differences_only=True,limit=1)
        self.assertEqual(len(report["pairs"]),1)
        self.assertFalse(report["pairs"][0]["same_candidate_attributes"])
        self.assertEqual(report["pairs"][0]["right"]["rule_index"],2)
        self.assertTrue(report["truncated"])
        self.assertFalse(report["selection_verified"])
