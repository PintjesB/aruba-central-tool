import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.review_dispositions import snapshot_binding, finding_key, update_disposition
from aruba_central.assessment_overview import review_overview
from test_consolidation import fixture


class AssessmentOverviewTests(unittest.TestCase):
    def test_status_counts_and_single_filter_form_follow_actual_dispositions(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            workspace = Workspace(directory)
            bundle = workspace.reviewed_snapshot(name)
            rows = workspace.optimization_worklist(bundle)
            key = finding_key(snapshot_binding(workspace, name, bundle), rows[0])
            update_disposition(workspace, name, key, "investigate", "Check source")
            html = workspace.assessment({"snapshot": name})
            self.assertIn("Review workload", html)
            self.assertEqual(html.count('<select name="category" id="category">'), 1)
            self.assertEqual(html.count('<select name="state" id="state">'), 1)
            self.assertIn('<option value="investigate">', html)
            self.assertNotIn("state=investigate#optimization-worklist", html)
            self.assertNotIn("category=remove_override#optimization-worklist", html)
            self.assertIn("Check source", html)
            self.assertIn("Preview blocked", html)
            self.assertIn("Hold:</strong>", html)
            self.assertIn("Check source", html)
            filtered = workspace.assessment({"snapshot": name, "state": "investigate"})
            self.assertEqual(filtered.count('data-bulk-key="'), 1)
            self.assertIn('<option value="investigate" selected>', filtered)

    def test_status_summary_does_not_confuse_blocked_with_review_state(self):
        row = {"category": "remove_override", "next_step": "Evidence blocks preview"}
        result = review_overview([(row, "unused", {"state": "reviewed"})])
        self.assertEqual(result["states"], {"reviewed": 1})
        self.assertEqual(result["categories"]["remove_override"], {"total": 1, "reviewed": 1, "blocked": 1})


    def test_compact_worklist_keeps_all_decision_context(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            html = Workspace(directory).assessment({"snapshot": name})
            self.assertIn('class="compact-review-table"', html)
            for label in ("Copies / records", "Recipients", "Est. reduction",
                          "Preview blocked", "Review finding", "Set status", "How to interpret the counts"):
                self.assertIn(label, html)

    def test_action_first_order_is_deterministic_without_changing_review_keys(self):
        from aruba_central.assessment_overview import prioritized_reviews
        def row(key,state,known,instances,blocked=False):
            return ({"known":known,"instances":instances,"module":"roles","profile":key,
                     "next_step":"Evidence blocks preview" if blocked else "Review"},key,{"state":state})
        records=[row("reviewed","reviewed",100,100),row("blocked","open",80,80,True),
                 row("small","open",1,5),row("large","open",10,2),
                 row("investigate","investigate",100,100)]
        self.assertEqual([x[1] for x in prioritized_reviews(records)],
                         ["large","small","blocked","investigate","reviewed"])
        self.assertEqual(records[0][1],"reviewed")

    def test_assessment_retains_named_findings_and_collapses_technical_counts(self):
        from html import escape
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            workspace = Workspace(directory)
            rows = workspace.optimization_worklist(workspace.reviewed_snapshot(name))
            html = workspace.assessment({"snapshot":name})
            self.assertTrue(rows)
            for row in rows:
                shown = ("VLAN " + row["profile"]) if row["module"] == "layer2-vlan" and not str(row["profile"]).startswith("VLAN ") else row["profile"]
                self.assertIn("<strong>"+escape(shown)+"</strong> · ",html)
            self.assertIn('<details class="assessment-diagnostics" id="assessment-evidence" open>',html)
            self.assertIn('<details class="assessment-tools" open>',html)
            self.assertNotIn("Prioritized optimization worklist",html)
            self.assertLess(html.index('id="bulk-review-table"'),html.index("Related optimization worklists"))
            self.assertEqual(html.count('<h1>Configuration assessment</h1>'),1)
            self.assertNotIn('data-sticky-action="true"',html[html.index('class="compact-review-table"'):html.index('class="compact-review-table"')+100])
            self.assertLess(html.index("Related optimization worklists"),html.index("Technical evidence and collection limitations"))
            self.assertIn("Divergent policy variants",html)
            self.assertIn("Evidence gap breakdown",html)
            self.assertIn("Export private report JSON",html)

