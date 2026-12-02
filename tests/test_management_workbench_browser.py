"""Browser acceptance of local management workbenches using synthetic captures."""
import copy
import json
import shutil
import tempfile
import unittest
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode

from aruba_central.config_app import Workspace, handler_for
from test_group_review import group_fixture

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@contextmanager
def served(workspace):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/{workspace.token}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class ManagementWorkbenchBrowserTests(unittest.TestCase):
    def test_group_and_assignment_review_interactions(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            bundle = group_fixture()
            bundle["results"]["CAMPUS_AP"] = copy.deepcopy(bundle["results"]["ACCESS_SWITCH"])
            bundle["library"]["modules"]["roles"] = {"status": "list_parsed", "profiles": {
                "example": {"name": "example", "vlan-parameters": {"wired-access-vlan-id": 10}}}}
            (Path(directory) / name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address, sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"), args=["--no-sandbox"])
                tab = browser.new_page(viewport={"width": 1440, "height": 900})
                tab.set_default_timeout(5000)
                errors = []
                tab.on("pageerror", lambda exc: errors.append(str(exc)))
                try:
                    def go(route, **query):
                        response = tab.goto(address + route + "?" + urlencode({"snapshot": name, **query}))
                        self.assertEqual(response.status, 200)
                    def layout():
                        for width in (1440, 390):
                            tab.set_viewport_size({"width": width, "height": 900})
                            for theme in ("light", "dark"):
                                tab.evaluate("(theme) => document.documentElement.setAttribute('data-theme', theme)", theme)
                                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 2)
                        tab.set_viewport_size({"width": 1440, "height": 900})
                    go("scopes")
                    self.assertFalse(tab.get_by_role("link", name="Review device groups", exact=True).is_visible())
                    tab.get_by_text("Other inventory tasks",exact=True).click()
                    tab.get_by_role("link", name="Review device groups", exact=True).click()
                    tab.locator('select[name="group"]').select_option("7")
                    self.assertFalse(tab.locator('select[name="device"]').is_visible())
                    tab.locator(".group-planning-options > summary").click()
                    tab.locator('select[name="device"]').select_option("3")
                    tab.locator('input[name="proposed_name"]').fill("Source")
                    tab.get_by_role("button", name="Review group", exact=True).click()
                    self.assertTrue(tab.get_by_role("heading", name="Membership change review").is_visible())
                    self.assertTrue(tab.get_by_text("Observed case-insensitive name collision", exact=False).is_visible())
                    layout()
                    go("assignments")
                    tab.get_by_role("link", name="Plan bulk assignments", exact=True).click()
                    self.assertEqual(tab.locator(".single-placement-form button[type=submit]").count(), 1)
                    self.assertTrue(tab.locator("#single-placement-review").is_disabled())
                    tab.locator('select[name="module"]').select_option("roles")
                    tab.get_by_role("button", name="Load profiles", exact=True).click()
                    self.assertIn("example", tab.locator("#assignment-plan-identities option").evaluate_all("(items)=>items.map(o=>o.value)"))
                    tab.locator('input[name="identity"]').fill("example")
                    tab.locator('[data-assignment-target="6"]').check()
                    tab.locator('[data-assignment-target="7"]').check()
                    self.assertEqual(set(tab.locator("#assignment-plan-targets").input_value().split(",")), {"6", "7"})
                    tab.get_by_role("button", name="Preview selected scopes", exact=True).click()
                    self.assertTrue(tab.get_by_role("heading", name="Recipient review").is_visible())
                    self.assertEqual(tab.locator(".single-placement-form").count(),0)
                    self.assertEqual(tab.locator("main [data-export-csv]").count(),0)
                    self.assertEqual(tab.locator("main .section-index").count(),0)
                    self.assertFalse(tab.get_by_role("heading", name="Destination dependency evidence").is_visible())
                    tab.locator(".assignment-support > summary").click()
                    self.assertTrue(tab.get_by_role("heading", name="Destination dependency evidence").is_visible())
                    tab.get_by_role("link",name="Change selection",exact=True).click()
                    self.assertEqual(tab.locator("[data-placement-results]").count(),0)
                    self.assertTrue(tab.locator('[data-assignment-target="6"]').is_checked())
                    self.assertTrue(tab.locator('[data-assignment-target="7"]').is_checked())
                    layout()
                    tab.locator('select[name="persona"]').select_option("CAMPUS_AP")
                    self.assertEqual(tab.locator("#assignment-plan-targets").input_value(), "")
                    self.assertTrue(tab.locator('[data-assignment-target="6"]').is_disabled())
                    tab.get_by_role("button", name="Load destinations", exact=True).click()
                    self.assertFalse(tab.locator('[data-assignment-target="6"]').is_disabled())
                    tab.locator('select[name="module"]').select_option("layer2-vlan")
                    self.assertEqual(tab.locator('input[name="identity"]').input_value(), "")
                    self.assertEqual(tab.locator("#single-placement-review").inner_text(), "Load profiles")
                    tab.locator('select[name="module"]').select_option("roles")
                    self.assertIn("example", tab.locator("#assignment-plan-identities option").evaluate_all("(items)=>items.map(o=>o.value)"))
                    self.assertTrue(tab.locator("#single-placement-review").is_disabled())
                    go("assignments")
                    tab.get_by_role("link", name="Plan multiple Library profiles", exact=True).click()
                    review = tab.get_by_role("button", name="Review selected profiles and scopes", exact=True)
                    self.assertTrue(review.is_disabled())
                    self.assertLess(review.bounding_box()["y"], tab.locator(".batch-placement-pickers").bounding_box()["y"])
                    tab.get_by_role("checkbox", name="layer2-vlan / 30", exact=True).check()
                    tab.get_by_role("checkbox", name="roles / example", exact=True).check()
                    tab.locator('[data-batch-target="6"]').check()
                    tab.locator('[data-batch-target="7"]').check()
                    self.assertEqual(len(json.loads(tab.locator("#batch-profiles").input_value())), 2)
                    self.assertFalse(tab.locator("#batch-profiles").is_visible())
                    self.assertEqual(tab.locator("#batch-selection-count").inner_text(), "2 / 12 selected")
                    self.assertEqual(tab.locator("#batch-target-count").inner_text(), "2 selected")
                    self.assertTrue(review.is_enabled())
                    search = tab.get_by_role("group", name="Library profiles", exact=True).locator("[data-choice-search]")
                    self.assertGreaterEqual(search.evaluate("el=>parseFloat(getComputedStyle(el).paddingLeft)"), 30)
                    steps = tab.locator(".batch-placement-step")
                    self.assertGreater(steps.nth(1).bounding_box()["x"], steps.nth(0).bounding_box()["x"])
                    self.assertEqual(tab.locator(".batch-placement-step table").count(), 0)
                    picker = tab.get_by_role("group", name="Library profiles", exact=True)
                    picker.locator("[data-choice-search]").fill("employee")
                    self.assertFalse(picker.get_by_role("checkbox", name="layer2-vlan / 30", exact=True).is_visible())
                    picker.locator("[data-choice-search]").fill("")
                    picker.get_by_role("checkbox", name="Selected only").check()
                    self.assertTrue(picker.get_by_role("checkbox", name="layer2-vlan / 30", exact=True).is_visible())
                    self.assertTrue(picker.get_by_role("checkbox", name="roles / example", exact=True).is_visible())
                    self.assertEqual(len(json.loads(tab.locator("#batch-profiles").input_value())), 2)
                    picker.get_by_role("checkbox", name="Selected only").uncheck()
                    tab.set_viewport_size({"width":390,"height":844})
                    self.assertGreater(steps.nth(1).bounding_box()["y"], steps.nth(0).bounding_box()["y"])
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    tab.set_viewport_size({"width":1440,"height":900})
                    tab.get_by_role("button", name="Review selected profiles and scopes", exact=True).click()
                    self.assertTrue(tab.get_by_role("link", name="Inspect full profile review").first.is_visible())
                    self.assertEqual(tab.locator(".batch-placement-form").count(),0)
                    self.assertEqual(tab.locator("main [data-export-csv]").count(),0)
                    self.assertEqual(tab.locator("main .section-index").count(),0)
                    self.assertFalse(tab.get_by_role("heading", name="Candidate dependency review order").is_visible())
                    tab.locator(".assignment-support > summary").click()
                    self.assertTrue(tab.get_by_role("heading", name="Candidate dependency review order").is_visible())
                    tab.get_by_role("link",name="Change selection",exact=True).click()
                    self.assertEqual(tab.locator("[data-placement-results]").count(),0)
                    tab.locator('[data-batch-target="7"]').uncheck()
                    self.assertFalse(tab.get_by_role("link", name="Export private review JSON").is_visible())
                    tab.locator('[data-batch-target="7"]').check()
                    tab.get_by_role("button", name="Review selected profiles and scopes", exact=True).click()
                    self.assertTrue(tab.get_by_role("heading", name="Individual profile reviews").is_visible())
                    layout()
                    tab.get_by_role("link", name="Export private review JSON", exact=True).click()
                    self.assertTrue(tab.get_by_role("button", name="Export private report JSON").is_visible())
                    tab.get_by_role("link", name="Return to review", exact=True).click()
                    tab.get_by_role("link",name="Change selection",exact=True).click()
                    tab.locator('select[name="persona"]').select_option("CAMPUS_AP")
                    self.assertEqual(tab.locator("#batch-targets").input_value(), "")
                    self.assertTrue(tab.locator('[data-batch-target="6"]').is_disabled())
                    self.assertEqual(len(json.loads(tab.locator("#batch-profiles").input_value())), 2)
                    go("scopes", mode="security", persona="ACCESS_SWITCH", device="3")
                    self.assertTrue(tab.get_by_role("heading", name="Switch security evidence", exact=True).is_visible())
                    layout()
                    self.assertEqual(errors, [])
                finally:
                    browser.close()


    def test_wireless_access_workbench_navigation(self):
        from test_wireless_review import fixture
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            with served(Workspace(directory)) as address, sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"), args=["--no-sandbox"])
                tab = browser.new_page(viewport={"width": 1440, "height": 900})
                tab.set_default_timeout(5000)
                errors = []
                tab.on("pageerror", lambda exc: errors.append(str(exc)))
                try:
                    response = tab.goto(address + "scopes?" + urlencode({"snapshot": name}))
                    self.assertEqual(response.status, 200)
                    tab.get_by_text("Other inventory tasks",exact=True).click()
                    tab.get_by_role("link", name="Review wireless access", exact=True).click()
                    tab.locator('select[name="device"]').select_option("1")
                    tab.get_by_role("button", name="Review wireless access", exact=True).click()
                    self.assertTrue(tab.get_by_role("heading", name="SSID configuration evidence").is_visible())
                    self.assertFalse(tab.locator('select[name="body_comparison"]').is_visible())
                    tab.locator(".access-review-filters > summary").click()
                    tab.locator('select[name="body_comparison"]').select_option("different_body")
                    tab.get_by_role("button", name="Review wireless access", exact=True).click()
                    self.assertTrue(tab.get_by_text("Showing 0 of 1 profile observations.", exact=False).is_visible())
                    self.assertEqual(tab.get_by_role("link", name="Inspect SSID", exact=True).count(), 0)
                    self.assertFalse(tab.locator('select[name="body_comparison"]').is_visible())
                    tab.locator(".access-review-filters > summary").click()
                    tab.locator('select[name="body_comparison"]').select_option("effective_only_count_confirmed")
                    tab.locator('select[name="evidence_state"]').select_option("observed")
                    tab.get_by_role("button", name="Review wireless access", exact=True).click()
                    tab.get_by_role("link", name="Inspect SSID", exact=True).click()
                    self.assertEqual(tab.locator('select[name="body_comparison"]').input_value(), "effective_only_count_confirmed")
                    self.assertEqual(tab.locator('select[name="evidence_state"]').input_value(), "observed")
                    self.assertTrue(tab.get_by_role("heading", name="Office · Access configuration").is_visible())
                    for width in (1440, 390):
                        tab.set_viewport_size({"width": width, "height": 900})
                        for theme in ("light", "dark"):
                            tab.evaluate("(theme) => document.documentElement.setAttribute('data-theme', theme)", theme)
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 2)
                    tab.get_by_role("link", name="Trace downstream access dependencies", exact=True).click()
                    self.assertTrue(tab.get_by_role("heading", name="Resolved reference chains").is_visible())
                    self.assertEqual(errors, [])
                finally:
                    browser.close()


    def test_wireless_fleet_variant_comparison_interaction(self):
        from test_wireless_review import fixture
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            with served(Workspace(directory)) as address, sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"), args=["--no-sandbox"])
                try:
                    tab = browser.new_page(viewport={"width": 1440, "height": 900})
                    tab.set_default_timeout(5000)
                    response = tab.goto(address + "scopes?" + urlencode({"snapshot":name,"mode":"wireless","persona":"CAMPUS_AP","fleet_identity":"Office"}))
                    self.assertEqual(response.status,200)
                    tab.locator('select[name="variant_a"]').select_option("1")
                    tab.locator('select[name="variant_b"]').select_option("2")
                    tab.get_by_role("button",name="Compare variants",exact=True).click()
                    self.assertTrue(tab.get_by_text("1 literal field differences.",exact=True).is_visible())
                    self.assertEqual(tab.locator('select[name="variant_a"]').input_value(),"1")
                    self.assertEqual(tab.locator('select[name="variant_b"]').input_value(),"2")
                    self.assertTrue(tab.get_by_role("heading",name="Compare two effective variants").is_visible())
                    for width in (1440,390):
                        tab.set_viewport_size({"width":width,"height":900})
                        for theme in ("light","dark"):
                            tab.evaluate("(theme) => document.documentElement.setAttribute('data-theme', theme)",theme)
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                finally:
                    browser.close()
