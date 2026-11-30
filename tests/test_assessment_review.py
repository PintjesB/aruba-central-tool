import unittest
import tempfile
import json
from pathlib import Path
from aruba_central.assessment_review import assessment
from test_consolidation import fixture


class AssessmentTests(unittest.TestCase):
    def test_worklists_and_coverage(self):
        data = fixture()
        report = assessment(data)
        self.assertGreater(report["device_function_pairs"], 0)
        self.assertGreater(report["coverage"]["expected"], 0)
        self.assertGreaterEqual(report["coverage"]["expected"], report["coverage"]["parsed"])
        self.assertEqual(report["consolidation"]["groups"], sum(report["actions"].get(k, 0) for k in ("remove_override", "promote_local", "reuse_library")))
        self.assertFalse(report["safe_to_apply"])
        self.assertFalse(report["complete"])

    def test_workspace_links_and_report(self):
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as tmp:
            name = "config-audit-test.json"
            (Path(tmp) / name).write_text(json.dumps(fixture()))
            html = Workspace(tmp).assessment({"snapshot": name})
            for label in ("Evidence to resolve", "Optimization opportunities", "Export private report JSON", "Open worklist"):
                self.assertIn(label, html)


    def test_assessment_exposes_policy_and_checkpoint_evidence(self):
        from test_policy_rule_review import policy, rule
        from test_policy_sequence_review import capture
        data = fixture()
        data["library"]["modules"]["policies"] = {"status": "list_parsed", "profiles": {
            "broad": policy([rule(1, source=None), rule(2)]), "specific": policy([rule(1)])}}
        data["unadapted_profiles"] = {"policy-groups": {"library": capture([
            {"name": "broad", "position": 1}, {"name": "specific", "position": 2}])}}
        data["collection_checkpoint"] = {"enabled": True, "mixed_capture_times": True,
                                         "reused_pairs": 2, "additional_observations_reused": {"library": 1}}
        report = assessment(data)
        self.assertEqual(report["policy_rules"]["groups_with_findings"], 1)
        self.assertEqual(report["policy_sequences"]["cross_policy_candidates"], 2)
        self.assertTrue(report["checkpoint"]["mixed_capture_times"])

    def test_conflict_counts_are_per_record_per_kind_and_preserve_blocking_state(self):
        base={"status":"conflicting_observation","source_body_conflict":True,
              "source_conflict_kind":"server_count_consistent_omission","target_body_conflict":True,
              "target_conflict_kind":"server_count_consistent_omission","target_module":"server-groups",
              "source_module":"server-groups","target":"g","source":"g","persona":"Library","scope":"",
              "source_view":"library","path":["server-name"]}
        records=[base,{**base,"target_conflict_kind":"server_count_list_unavailable"}]
        from aruba_central.advanced_review import advanced_analysis
        data=fixture()
        engineering=advanced_analysis(data)
        engineering["references"]=records
        report=assessment(data,engineering=engineering)
        counts=report["engineering"]
        self.assertEqual(counts["conflicting_reference_observations"],2)
        self.assertEqual(counts["reference_conflict_server_count_consistent_omission"],2)
        self.assertEqual(counts["reference_conflict_server_count_list_unavailable"],1)
        self.assertFalse(report["safe_to_apply"])

    def test_assessment_counts_ambiguous_selector_once_and_rejects_partial_pagination(self):
        import copy
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        rows=entry["modules"]["layer2-vlan"]["scope_results"]
        row=next(r for r in rows if r["scope"]=="3")
        row["local_view"]["count_confirmed"]=True
        row["effective_view"]["count_confirmed"]=True
        row["effective_view"]["pagination_status"]="request_failed"
        base=assessment(data)["coverage"]
        rows.append(copy.deepcopy(row))
        result=assessment(data)["coverage"]
        self.assertEqual(result["expected"],base["expected"])
        self.assertEqual(result["ambiguous_views"],2)
        self.assertEqual(result["parsed"],base["parsed"]-2)
        self.assertEqual(result.get("count_confirmed",0),base.get("count_confirmed",0)-1)
