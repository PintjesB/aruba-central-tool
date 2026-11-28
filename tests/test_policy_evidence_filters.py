import unittest
from aruba_central.workspace_views import policy_evidence_count, policy_evidence_filters


class PolicyEvidenceFilterTests(unittest.TestCase):
    def test_exact_occurrence_counts(self):
        group = {"service_definition_evidence": [
            {"references": [{"status": "service_schema_unqualified"}, {"status": "literal_service_observed"}]},
            {"references": [{"status": "service_schema_unqualified"}]}],
            "transport_evidence": [{"status": "port_clause_unqualified"}, {"status": "literal_clauses_observed"}]}
        self.assertEqual(policy_evidence_count(group, "service:service_schema_unqualified"), 2)
        self.assertEqual(policy_evidence_count(group, "service:protocol_only_observed"), 0)
        self.assertEqual(policy_evidence_count(group, "transport:port_clause_unqualified"), 1)
        self.assertEqual(policy_evidence_count(group, ""), 1)
        self.assertEqual(policy_evidence_count({}, "transport:port_clause_unqualified"), 0)
        with self.assertRaises(ValueError):
            policy_evidence_count(group, "unknown")
        self.assertIn("service:service_individual_conflict", policy_evidence_filters())
