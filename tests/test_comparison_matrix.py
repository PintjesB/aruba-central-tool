import json
import tempfile
import unittest
from pathlib import Path

from aruba_central.comparison_matrix import comparison_matrix
from aruba_central.config_app import Workspace
from test_consolidation import fixture


class ComparisonMatrixTests(unittest.TestCase):
    def test_missing_fields_and_unqualified_reads_not_equal_to_explicit_values(self):
        bundle = fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        data = entry["modules"]["layer2-vlan"]["scope_results"]
        data[0]["effective_view"]["profiles"]["10"]["enable"] = False
        data[1]["effective_view"]["profiles"]["10"]["enable"] = None
        data[3]["effective_view"]["profiles"].pop("10")
        data[3]["effective_view"]["count_confirmed"] = True
        matrix = comparison_matrix(bundle, "ACCESS_SWITCH", "layer2-vlan", "10", ["1", "2", "3", "4", "5"])
        rows = {row["field"]: row for row in matrix["rows"]}
        self.assertEqual([c["state"] for c in rows["enable"]["cells"]],
                         ["observed", "observed", "not_returned", "confirmed_absent", "unqualified"])
        self.assertIs(rows["enable"]["cells"][0]["value"], False)
        self.assertIsNone(rows["enable"]["cells"][1]["value"])
        self.assertEqual(rows["enable"]["state"], "different")
        self.assertFalse(matrix["safe_to_apply"])
        with self.assertRaises(ValueError):
            comparison_matrix(bundle, "ACCESS_SWITCH", "layer2-vlan", "10", ["1", "1"])
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            html = workspace.comparison({"snapshot": name, "mode": "matrix", "persona": "ACCESS_SWITCH",
                                         "module": "layer2-vlan", "identity": "10", "scope1": "1", "scope2": "2"})
            self.assertIn("Compare several scopes", html)
            self.assertIn('name="identity"', html)
            self.assertIn("Observed values differ", html)
            self.assertIn("Global / Global", html)
            self.assertIn("Site / Site", html)

    def test_profile_suggestions_and_difference_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            workspace = Workspace(directory)
            query = {"snapshot": name, "mode": "matrix", "persona": "ACCESS_SWITCH",
                     "module": "layer2-vlan", "scope1": "1", "scope2": "2"}
            html = workspace.comparison(query)
            self.assertIn('<select name="identity"', html)
            self.assertIn('<option value="10">10</option>', html)
            html = workspace.comparison({**query, "identity": "10", "fields": "differences"})
            self.assertIn("Show all fields", html)
            self.assertIn("Comparison summary", html)
            self.assertNotIn(">Observed values match<", html)
            self.assertIn("Profile evidence", html)


    def test_nested_comparison_preserves_list_order_and_type_conflicts(self):
        bundle = fixture()
        data = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        first = data[0]["effective_view"]["profiles"]["10"]
        second = data[1]["effective_view"]["profiles"]["10"]
        first.update({"settings": {"flag": False, "a/b": 1, "only-first": True},
                      "ordered": ["a", "b"], "shape": {"a": 1}})
        second.update({"settings": {"flag": 0, "a/b": 1}, "ordered": ["b", "a"], "shape": None})
        result = comparison_matrix(bundle, "ACCESS_SWITCH", "layer2-vlan", "10", ["1", "2"], depth="nested")
        rows = {r["field"]: r for r in result["rows"]}
        self.assertEqual(rows["/settings/flag"]["state"], "different")
        self.assertEqual(rows["/settings/a~1b"]["state"], "matching")
        self.assertEqual(rows["/settings/only-first"]["cells"][1]["state"], "not_returned")
        self.assertEqual(rows["/ordered"]["state"], "different")
        self.assertEqual(rows["/shape"]["state"], "different")
        self.assertNotIn("/shape/a", rows)
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            html = Workspace(directory).comparison({"snapshot": name, "mode": "matrix", "persona": "ACCESS_SWITCH",
                "module": "layer2-vlan", "identity": "10", "scope1": "1", "scope2": "2", "depth": "nested"})
            self.assertIn("Show top-level settings", html)
            self.assertIn("JSON Pointer", html)


    def test_http_five_scope_nested_differences_link(self):
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from urllib.parse import urlencode
        from urllib.request import urlopen
        from urllib.error import HTTPError
        from aruba_central.config_app import handler_for
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            workspace = Workspace(directory)
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            root = f"http://127.0.0.1:{server.server_port}/{workspace.token}/compare?"
            params = {"snapshot": name, "mode": "matrix", "persona": "ACCESS_SWITCH",
                      "module": "layer2-vlan", "identity": "10", "view": "effective",
                      "depth": "nested", "fields": "differences",
                      **{f"scope{i}": str(i) for i in range(1, 6)}}
            self.assertEqual(len(params), 13)
            try:
                with urlopen(root + urlencode(params), timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    html = response.read().decode()
                self.assertIn("Show all fields", html)
                self.assertIn("Show top-level settings", html)
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(root + urlencode({**params, **{f"extra{i}": "1" for i in range(4)}}), timeout=5)
                self.assertEqual(ctx.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


    def test_independent_profile_conflict_and_direct_only_are_not_qualified_matches(self):
        bundle = fixture()
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {
            "1": {"layer2-vlan": {"10": {"effective": {"status": "identity_observed",
                                                        "profile": {"vlan": 10, "name": "Conflicting"}}}}},
            "5": {"layer2-vlan": {"10": {"effective": {"status": "identity_observed",
                                                        "profile": {"vlan": 10, "name": "Direct only"}}}}}}}}
        result = comparison_matrix(bundle, "ACCESS_SWITCH", "layer2-vlan", "10", ["1", "3", "5"])
        self.assertEqual([col["state"] for col in result["columns"]],
                         ["individual_conflict", "observed", "individual_only"])
        self.assertTrue(all(row["state"] == "unqualified" for row in result["rows"]))
        self.assertEqual(result["columns"][0]["collection_body"]["name"], "Shared")
        self.assertEqual(result["columns"][0]["individual_body"]["name"], "Conflicting")
        self.assertFalse(result["safe_to_apply"])
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            html = Workspace(directory).comparison({"snapshot": name, "mode": "matrix",
                "persona": "ACCESS_SWITCH", "module": "layer2-vlan", "identity": "10",
                "scope1": "1", "scope2": "3", "scope3": "5"})
            self.assertIn("Independent profile evidence", html)
            self.assertIn("Conflicting profile evidence", html)
            self.assertIn("Captured individual body", html)
            self.assertIn("Direct only", html)

    def test_duplicate_scope_view_is_not_arbitrarily_selected(self):
        bundle = fixture()
        rows = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        rows.append(rows[0])
        result = comparison_matrix(bundle, "ACCESS_SWITCH", "layer2-vlan", "10", ["1", "3"])
        self.assertEqual(result["columns"][0]["state"], "ambiguous_collection")
        self.assertEqual(result["columns"][0]["collection_records"], 2)
        self.assertTrue(all(row["state"] == "unqualified" for row in result["rows"]))


    def test_optional_scope_controls_and_submitted_result_preserve_selection(self):
        from test_management_workbench_browser import served, sync_playwright
        from test_toolbox_visual_audit import audit_browser
        from urllib.parse import urlencode
        if not sync_playwright:
            self.skipTest("Browser test dependency unavailable")
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            capture = Path(directory) / name
            capture.write_text(json.dumps(fixture()))
            original = capture.read_bytes()
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width":1280,"height":720})
                    query = {"snapshot":name,"mode":"matrix","persona":"ACCESS_SWITCH",
                             "module":"layer2-vlan","scope1":"1","scope2":"2"}
                    self.assertEqual(tab.goto(address+"compare?"+urlencode(query)).status,200)
                    extra = tab.locator("details.secondary-review-filters")
                    self.assertTrue(extra.is_visible())
                    self.assertFalse(tab.locator("select[name=scope3]").is_visible())
                    extra.locator("summary").click()
                    tab.locator("select[name=scope3]").select_option("3")
                    tab.locator("select[name=identity]").select_option("10")
                    tab.get_by_role("button",name="Compare scopes",exact=True).click()
                    tab.get_by_role("heading",name="Profile comparison: 10").wait_for()
                    editor = tab.locator("details#matrix-comparison-selection")
                    self.assertFalse(editor.locator("form").is_visible())
                    editor.locator(":scope > summary").click()
                    self.assertTrue(editor.locator("form").is_visible())
                    self.assertTrue(extra.evaluate("el=>el.open"))
                    for slot,value in ((1,"1"),(2,"2"),(3,"3"),(4,""),(5,"")):
                        self.assertEqual(tab.locator(f"select[name=scope{slot}]").input_value(),value)
                    self.assertEqual(tab.locator("select[name=identity]").input_value(),"10")
                    self.assertEqual(tab.evaluate("new FormData(document.querySelector('#matrix-comparison-selection form')).get('scope3')"),"3")
                    tab.get_by_role("link",name="Hide matching fields").click()
                    self.assertTrue(tab.get_by_role("link",name="Show all fields").is_visible())
                    self.assertEqual(tab.locator("select[name=scope3]").input_value(),"3")
                    self.assertEqual(capture.read_bytes(),original)
                finally:
                    browser.close()
