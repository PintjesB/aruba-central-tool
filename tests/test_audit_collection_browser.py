"""Browser coverage for local reusable audit definitions."""
import json,shutil,tempfile,unittest
from copy import deepcopy
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.local_audit_collections import save_collection
from aruba_central.audit_rule_collection_view import EXAMPLE
from test_consolidation import fixture
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright=None

@unittest.skipUnless(sync_playwright,"Browser dependency unavailable")
class AuditCollectionBrowserTests(unittest.TestCase):
    def test_import_and_compose_saved_definitions(self):
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(fixture()))
            a,b=deepcopy(EXAMPLE),deepcopy(EXAMPLE)
            b["name"]="Other";b["rules"][0]["name"]="Other check"
            b["rules"][0]["expected"]=30
            left,right=save_collection(d,a),save_collection(d,b)
            w=Workspace(d)
            q={"snapshot":name,"mode":"audit-collections"}
            html=w.assessment(q)
            combined=w.assessment({**q,"combine":left+","+right,"combined_name":"Joined"})
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    view=browser.new_page()
                    view.set_default_timeout(5000)
                    view.set_content(html)
                    editor=view.locator("#audit-collection-editor textarea")
                    for doc in (b,{"collection":b,"report":{"private":"ignored"}}):
                        view.locator("#audit-collection-file").set_input_files({"name":"review.json","mimeType":"application/json","buffer":json.dumps(doc).encode()})
                        view.wait_for_function("document.querySelector('#audit-import-status').textContent.startsWith('Collection loaded')")
                        self.assertEqual(json.loads(editor.input_value()),b)
                    view.locator("#audit-collection-file").set_input_files({"name":"bad.json","mimeType":"application/json","buffer":b"not JSON"})
                    view.wait_for_function("document.querySelector('#audit-import-status').textContent.startsWith('Invalid')")
                    self.assertEqual(json.loads(editor.input_value()),b)
                    view.locator("#combine-audit-form button").click()
                    self.assertIn("Choose two to ten",view.locator("#combine-status").inner_text())
                    view.set_content(combined)
                    result=json.loads(editor.input_value())
                    self.assertEqual(result["name"],"Joined")
                    self.assertEqual([r["expected"] for r in result["rules"]],[20,30])
                finally:
                    browser.close()
