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


    def test_browser_records_exact_matching_status_and_timestamp(self):
        from aruba_central.residual_nac_decision_review import review_browser_records
        rows = [{"policy": "Private policy", "rule": "Current", "role": "Private role", "qualified": True},
                {"policy": "Private policy", "rule": "Other", "role": "Private role", "qualified": True}]
        record = {"policy": "Private policy", "rule": "Current", "role": "Private role",
                  "authType": "MAB", "authenticated": True, "authorized": True,
                  "status": "accept", "timestamp": "2026-01-01 04:19:13.704 +0000 UTC"}
        evidence = {"schema": 1, "kind": "private_nac_browser_records",
                    "records": [record, record, {**record, "rule": "Historical"},
                                {**record, "rule": "Other", "authorized": False},
                                {**record, "authenticated": "true"},
                                {**record, "status": "reject"},
                                {**record, "timestamp": "2027-01-01 04:19:13.704 +0000 UTC"},
                                {**record, "mac": "Private identifier"}]}
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        result = review_browser_records(rows, evidence, now=now)
        self.assertEqual(result["browser_records"], 8)
        self.assertEqual(result["successful_browser_records"], 3)
        self.assertEqual(result["browser_correlated_candidates"], 1)
        self.assertEqual(result["remaining_without_browser_correlation"], 1)
        self.assertEqual(result["outcomes"]["unmatched_or_ambiguous_observations"], 1)
        self.assertEqual(result["browser_record_outcomes"], {"invalid_records": 3, "not_successful": 2})
        self.assertEqual(result["authorization_decisions_verified"], 0)
        self.assertEqual(result["independent_api_reads"], 0)
        self.assertFalse(result["current_configuration_at_authentication_verified"])
        self.assertFalse(result["safe_to_apply"])
        self.assertNotIn("Private", json.dumps(result))
        with self.assertRaises(ValueError):
            review_browser_records(rows, {**evidence, "schema": True}, now=now)


    def test_browser_success_without_rule_identity_is_not_invalid_or_correlated(self):
        from aruba_central.residual_nac_decision_review import review_browser_records
        rows = [{"policy": "P", "rule": "R", "role": "X", "qualified": True}]
        record = {"policy": "", "rule": "", "role": "", "authType": "Captive-Portal",
                  "authenticated": True, "authorized": True, "status": "accept",
                  "timestamp": "2026-01-01 04:19:13.04 +0000 UTC"}
        evidence = {"schema": 1, "kind": "private_nac_browser_records",
                    "records": [record, {**record, "policy": "P", "rule": "R"},
                                {**record, "policy": "P", "rule": "R", "role": "X"},
                                {**record, "authorized": False}, {**record, "role": None}]}
        result = review_browser_records(rows, evidence, now=datetime(2026, 1, 2, tzinfo=timezone.utc))
        self.assertEqual(result["successful_browser_records"], 3)
        self.assertEqual(result["successful_attributed_browser_records"], 1)
        self.assertEqual(result["successful_unattributed_browser_records"], 2)
        self.assertEqual(result["browser_record_outcomes"],
                         {"successful_unattributed_records": 2, "not_successful": 1, "invalid_records": 1})
        self.assertEqual(result["browser_correlated_candidates"], 1)
        self.assertEqual(result["authorization_decisions_verified"], 0)
        self.assertFalse(result["safe_to_apply"])
