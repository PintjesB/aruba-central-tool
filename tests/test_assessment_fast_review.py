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
    def test_scaled_desktop_finding_actions_remain_visible_and_keyboard_operable(self):
        from playwright.sync_api import expect
        from test_toolbox_visual_audit import audit_browser, populated_states

        audit_content = json.dumps(populated_states()[0]).encode()
        self.path.write_bytes(audit_content)

        with served(self.workspace) as root, sync_playwright() as pw:
            browser = audit_browser(pw)
            tab = browser.new_page(viewport={"width": 911, "height": 620}, device_scale_factor=1.5)
            try:
                self.assertEqual(tab.goto(root + "assessment?" + urlencode({"snapshot": self.name})).status, 200)
                grid = tab.locator("#bulk-review-table")
                row = grid.locator("tbody tr:visible").first
                status = row.get_by_role("button", name="Open", exact=True)
                action = row.get_by_role("link", name="Review finding", exact=True)
                sorter = tab.get_by_role("combobox", name="Sort records")
                for width, card in ((911, True), (821, True), (820, True), (1152, True), (1280, False), (1536, False), (320, True)):
                    with self.subTest(width=width):
                        tab.set_viewport_size({"width": width, "height": 620})
                        self.assertEqual(row.evaluate("e => getComputedStyle(e).display === 'grid'"), card)
                        self.assertEqual(sorter.is_visible(), card)
                        tab.wait_for_function("""card => {
                            const button = document.querySelector('#bulk-review-table thead button[data-sort-column]');
                            return button.tabIndex === (card ? -1 : 0);
                        }""", arg=card, timeout=2500)
                        geometry = status.evaluate("""el => {
                            const range = document.createRange();
                            range.selectNodeContents(el.firstChild);
                            const r = el.closest('.table-scroll').getBoundingClientRect();
                            const n = el.getBoundingClientRect();
                            return [new Set([...range.getClientRects()].filter(a => a.width > 0).map(a => a.y)).size,
                                    n.right <= r.right + 1];
                        }""")
                        self.assertEqual(geometry, [1, True])
                        self.assertTrue(action.evaluate("""el => el.getBoundingClientRect().right <=
                            el.closest('.table-scroll').getBoundingClientRect().right + 1"""))
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 1)
                tab.set_viewport_size({"width": 1152, "height": 620})
                menu = tab.get_by_role("button", name="Toggle navigation")
                header = grid.locator("thead button[data-sort-column]").first
                menu.click()
                expect(row).to_have_css("display", "table-row")
                expect(header).not_to_have_attribute("tabindex", "-1")
                menu.click()
                expect(row).to_have_css("display", "grid")
                expect(header).to_have_attribute("tabindex", "-1")
                tab.set_viewport_size({"width": 1280, "height": 620})
                expect(header).not_to_have_attribute("tabindex", "-1")
                header.focus()
                expect(header).to_be_focused()
                tab.set_viewport_size({"width": 911, "height": 620})
                expect(sorter).to_be_focused(timeout=1800)
                status.focus()
                tab.keyboard.press("Enter")
                self.assertTrue(tab.get_by_role("dialog", name="Set status").is_visible())
                tab.keyboard.press("Escape")
                self.assertTrue(status.evaluate("el => el === document.activeElement"))
                self.assertEqual(audit_content, self.path.read_bytes())
            finally:
                browser.close()

    @unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
    def test_card_toolbar_order_matches_tab_order_before_and_after_selection(self):
        from playwright.sync_api import expect
        from test_toolbox_visual_audit import audit_browser, populated_states

        audit_content = json.dumps(populated_states()[0]).encode()
        self.path.write_bytes(audit_content)
        with served(self.workspace) as root, sync_playwright() as pw:
            browser = audit_browser(pw)
            tab = browser.new_page(viewport={"width": 911, "height": 620})
            try:
                for width in (911, 390):
                    with self.subTest(width=width):
                        tab.set_viewport_size({"width": width, "height": 620})
                        self.assertEqual(tab.goto(root + "assessment?" + urlencode({"snapshot": self.name})).status, 200)
                        grid = tab.locator("#bulk-review-table")
                        search = grid.get_by_role("searchbox", name="Search", exact=True)
                        select_page = grid.get_by_role("button", name="Select visible page")
                        csv = grid.get_by_role("button", name="Export filtered CSV")
                        first = grid.locator("tbody tr:visible").first
                        check = first.get_by_role("checkbox")
                        search.focus()
                        for control in (select_page, csv, check):
                            tab.keyboard.press("Tab")
                            expect(control).to_be_focused()
                        self.assertLessEqual(csv.bounding_box()["y"], check.bounding_box()["y"])
                        tab.keyboard.press("Space")
                        expect(check).to_be_checked()
                        expect(check).to_be_focused()
                        bulk = grid.locator("#bulk-review-controls")
                        bulk_box = bulk.bounding_box()
                        self.assertLessEqual(csv.bounding_box()["y"], bulk_box["y"])
                        self.assertLessEqual(bulk_box["y"] + bulk_box["height"], first.bounding_box()["y"] + 1)
                        tab.set_viewport_size({"width": 1280, "height": 620})
                        expect(check).to_be_checked()
                self.assertEqual(audit_content, self.path.read_bytes())
            finally:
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

