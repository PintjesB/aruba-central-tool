import unittest
from aruba_central.policy_clause_evidence import policy_clause_gaps, clause_review_counts
from aruba_central.workspace_views import policy_evidence_count
from aruba_central.assessment_review import assessment
from test_consolidation import fixture


class PolicyClauseEvidenceTests(unittest.TestCase):
    def test_summary_and_worklist_use_same_occurrence_counts(self):
        unknown = {"status": "service_schema_unqualified", "definition_shape": "missing_operator",
                   "conditional_single_port": {"qualified": False}}
        alg = {"status": "service_schema_unqualified", "definition_shape": "alg_configuration"}
        missing = {"state": "unqualified", "shape": "missing_operator",
                   "conditional_single_port": {"qualified": False}}
        transport = {"source_port": missing, "destination_port": missing,
                     "status": "additional_transport_fields"}
        groups = [{"service_definition_evidence": [{"references": [unknown, alg]},
                                                   {"references": [unknown]}],
                   "transport_evidence": [transport]},
                  {"transport_evidence": [{"source_port": {"state": "not_specified"},
                                           "destination_port": missing, "status": "port_clause_unqualified"}]}]
        counts = clause_review_counts(policy_clause_gaps(groups))
        self.assertEqual(counts, {"clause:service_min_only": 2, "clause:service_alg": 1,
                                  "clause:source_min_only": 1, "clause:destination_min_only": 2})
        for selector, count in counts.items():
            self.assertEqual(sum(policy_evidence_count(g, selector) for g in groups), count)
        self.assertEqual(policy_evidence_count(groups[0], "transport:port_clause_unqualified"), 0)
        self.assertEqual(policy_evidence_count(groups[0], "clause:destination_min_only"), 1)

    def test_empty_assessment_counts(self):
        report = assessment(fixture())
        counts = clause_review_counts(report["policy_clause_gaps"])
        self.assertTrue(all(value == 0 for value in counts.values()))
        self.assertFalse(report["safe_to_apply"])
