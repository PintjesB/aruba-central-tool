import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.entity_search import find_entities
from test_consolidation import fixture


class EntitySearchTests(unittest.TestCase):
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
            # Embedded inspector tables may contain additional rows. Count only
            # direct rows of the outer captured-profile table.
            from html.parser import HTMLParser

            class WorklistRows(HTMLParser):
                def __init__(self):
                    super().__init__()
                    self.depth = 0
                    self.in_worklist = False
                    self.started = False
                    self.finished = False
                    self.body = False
                    self.count = 0

                def handle_starttag(self, tag, attrs):
                    if self.finished:
                        return
                    if not self.in_worklist:
                        self.in_worklist = tag == "section" and dict(attrs).get("id") == "configuration-profile-worklist"
                        return
                    if tag == "table":
                        self.depth += 1
                        self.started = True
                    elif tag == "tbody" and self.depth == 1:
                        self.body = True
                    elif tag == "tr" and self.depth == 1 and self.body:
                        self.count += 1

                def handle_endtag(self, tag):
                    if self.in_worklist and not self.started and tag == "section":
                        self.in_worklist = False
                    if not self.started or self.finished:
                        return
                    if tag == "tbody" and self.depth == 1:
                        self.body = False
                    elif tag == "table":
                        self.depth -= 1
                        self.finished = self.depth == 0

            parser = WorklistRows()
            parser.feed(detail)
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
