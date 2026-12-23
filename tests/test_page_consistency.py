"""Pages outside the menu share the toolbox look and lead somewhere useful."""
import json
import re
import shutil
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from aruba_central.config_app import Workspace
from test_consolidation import fixture
from test_toolbox_visual_audit import served

NAME = "config-audit-example.json"


def workspace(directory, bundle=None):
    (Path(directory) / NAME).write_text(json.dumps(bundle or fixture()))
    return Workspace(directory)


def fetch(address):
    try:
        with urllib.request.urlopen(address) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


class PageConsistencyTests(unittest.TestCase):
    def test_pages_without_a_menu_entry_explain_themselves(self):
        with tempfile.TemporaryDirectory() as directory:
            w = workspace(directory)
            for html in (w.performance_history(), w.live_preview({}),
                         w.assessment({"snapshot": NAME, "mode": "consistency"}),
                         w.assessment({"snapshot": NAME, "mode": "profile-template"}),
                         w.sources({"snapshot": NAME, "mode": "cohort"}),
                         w.scopes({"snapshot": NAME, "mode": "device", "persona": "ACCESS_SWITCH", "device": "3"})):
                self.assertEqual(html.count("<h1>"), 1)
                self.assertRegex(html, r'<p class="page-lead">[^<]+\.</p>')

    def test_empty_workspace_offers_the_next_step_on_every_page(self):
        with tempfile.TemporaryDirectory() as directory:
            w = Workspace(directory)
            for view, heading in ((w.scopes, "Inventory"), (w.coverage, "Coverage"), (w.library, "Library"),
                                  (w.advisor, "Consolidation"), (w.overrides, "Device overrides")):
                html = view({})
                self.assertIn(f"<h1>{heading}</h1>", html)
                self.assertIn(f'<a class="button primary" href="/{w.token}/">Collect a snapshot</a>', html)

    def test_unknown_pages_are_styled_and_an_old_link_never_shows_the_token(self):
        with tempfile.TemporaryDirectory() as directory:
            w = workspace(directory)
            with served(w) as root:
                code, html = fetch(root + "nope")
                self.assertEqual(code, 404)
                self.assertIn("<h1>Page not found</h1>", html)
                self.assertIn('class="sidebar"', html)
                code, html = fetch(root.replace(w.token, "expired"))
                self.assertEqual(code, 404)
                self.assertIn("This link no longer works", html)
                self.assertNotIn(w.token, html)

    def test_assessment_links_only_to_worklists_that_open(self):
        with tempfile.TemporaryDirectory() as directory:
            w = workspace(directory)
            html = w.assessment({"snapshot": NAME})
            self.assertIn("None recorded:", html)
            with served(w) as root:
                links = {link.replace("&amp;", "&") for link in re.findall(r'<a href="([^"]+)">Open worklist</a>', html)}
                self.assertTrue(links)
                for link in links:
                    self.assertEqual(fetch(root.split("/" + w.token)[0] + link)[0], 200, link)

    def test_identity_evidence_can_be_exported(self):
        with tempfile.TemporaryDirectory() as directory:
            w = workspace(directory)
            html = w.assessment({"snapshot": NAME, "mode": "identities"}).replace("&amp;", "&")
            binding = re.search(r'export=1&binding=(\w+)', html)[1]
            html = w.assessment({"snapshot": NAME, "mode": "identities", "export": "1", "binding": binding})
            self.assertIn("&quot;kind&quot;: &quot;identity-collisions&quot;", html)
            self.assertIn("&quot;groups&quot;:", html)

    def test_drift_rows_say_where_a_change_was_captured(self):
        from aruba_central.history_view import change_reach
        group = {"effective_device_count": 2, "saved_scope_count": 0, "higher_effective_count": 1, "library_count": 0}
        self.assertEqual(change_reach(group), "2 devices, 1 site, group or Global read")
        self.assertEqual(change_reach(dict.fromkeys(group, 0)), "Not established")

    def test_customer_chooser_has_no_dead_menu_and_hides_tokens_on_old_links(self):
        import threading
        from http.server import ThreadingHTTPServer
        from aruba_central.customer_workspaces import customer_handler, customer_workspaces
        with tempfile.TemporaryDirectory() as directory:
            folders = [Path(directory, name) for name in ("North", "South")]
            for folder in folders:
                folder.mkdir()
            root, workspaces = customer_workspaces(folders)
            server = ThreadingHTTPServer(("127.0.0.1", 0), customer_handler(root, workspaces))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                address = f"http://127.0.0.1:{server.server_port}"
                code, html = fetch(address + root)
                self.assertEqual(code, 200)
                self.assertIn('class="customer-hub"', html)
                self.assertIn("Pick the customer", html)
                code, html = fetch(address + "/expired/")
                self.assertEqual(code, 404)
                self.assertIn("This link no longer works", html)
                for workspace in workspaces:
                    self.assertNotIn(workspace.token, html)
                self.assertNotIn(root.strip("/"), html)
            finally:
                server.shutdown()
                server.server_close()

    def test_full_report_filters_and_exports_api_codes_in_a_browser(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Browser test dependency unavailable")
        from aruba_central.central_tool import configuration_html
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            html = configuration_html(workspace(directory).reviewed_snapshot(NAME))
            browser = playwright.chromium.launch(
                executable_path=shutil.which("google-chrome") or shutil.which("chromium"), args=["--no-sandbox"])
            try:
                for width in (1440, 390):
                    tab = browser.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
                    errors = []
                    tab.on("pageerror", lambda error: errors.append(str(error)))
                    tab.set_content(html)
                    self.assertEqual(errors, [])
                    self.assertRegex(tab.locator("#count").inner_text(), r"^\d+ profiles?$")
                    self.assertEqual(tab.locator('[aria-pressed="true"]').count(), 1)
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 2)
                    tab.locator('[data-quick="all"]').click()
                    row = tab.locator("tr.finding:visible").first
                    self.assertIn("Access switches", row.inner_text())
                    tab.locator("#query").fill("ACCESS_SWITCH")
                    self.assertGreater(tab.locator("tr.finding:visible").count(), 0)
                    row.locator(".inspect").click()
                    self.assertTrue(tab.locator("#detail").is_visible())
                    tab.locator("#close").click()
                    with tab.expect_download() as download:
                        tab.locator("#export").click()
                    self.assertIn('"ACCESS_SWITCH"', Path(download.value.path()).read_text())
                    tab.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
