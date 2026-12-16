"""Synthetic findings keep fast first paint and exact local review controls."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from aruba_central.config_app import Workspace
from aruba_central.review_dispositions import finding_key, read_disposition, snapshot_binding, update_disposition
from test_consolidation import fixture
from test_management_workbench_browser import served, sync_playwright


def findings_fixture(rows):
    bundle = fixture()
    for scope in bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]:
        if scope["scope"] in ("3", "4"):
            for name in ("local_view", "effective_view"):
                scope[name]["profiles"].update(
                    (str(i), {"vlan": i, "name": f"Office segment {i:04d}"})
                    for i in range(1000, 1000 + rows))
    return bundle


class AssessmentFastReviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.name = "config-audit-example.json"
        self.path = Path(directory.name) / self.name
        self.original = json.dumps(findings_fixture(44)).encode()
        self.path.write_bytes(self.original)
        self.workspace = Workspace(directory.name)

    def test_collection_contains_one_status_form_for_all_findings(self):
        html = self.workspace.assessment({"snapshot": self.name})
        count = html.count("data-bulk-key=")
        self.assertGreater(count, 40)
        self.assertEqual(html.count(f'action="/{self.workspace.token}/review-disposition"'), 1)
        self.assertEqual(html.count('aria-label="Select '), count)
        self.assertEqual(self.path.read_bytes(), self.original)

    @unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
    def test_compact_review_action_stays_on_one_line_without_losing_its_name(self):
        with served(self.workspace) as root, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
            context = browser.new_context(viewport={"width": 320, "height": 720}, color_scheme="dark", service_workers="block")
            context.route("**/*", lambda route: route.continue_() if urlsplit(route.request.url).netloc ==
                          urlsplit(root).netloc else route.abort())
            tab = context.new_page()
            try:
                self.assertEqual(tab.goto(root + "assessment?" + urlencode({"snapshot": self.name})).status, 200)
                row = tab.locator("#bulk-review-table tbody tr:visible").first
                link = row.get_by_role("link", name="Review finding", exact=True)
                lines = link.evaluate("""el => {
                    const range = document.createRange();
                    range.selectNodeContents(el);
                    return new Set([...range.getClientRects()].filter(r => r.width > 0).map(r => Math.round(r.y))).size;
                }""")
                self.assertEqual(lines, 1)
                self.assertEqual(row.locator("td:nth-child(8)").evaluate(
                    "el => getComputedStyle(el,'::before').fontSize"), "12px")
                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), 321)
            finally:
                context.close()
                browser.close()

    @unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
    def test_phone_sorts_without_hidden_focus_and_saves_exact_review(self):
        bundle = self.workspace.reviewed_snapshot(self.name)
        rows = self.workspace.optimization_worklist(bundle)
        binding = snapshot_binding(self.workspace, self.name, bundle)
        scoped = next(r for r in rows if r["profile"] == "1043")
        key = finding_key(binding, scoped)
        contrast_note = 'Preserve "north" & <compare>'
        update_disposition(self.workspace, self.name, key, "investigate", contrast_note)
        with served(self.workspace) as root, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
            context = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
            context.route("**/*", lambda route: route.continue_() if urlsplit(route.request.url).netloc ==
                          urlsplit(root).netloc else route.abort())
            tab = context.new_page()
            tab.set_default_timeout(6000)
            errors = []
            tab.on("pageerror", lambda exc: errors.append(str(exc)))
            try:
                self.assertEqual(tab.goto(root + "assessment?" + urlencode({"snapshot": self.name})).status, 200)
                grid = tab.locator("#bulk-review-table")
                self.assertEqual(grid.locator("tbody tr:visible").count(), 30)
                first_page = grid.locator("tbody tr:visible").first
                sorter = tab.get_by_role("combobox", name="Sort records")
                self.assertTrue(sorter.is_visible())
                self.assertTrue(all(i == -1 for i in grid.locator("thead button").evaluate_all("bs=>bs.map(b=>b.tabIndex)")))
                sorter.select_option(label="Finding (descending)")
                self.assertIn("1043", first_page.inner_text())
                count = grid.locator("[data-table-count]")
                self.assertIn("47 records", count.inner_text())
                inspector = tab.get_by_role("dialog", name="Set status")
                trigger = first_page.get_by_role("button", name="Investigate")
                trigger.focus()
                tab.keyboard.press("Enter")
                self.assertEqual(inspector.get_by_label("Review note").input_value(), contrast_note)
                self.assertEqual(inspector.get_by_label("Review status").input_value(), "investigate")
                self.assertEqual(inspector.locator('input[name="key"]').input_value(), key)
                tab.keyboard.press("Escape")
                self.assertTrue(trigger.evaluate("el=>el===document.activeElement"))
                trigger.click()
                inspector.get_by_label("Review status").select_option("reviewed")
                inspector.get_by_role("button", name="Save review status").click()
                tab.wait_for_url("**/assessment?*")
                self.assertEqual(read_disposition(self.workspace.directory, key)["state"], "reviewed")
                self.assertEqual(read_disposition(self.workspace.directory, key)["note"], contrast_note)
                self.assertEqual(self.path.read_bytes(), self.original)
                self.assertFalse(errors)
                tab.set_viewport_size({"width": 1440, "height": 900})
                tab.wait_for_timeout(120)
                self.assertFalse(sorter.is_visible())
                self.assertTrue(all(i == 0 for i in grid.locator("thead button").evaluate_all("bs=>bs.map(b=>b.tabIndex)")))
            finally:
                browser.close()

