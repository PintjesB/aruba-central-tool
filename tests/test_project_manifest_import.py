"""Browser acceptance of private project manifest import."""
import json,shutil,tempfile,unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.combined_optimizer import combined_optimization
from aruba_central.engineering_projects import create_project
from aruba_central.plan_verification_view import plan_form
from test_consolidation import fixture
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright=None

@unittest.skipUnless(sync_playwright,"Browser dependency unavailable")
class ProjectImportTests(unittest.TestCase):
    def test_standalone_and_wrapped_manifest_import(self):
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(fixture()))
            w=Workspace(d)
            manifest=combined_optimization(w,name,w.reviewed_snapshot(name))["manifest"]
            project=create_project(w,"Review","",manifest)
            html=w.assessment({"snapshot":name,"mode":"projects","project":project["id"]})
            self.assertIn("private-project-selection",html)
            self.assertIn("Project preparation",html)
            self.assertIn("Preparation and cleanup sequence",html)
            self.assertIn("private-project-preparation",html)
            self.assertNotIn('id="create-project-form"',html)
            self.assertNotIn('id="portable-template-form"',html)
            create_html=w.assessment({"snapshot":name,"mode":"projects","project_task":"create"})
            browse_html=w.assessment({"snapshot":name,"mode":"projects"})
            self.assertIn("Saved projects",browse_html)
            self.assertNotIn('id="create-project-form"',browse_html)
            self.assertIn('id="portable-template-form"',w.assessment({"snapshot":name,"mode":"projects","project_task":"import"}))
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    view=browser.new_page()
                    for doc in (manifest,{"selection_manifest":manifest}):
                        view.set_content(create_html)
                        view.locator("#project-selection-file").set_input_files({"name":"selection.json","mimeType":"application/json","buffer":json.dumps(doc).encode()})
                        view.wait_for_function("document.querySelector('#project-import-status').textContent.startsWith('Selection loaded')")
                        self.assertEqual(json.loads(view.locator("#create-project-form textarea[name=manifest]").input_value()),manifest)
                    view.set_content(plan_form(w,"/"+w.token+"/",name))
                    view.evaluate("() => { HTMLFormElement.prototype.submit=function(){window.submitted=this.elements.manifest.value;}; }")
                    view.locator("#verification-file").set_input_files({"name":"selection.json","mimeType":"application/json","buffer":json.dumps(manifest).encode()})
                    view.locator('input[name=confirmed]').check()
                    view.locator('#verify-exported-plan button[type=submit]').click()
                    view.wait_for_function("Boolean(window.submitted)")
                    self.assertEqual(json.loads(view.evaluate("window.submitted")),manifest)
                finally:
                    browser.close()
