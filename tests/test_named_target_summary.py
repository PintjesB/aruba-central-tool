import unittest
from aruba_central.dependency_evidence import named_target_without_positive_context
from aruba_central.engineering_qualification import named_reference_target_groups


class NamedTargetSummaryTests(unittest.TestCase):
    def test_scope_repeats_and_conditional_nac_are_distinct(self):
        base = {"status": "unresolved", "target_module": "layer2-vlan", "target": "10",
                "target_evidence": "target_view_unqualified"}
        rows = [base, {**base, "target_evidence": "target_collection_incomplete"},
                {**base, "target": "20"}, {**base, "target": "30", "source_evidence": "nac_enforcement"},
                {**base, "target": "40", "target_alternative_observations": [
                    {"status": "identity_observed", "context": "library_definition"}]},
                {**base, "target": None, "target_member_ranges": [[1, 20]]}]
        self.assertEqual([named_target_without_positive_context(row) for row in rows],
                         [True, True, True, False, False, False])
        result = named_reference_target_groups(rows)
        self.assertEqual(sum(row["distinct_target_identities"] for row in result), 2)
        self.assertEqual(sum(row["observations"] for row in result), 3)

    def test_missing_target_module_is_not_an_exact_identity(self):
        self.assertFalse(named_target_without_positive_context({"status": "unresolved", "target": "10"}))
