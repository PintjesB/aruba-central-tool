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
