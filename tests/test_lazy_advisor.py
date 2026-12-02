import json
import shutil
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

from aruba_central.config_app import Workspace, handler_for
from test_consolidation import fixture

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class LazyAdvisorTests(unittest.TestCase):
    def test_remote_evidence_keeps_selection_and_rejects_replaced_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            path = Path(directory) / name
            path.write_text(json.dumps(fixture()))
            workspace = Workspace(directory)
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            root = f"http://127.0.0.1:{server.server_port}/{workspace.token}/"
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"), args=["--no-sandbox"])
                    try:
                        tab = browser.new_page()
                        errors = []
                        tab.on("pageerror", lambda exc: errors.append(str(exc)))
                        response = tab.goto(root + "advisor?" + urlencode({"snapshot": name, "finding": "promote_local"}))
                        self.assertEqual(response.status, 200)
                        row = tab.locator('#advisor-table tr[data-action="promote_local"]:visible').first
                        row.locator(".choose").check()
                        button = row.locator("[data-inspect-url]")
                        endpoint = button.get_attribute("data-inspect-url")
                        self.assertNotIn("Configuration comparison</summary>", response.text())
                        # Simulate a transient failure of the existing local evidence URL.
                        pattern = "**/advisor?**"
                        def unavailable(route):
                            route.fulfill(status=503, content_type="text/plain", body="Temporary local failure")
                        tab.route(pattern, unavailable)
                        button.click()
                        alert = tab.locator("#workspace-inspector-body [role=alert]")
                        alert.wait_for()
                        retry = tab.get_by_role("button", name="Retry evidence", exact=True)
                        self.assertTrue(retry.is_visible())
                        self.assertTrue(retry.evaluate("el=>document.activeElement===el"))
                        tab.unroute(pattern, unavailable)
                        retry.press("Enter")
                        comparison = tab.locator("#workspace-inspector-body > details.evidence-disclosure").filter(has=tab.locator("summary", has_text="Configuration comparison"))
                        comparison.locator(":scope > summary").wait_for()
                        self.assertEqual(comparison.get_attribute("open"), "")
                        dependencies = tab.locator("#workspace-inspector-body > details.evidence-disclosure").filter(has=tab.locator("summary", has_text="Dependencies and impact"))
                        self.assertIsNone(dependencies.get_attribute("open"))
                        dependencies.locator(":scope > summary").click()
                        self.assertIn("effective consumer device/function pairs", dependencies.inner_text())
                        tab.locator("#workspace-close").click()
                        self.assertTrue(row.locator(".choose").is_checked())
                        path.write_text(path.read_text() + " ")
                        self.assertEqual(tab.request.get(f"http://127.0.0.1:{server.server_port}" + endpoint).status, 400)
                        button.click()
                        tab.locator("#workspace-inspector-body [role=alert]").wait_for()
                        self.assertIn("reopen the worklist", tab.locator("#workspace-inspector-body").inner_text())
                        self.assertEqual(tab.get_by_role("button", name="Retry evidence", exact=True).count(), 0)
                        tab.keyboard.press("Escape")
                        self.assertTrue(row.locator(".choose").is_checked())
                        tab.wait_for_function("document.activeElement?.hasAttribute('data-inspect')")
                        self.assertEqual(errors, [])
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
