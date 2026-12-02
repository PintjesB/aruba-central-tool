import unittest
from aruba_central.practical_review_view import command, qualified_device_choices, powershell_literal
from test_configuration_history import snapshot


class PracticalReviewTests(unittest.TestCase):
    def test_command_exact_scope_and_literal_paths(self):
        cmd = command("C:/A's `$(test)", "capture.json", "device", "ACCESS_SWITCH", "3", "layer2-vlan")
        self.assertIn("'C:/A''s `$(test)'", cmd)
        self.assertIn("--scope '3' --module 'layer2-vlan'", cmd)
        self.assertIn("--get-budget 150", cmd)
        self.assertIn("--operational", cmd)
        self.assertNotIn("--operational", command("local", "capture.json", "device", "CAMPUS_AP", "3", "roles"))
        self.assertIn("--pick-client", command("local", "capture.json", "client", "ACCESS_SWITCH", "3"))
        self.assertIn("--preview $preview", command("local", "capture.json", "migration"))
        self.assertNotIn("--apply", cmd)
    def test_choices_exclude_duplicate_and_invalid_scopes(self):
        bundle = snapshot()
        self.assertEqual(len(qualified_device_choices(bundle)["ACCESS_SWITCH"]), 3)
        scopes = bundle["results"]["ACCESS_SWITCH"]["scopes"]
        scopes.append(dict(scopes[2]))
        self.assertNotIn("3", dict(qualified_device_choices(bundle)["ACCESS_SWITCH"]))
    def test_guided_page_requires_selection(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(snapshot()))
            w = Workspace(directory)
            base = {"snapshot": name, "mode": "practical"}
            initial = w.scopes(base)
            self.assertIn("Select the required captured context", initial)
            self.assertNotIn('name="review_report"', initial)
            result = w.scopes({**base, "practical_task": "result"})
            self.assertIn('name="review_report"', result)
            self.assertNotIn('data-scope-filters=', result)
            self.assertNotIn("Run bounded review locally", result)
            with self.assertRaises(ValueError):
                w.scopes({**base, "practical_task": "invalid"})
            html = w.scopes({**base, "persona": "ACCESS_SWITCH", "scope": "3", "module": "layer2-vlan"})
            self.assertIn("Run bounded review locally", html)
            self.assertIn("--get-budget 150", html)
            with self.assertRaises(ValueError):
                w.scopes({**base, "persona": "ACCESS_SWITCH", "scope": "999"})


    def test_explicit_report_selection_and_private_data_boundaries(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from aruba_central.review_dispositions import snapshot_binding
        from aruba_central.practical_result_review import read_result
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            name = "config-audit-example.json"
            (root/name).write_text(json.dumps(snapshot()))
            w = Workspace(directory)
            binding = snapshot_binding(w, name, w.reviewed_snapshot(name))
            report_name = "central-device-20261130-120000.json"
            report = {"schema": 1, "kind": "private_targeted_device_review", "central_mutations": 0,
                      "logical_get_attempts": 14, "budget_exhausted": False, "baseline_snapshot_binding": binding,
                      "records": [{"module": "layer2-vlan",
                                  "local": {"after_status": "list_parsed", "observed_profiles": 1,
                                            "count_confirmed": True, "changes": ["PRIVATE-BODY"]},
                                  "effective": {"after_status": "list_parsed", "observed_profiles": 1}}]}
            (root/report_name).write_text(json.dumps(report))
            html = w.scopes({"snapshot": name, "mode": "practical", "review_report": report_name})
            self.assertNotIn("Run bounded review locally", html)
            self.assertIn("Snapshot binding", html)
            self.assertIn("Matched", html)
            self.assertIn("1 profiles; count confirmed", html)
            self.assertNotIn("PRIVATE-BODY", html)
            with self.assertRaises(ValueError):
                read_result(root, "device", "../" + report_name)


    def test_anonymous_migration_status_and_counts_remain_unbound(self):
        from aruba_central.practical_result_review import summarize_result
        report = {"schema": 1, "kind": "anonymous_live_workflow_acceptance",
                  "central_mutations": 0, "logical_get_attempts": 32, "budget_exhausted": False,
                  "migration": {"status": "selected_collections_unchanged",
                                "counts": {"observed_unchanged": 8, "collection_unqualified": 13}}}
        result = summarize_result(report, "migration", "any-binding")
        self.assertIn(("Workflow status", "selected collections unchanged"), result["rows"])
        self.assertIn(("Collection unqualified", "13"), result["rows"])
        self.assertFalse(result["binding_matches"])
        self.assertFalse(result["safe_to_apply"])

    def test_device_context_options_update_locally(self):
        import json
        import shutil
        import tempfile
        from pathlib import Path
        from urllib.parse import urlencode
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served, sync_playwright
        if not sync_playwright:
            self.skipTest("Browser test dependency unavailable")
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            capture = Path(directory)/name
            capture.write_text(json.dumps(snapshot()))
            original = capture.read_bytes()
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"), args=["--no-sandbox"])
                try:
                    tab = browser.new_page(viewport={"width":1440,"height":900})
                    self.assertEqual(tab.goto(address+"scopes?"+urlencode({"snapshot":name,"mode":"practical"})).status,200)
                    form = tab.locator("form[data-scope-filters]")
                    form.locator('[name="persona"]').select_option("ACCESS_SWITCH")
                    form.locator('[name="scope"]').select_option("3")
                    form.locator('[name="module"]').select_option("layer2-vlan")
                    form.locator('[name="persona"]').select_option("")
                    self.assertEqual(form.locator('[name="scope"]').input_value(),"")
                    self.assertEqual(form.locator('[name="module"]').input_value(),"")
                    form.locator('[name="persona"]').select_option("ACCESS_SWITCH")
                    form.locator('[name="scope"]').select_option("3")
                    form.locator('[name="module"]').select_option("layer2-vlan")
                    form.get_by_role("button",name="Prepare command").click()
                    self.assertIn("--scope '3' --module 'layer2-vlan'",tab.locator("main pre").inner_text())
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(),original)
