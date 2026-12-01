import json
import tempfile
import unittest
from pathlib import Path

from aruba_central.config_app import Workspace
from aruba_central.review_dispositions import snapshot_binding
from aruba_central.coverage_evidence import evidence_record
from test_consolidation import fixture


class CoverageEvidenceTests(unittest.TestCase):
    def test_raw_hierarchy_response_loaded_only_for_exact_capture(self):
        bundle = fixture()
        bundle["scope_hierarchy_evidence"] = {"records": [
            {"scope": "3", "kind": "device", "status": "response_received", "raw": {"payload": "marker-a" * 1000}},
            {"scope": "4", "kind": "device", "status": "response_received", "raw": {"payload": "marker-b" * 1000}}]}
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            path = Path(directory) / name
            path.write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            reviewed = workspace.reviewed_snapshot(name)
            overview = workspace.coverage({"snapshot": name})
            self.assertIn("evidence_kind=hierarchy", overview)
            self.assertNotIn("marker-a", overview)
            self.assertNotIn("marker-b", overview)
            query = {"snapshot": name, "evidence_kind": "hierarchy", "evidence_index": "1",
                     "binding": snapshot_binding(workspace, name, reviewed)}
            detail = workspace.coverage(query)
            self.assertIn("marker-b", detail)
            self.assertNotIn("marker-a", detail)
            self.assertIn("#coverage-hierarchy", detail)
            with self.assertRaises(ValueError):
                workspace.coverage({**query, "evidence_index": "2"})
            path.write_text(path.read_text() + " ")
            with self.assertRaises(ValueError):
                workspace.coverage(query)

    def test_exact_assignment_ordinal(self):
        bundle = {"keyed_assignment_details": {"records": [{"raw": "first"}, {"raw": "second"}]}}
        self.assertEqual(evidence_record(bundle, "assignment", 1), {"raw": "second"})
        with self.assertRaises(ValueError):
            evidence_record(bundle, "assignment", -1)


    def test_coverage_paging_searches_all_rows_and_preserves_ordinals(self):
        from aruba_central.coverage_navigation import coverage_batch
        records = [(i, f"row-{i}") for i in range(250)]
        args = ("/local/", "capture.json")
        batch, controls = coverage_batch(*args, {}, "hierarchy", records, lambda row: row[1])
        self.assertEqual(batch, records[:15])
        self.assertIn("Open full table", controls)
        query = {"coverage_table": "hierarchy", "coverage_offset": "100", "gap_reason": "unverified"}
        batch, controls = coverage_batch(*args, query, "hierarchy", records, lambda row: row[1])
        self.assertEqual(batch, records[100:200])
        self.assertIn("gap_reason=unverified", controls)
        batch, controls = coverage_batch(*args, {**query, "coverage_offset": "0", "coverage_q": "row-249"},
                                         "hierarchy", records, lambda row: row[1])
        self.assertEqual(batch, [(249, "row-249")])
        self.assertIn("1 matching rows", controls)
        self.assertEqual(coverage_batch(*args, query, "operations", records, lambda row: row[1])[0], records[:15])
        with self.assertRaises(ValueError):
            coverage_batch(*args, {**query, "coverage_offset": "-1"}, "hierarchy", records, lambda row: row[1])


    def test_library_and_supplemental_batches_keep_full_search_and_exact_links(self):
        bundle = fixture()
        bundle["unadapted_profiles"] = {
            f"example-module-{i:03}": {"source_views": [], "library": {"status": "response_received"}}
            for i in range(125)}
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            def section(html, key):
                return html.split('id="coverage-' + key + '"', 1)[1].split("</section>", 1)[0]
            initial = workspace.coverage({"snapshot": name})
            for key in ("library", "supplemental"):
                overview = section(initial, key)
                self.assertIn("Open full table", overview)
                self.assertNotIn("module=example-module-124", overview)
                result = section(workspace.coverage({"snapshot": name, "coverage_table": key,
                    "coverage_q": "example-module-124"}), key)
                self.assertIn("module=example-module-124", result)
                self.assertIn("1 matching rows", result)
                self.assertNotIn("module=example-module-000", result)

    def test_deployment_health_preserves_duplicates_and_separates_issue_identity(self):
        from aruba_central.coverage_evidence import health_records
        bundle=fixture()
        bundle["configuration_health"]={"count_confirmed":True,"devices":[
            {"serial":"SER-A","configStatus":"healthy"},{"serial":"SER-A","configStatus":"failed"},
            {"serial":"SER-B","configStatus":"healthy"}],"active_issues":{
            "SER-A":{"status":"response_received","raw":{"serial":"OTHER"}},
            "SER-B":{"status":"response_received","raw":{}},
            "SER-C":{"status":"response_received","raw":{"serial":"SER-C"}}}}
        records={r["serial"]:r for r in health_records(bundle)}
        self.assertEqual(records["SER-A"]["summary_state"],"ambiguous")
        self.assertEqual(len(records["SER-A"]["summaries"]),2)
        self.assertEqual(records["SER-A"]["issue_identity_state"],"identity_conflict")
        self.assertEqual(records["SER-B"]["issue_identity_state"],"request_scope_only")
        self.assertEqual(records["SER-C"]["issue_identity_state"],"identity_observed")
        self.assertEqual(evidence_record(bundle,"health",0),records["SER-A"])
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-example.json"
            (Path(d)/name).write_text(json.dumps(bundle))
            html=Workspace(d).coverage({"snapshot":name})
            self.assertIn("Ambiguous summaries",html)
            self.assertIn("Issue identity conflicts",html)


    def test_health_summary_distinguishes_counts_and_reported_lists(self):
        bundle=fixture()
        bundle["configuration_health"]={"devices":[
            {"serialNumber":"EXAMPLE-A","activeIssues":["example","example"]},
            {"serialNumber":"EXAMPLE-B","activeIssues":2},
            {"serialNumber":"EXAMPLE-C","activeIssues":[{}]},
            {"serialNumber":"EXAMPLE-D","activeIssues":[]}]}
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-example.json"
            (Path(d)/name).write_text(json.dumps(bundle))
            html=Workspace(d).coverage({"snapshot":name})
            section=html.split('id="coverage-health"',1)[1].split("</section>",1)[0]
            self.assertIn("2<small>Reported list entries; not an incident total</small>",section)
            self.assertIn("0<small>Reported list entries; not an incident total</small>",section)
            self.assertIn("2<small>Reported count</small>",section)
            self.assertIn("Unavailable",section)
