import json
import unittest
from datetime import datetime, timezone

from aruba_central.residual_nac_decision_review import review


class ResidualNacDecisionTests(unittest.TestCase):
    def test_exact_correlation_is_not_api_verification(self):
        rows = [{"policy": "Private policy", "rule": "Private rule", "role": "Private role",
                 "qualified": True}]
        obs = {"policy": "Private policy", "rule": "Private rule", "role": "Private role",
               "authentication_time": "2026-01-01T12:00:00Z"}
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        result = review(rows, [obs, obs, {**obs, "rule": "Other"},
                               {**obs, "authentication_time": "2026-01-01T12:00:00"},
                               {**obs, "authentication_time": "2027-01-01T12:00:00Z"}], now=now)
        self.assertEqual(result["operator_correlated_candidates"], 1)
        self.assertEqual(result["remaining_without_operator_correlation"], 0)
        self.assertEqual(result["outcomes"]["matched_observations"], 2)
        self.assertEqual(result["outcomes"]["unmatched_or_ambiguous_observations"], 1)
        self.assertEqual(result["outcomes"]["invalid_observations"], 2)
        self.assertEqual(result["authorization_decisions_verified"], 0)
        self.assertFalse(result["complete"])
        self.assertFalse(result["safe_to_apply"])
        self.assertNotIn("Private", json.dumps(result))

    def test_ambiguous_and_unqualified_candidates_remain_open(self):
        row = {"policy": "P", "rule": "R", "role": "X", "qualified": True}
        obs = {"policy": "P", "rule": "R", "role": "X",
               "authentication_time": "2026-01-01T12:00:00Z"}
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        for rows in ([row, row], [{**row, "qualified": False}]):
            result = review(rows, [obs], now=now)
            self.assertEqual(result["operator_correlated_candidates"], 0)
            self.assertEqual(result["remaining_without_operator_correlation"], len(rows))


    def test_candidate_rows_use_documented_rule_names_and_keep_duplicate_roles_distinct(self):
        from unittest.mock import patch
        from aruba_central.residual_nac_decision_review import candidate_rows
        rules = [{"rule-name": "First", "position": 3},
                 {"rule-name": "Second", "position": 1}]
        bundle = {"nac_configuration": {"authz-policies": {"status": "list_parsed",
                  "profiles": {"p": {"name": "Policy", "rule": rules}}}}}
        candidates = [{"policy_id": "p", "captured_rule_index": i,
                       "rule_position": rule["position"], "role": "Same-role",
                       "identity_qualified": True} for i, rule in enumerate(rules)]
        with patch("aruba_central.residual_nac_decision_review.residual_targets",
                   return_value=(set(), [], candidates)):
            rows = candidate_rows(bundle, [])
            self.assertEqual([r["rule"] for r in rows], ["First", "Second"])
            self.assertTrue(all(r["qualified"] for r in rows))
            rules[1]["rule-name"] = "First"
            rows = candidate_rows(bundle, [])
            self.assertTrue(all(not r["qualified"] for r in rows))
