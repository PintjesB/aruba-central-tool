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

    def test_filtered_route_keeps_original_policy_selector(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        from aruba_central.workspace_views import engineering_view
        common = {"module": "policies", "persona": "Library", "locations": [], "rules": 1,
                  "unsupported_rules": 0, "findings": [], "status": "rule_schema_unqualified"}
        groups = [{**common, "identity": "excluded-policy"},
                  {**common, "identity": "selected-policy", "transport_evidence": [
                      {"status": "port_clause_unqualified"}, {"status": "port_clause_unqualified"}]}]
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-test.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            workspace = Workspace(directory)
            with patch.object(workspace, "policy_snapshot", side_effect=lambda bundle, kind: groups if kind == "rules" else []):
                html = engineering_view(workspace, {"snapshot": name, "workflow": "rules",
                                                    "policy_filter": "transport:port_clause_unqualified"})
                self.assertIn("1 matching policy bodies", html)
                self.assertIn("2 matching evidence occurrences", html)
                self.assertIn("selected-policy", html)
                self.assertNotIn("excluded-policy", html)
                self.assertIn("index=1", html)
                with self.assertRaises(ValueError):
                    engineering_view(workspace, {"snapshot": name, "workflow": "rules", "policy_filter": "unknown"})
