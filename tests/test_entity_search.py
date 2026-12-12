import json
import csv
import io
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.entity_search import find_entities
from test_consolidation import fixture


class EntitySearchTests(unittest.TestCase):
    def test_explorer_search_pages_all_matches_and_exports_the_complete_selection(self):
        from aruba_central.workspace_views import explorer_view
        bundle = fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        next(scope for scope in entry["scopes"] if scope["id"] == "3")["name"] = "=Audit scope"
        row = next(view for view in entry["modules"]["layer2-vlan"]["scope_results"] if view["scope"] == "3")
        row["effective_view"]["profiles"] = {
            str(vlan): {"vlan": vlan, "name": f"{'Selected batch' if vlan >= 120 else 'Other profile'} {vlan}"}
            for vlan in range(100, 260)
        }
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle), encoding="utf-8")
            workspace = Workspace(directory)
            query = {"snapshot": name, "persona": "ACCESS_SWITCH", "module": "layer2-vlan",
                     "scope": "3", "view": "all", "q": "selected batch"}
            first = workspace.report(query)
            self.assertIn("Showing 1–100 of 140 matching rows.", first)
            self.assertIn("Selected batch 120", first)
            self.assertNotIn("Selected batch 259", first)
            self.assertNotIn("Other profile 100", first)
            self.assertIn("offset=100", first)
            second = workspace.report({**query, "offset": "100"})
            self.assertIn("Showing 101–140 of 140 matching rows.", second)
            self.assertIn("Selected batch 259", second)
            self.assertNotIn("Selected batch 120", second)
            self.assertIn("identity=259", second)
            content = explorer_view(workspace, {**query, "offset": "100"}, export_csv=True)
            rows = list(csv.reader(io.StringIO(content.removeprefix("\ufeff"))))
            self.assertEqual(rows[0], ["Scope", "Module", "Profile", "Source / state"])
            self.assertEqual(len(rows), 141)
            self.assertTrue(all(row[0] == "'=Audit scope Device" for row in rows[1:]))
            self.assertEqual(rows[-1][2], "259 · Selected batch 259")

    def test_entity_search_deduplicates_saved_and_effective_and_links_exact_identity(self):
        bundle = fixture()
        result = find_entities(bundle, '"Switch A" "Local repeat"', category="profile")
        self.assertTrue(result["rows"])
        vlan = [r for r in result["rows"] if r["module"] == "layer2-vlan"]
        self.assertEqual(len(vlan), 1)
        self.assertEqual(vlan[0]["identity"], "20")
        self.assertEqual(vlan[0]["scope"], "3")
        self.assertIn("Saved and effective", vlan[0]["state"])
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            html = workspace.report({"snapshot": name, "mode": "entities", "q": '"Switch A" "Local repeat"', "entity_category": "profile"})
            self.assertIn("Find devices and profiles", html)
            self.assertIn("identity=20", html)
            self.assertIn("scope=3", html)
            detail = workspace.report({"snapshot": name, "persona": "ACCESS_SWITCH", "scope": "3",
                                        "module": "layer2-vlan", "identity": "20", "view": "all"})
            self.assertIn('id="configuration-profile-worklist"', detail)
            worklist = detail.split('<section id="configuration-profile-worklist">', 1)[1]
            # Embedded inspector tables may contain additional rows. Count only
            # direct rows of the outer captured-profile table.
            from html.parser import HTMLParser

            class WorklistRows(HTMLParser):
                def __init__(self):
                    super().__init__()
                    self.depth = 0
                    self.started = False
                    self.finished = False
                    self.body = False
                    self.count = 0

                def handle_starttag(self, tag, attrs):
                    if self.finished:
                        return
                    if tag == "table":
                        self.depth += 1
                        self.started = True
                    elif tag == "tbody" and self.depth == 1:
                        self.body = True
                    elif tag == "tr" and self.depth == 1 and self.body:
                        self.count += 1

                def handle_endtag(self, tag):
                    if not self.started or self.finished:
                        return
                    if tag == "tbody" and self.depth == 1:
                        self.body = False
                    elif tag == "table":
                        self.depth -= 1
                        self.finished = self.depth == 0

            parser = WorklistRows()
            parser.feed(worklist)
            self.assertTrue(parser.finished)
            self.assertEqual(parser.count, 1)
            self.assertIn("Exact profile:", detail)
            self.assertIn("20 · Local repeat", detail)
            self.assertNotIn("40 · Exception", detail)
            self.assertIn("mode=entities", workspace.home({"snapshot": name}))

    def test_search_counts_all_types_but_paginates_selected_category(self):
        bundle = fixture()
        result = find_entities(bundle, "Switch", category="device", limit=1)
        # Device function is searchable too: all three captured devices are switches.
        self.assertEqual(result["total"], 3)
        self.assertEqual(len(result["rows"]), 1)
        self.assertGreater(result["counts"]["profile"], 0)
        second = find_entities(bundle, "Switch", category="device", limit=1, offset=1)
        self.assertNotEqual(result["rows"][0]["identity"], second["rows"][0]["identity"])


    def test_saved_and_effective_names_are_both_searchable(self):
        bundle = fixture()
        row = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]
        row["effective_view"]["profiles"]["20"]["name"] = "Effective-only-label"
        result = find_entities(bundle, "Effective-only-label", category="profile")
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(result["rows"][0]["identity"], "20")
        self.assertIn("Effective-only-label", result["rows"][0]["alternate_label"])
