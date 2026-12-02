"""Exercise compact selectors and worklists with larger synthetic datasets."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from aruba_central.config_app import Workspace
from test_management_workbench_browser import served, sync_playwright
from test_toolbox_visual_audit import synthetic_bundle


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class LargeWorkbenchBrowserTests(unittest.TestCase):
    def test_large_inventory_and_assignment_selection(self):
        bundle = synthetic_bundle()
        entry = bundle["results"]["ACCESS_SWITCH"]
        for i in range(100, 166):
            entry["scopes"].append({"id":str(i), "kind":"device",
                "name":"Repeated name" if i in (100,101) else f"Synthetic switch {i}",
                "metadata":{"deviceGroupId":60}})
        roles=bundle["library"]["modules"]["roles"]["profiles"]
        roles.update({f"synthetic-role-{i:02d}":{"name":f"synthetic-role-{i:02d}"} for i in range(48)})
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-large-synthetic.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    for width in (1440,390):
                        tab=browser.new_page(viewport={"width":width,"height":900})
                        tab.set_default_timeout(5000)
                        errors=[]
                        tab.on("pageerror",lambda exc:errors.append(str(exc)))
                        def go(route, **query):
                            self.assertEqual(tab.goto(address+route+"?"+urlencode({"snapshot":name,**query})).status,200)
                        go("scopes",persona="ACCESS_SWITCH",kind="device")
                        grid=tab.locator("[data-paginated]").first
                        self.assertGreater(grid.locator("tbody tr").count(),60)
                        self.assertTrue(grid.evaluate("el=>el.hasAttribute('data-long-grid')"))
                        grid.locator("[data-table-search]").fill("Synthetic switch 165")
                        self.assertEqual(grid.locator("tbody tr:visible").count(),1)
                        grid.get_by_role("button",name="Clear table search").click()
                        self.assertEqual(grid.locator("tbody tr:visible").count(),30)
                        go("assignments",mode="batch",persona="ACCESS_SWITCH")
                        profile=tab.get_by_role("group",name="Library profiles",exact=True)
                        scopes=tab.get_by_role("group",name="Common destinations",exact=True)
                        profile.locator("[data-choice-search]").fill("synthetic-role")
                        for i in range(12):
                            profile.get_by_role("checkbox",name=f"roles / synthetic-role-{i:02d}",exact=True).check()
                        self.assertEqual(tab.locator("#batch-selection-count").inner_text(),"12 / 12 selected")
                        self.assertTrue(profile.get_by_role("checkbox",name="roles / synthetic-role-12",exact=True).is_disabled())
                        profile.get_by_role("checkbox",name="roles / synthetic-role-00",exact=True).uncheck()
                        self.assertTrue(profile.get_by_role("checkbox",name="roles / synthetic-role-12",exact=True).is_enabled())
                        profile.get_by_role("checkbox",name="roles / synthetic-role-12",exact=True).check()
                        profile.get_by_role("checkbox",name="Selected only").check()
                        self.assertEqual(profile.locator("[data-choice-row]:visible").count(),12)
                        scopes.locator("[data-choice-search]").fill("Repeated name")
                        self.assertEqual(scopes.locator("[data-choice-row]:visible").count(),2)
                        self.assertTrue(scopes.get_by_text("Repeated name (100)",exact=True).is_visible())
                        self.assertTrue(scopes.get_by_text("Repeated name (101)",exact=True).is_visible())
                        scopes.get_by_role("checkbox",name="Select Repeated name (100)",exact=True).check()
                        scopes.locator("[data-choice-search]").fill("165")
                        scopes.locator('[data-batch-target="165"]').check()
                        self.assertEqual(set(tab.locator("#batch-targets").input_value().split(",")),{"100","165"})
                        self.assertTrue(tab.get_by_role("button",name="Review selected profiles and scopes",exact=True).is_enabled())
                        self.assertEqual(len(json.loads(tab.locator("#batch-profiles").input_value())),12)
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                        self.assertEqual(errors,[])
                        tab.close()
                finally:
                    browser.close()


    def test_large_comparison_search_paging_export_and_recovery(self):
        import csv

        bundle = synthetic_bundle()
        records = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        for sid, label in (("3", "Reference"), ("4", "Comparison")):
            row = next(row for row in records if row["scope"] == sid)
            row["effective_view"] = {
                "status": "list_parsed", "count_confirmed": True,
                "profiles": {str(i): {"vlan": i, "name": f"{label} VLAN {i}"}
                             for i in range(2000, 2140)},
            }
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-large-comparison.json"
            capture = Path(directory) / name
            capture.write_text(json.dumps(bundle))
            original = capture.read_bytes()
            query = urlencode({"snapshot": name, "persona": "ACCESS_SWITCH",
                               "left": "3", "right": "4", "module": "layer2-vlan"})
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
                    args=["--no-sandbox"])
                try:
                    for width in (1440, 390):
                        with self.subTest(width=width):
                            tab = browser.new_page(viewport={"width": width, "height": 900},
                                                   accept_downloads=True)
                            tab.set_default_timeout(5000)
                            errors = []
                            tab.on("pageerror", lambda exc: errors.append(str(exc)))
                            self.assertEqual(tab.goto(address + "compare?" + query).status, 200)
                            grid = tab.locator("#comparison-findings > .data-grid")
                            rows = grid.locator(":scope > .table-scroll > table > tbody > tr")
                            search = grid.locator("[data-table-search]")
                            export = grid.locator("[data-export-csv]")
                            self.assertEqual(rows.count(), 140)
                            self.assertEqual(grid.locator(":scope > .table-scroll > table > tbody > tr:visible").count(), 30)
                            self.assertEqual(grid.locator("[data-page]").inner_text(), "Page 1 / 5")
                            grid.get_by_role("button", name="Next page").click()
                            self.assertEqual(grid.locator("[data-page]").inner_text(), "Page 2 / 5")
                            search.fill("21")
                            self.assertEqual(grid.locator("[data-table-count]").inner_text(), "41 of 140 records")
                            self.assertEqual(grid.locator("[data-page]").inner_text(), "Page 1 / 2")
                            grid.get_by_role("button", name="Next page").click()
                            self.assertEqual(grid.locator(":scope > .table-scroll > table > tbody > tr:visible").count(), 11)
                            # Export includes all matching records, not just the visible page.
                            with tab.expect_download() as downloaded:
                                export.click()
                            with open(downloaded.value.path(), encoding="utf-8-sig", newline="") as stream:
                                exported = list(csv.reader(stream))
                            self.assertEqual(len(exported), 42)
                            self.assertEqual({row[1][:4] for row in exported[1:]},
                                             {"2021", *(str(i) for i in range(2100, 2140))})
                            search.fill("no-such-profile")
                            self.assertTrue(grid.locator("[data-table-empty]").is_visible())
                            self.assertTrue(export.is_disabled())
                            search.press("Escape")
                            self.assertEqual(search.input_value(), "")
                            self.assertEqual(grid.locator(":scope > .table-scroll > table > tbody > tr:visible").count(), 30)
                            search.fill("2139")
                            self.assertEqual(grid.locator(":scope > .table-scroll > table > tbody > tr:visible").count(), 1)
                            inspect = grid.locator(":scope > .table-scroll > table > tbody > tr:visible").locator("[data-inspect]")
                            inspect.focus()
                            inspect.press("Enter")
                            self.assertTrue(tab.locator("dialog.inspector[open]").is_visible())
                            tab.keyboard.press("Escape")
                            self.assertFalse(tab.locator("dialog.inspector[open]").count())
                            tab.wait_for_function("document.activeElement?.hasAttribute('data-inspect')")
                            tab.reload()
                            self.assertEqual(search.input_value(), "2139")
                            self.assertEqual(grid.locator(":scope > .table-scroll > table > tbody > tr:visible").count(), 1)
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 2)
                            self.assertEqual(errors, [])
                            output = os.environ.get("CENTRAL_UI_PREVIEW_DIR")
                            if output:
                                preview = Path(output) / "large-workbench"
                                preview.mkdir(parents=True, exist_ok=True)
                                search.fill("")
                                tab.screenshot(path=str(preview / f"comparison-{width}-light.png"),
                                               animations="disabled")
                                tab.evaluate("document.documentElement.dataset.theme='dark'")
                                tab.screenshot(path=str(preview / f"comparison-{width}-dark.png"),
                                               animations="disabled")
                            if width == 1440:
                                search.fill("")
                                for wide, height in ((1280, 720), (1920, 1080), (2560, 1440)):
                                    tab.set_viewport_size({"width": wide, "height": height})
                                    for theme in ("light", "dark"):
                                        tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme", theme)
                                        tab.evaluate("window.scrollTo(0,0)")
                                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), wide + 2)
                                        self.assertTrue(grid.is_visible())
                                        self.assertTrue(search.is_visible())
                                        if output:
                                            tab.screenshot(path=str(preview / f"comparison-{wide}-{height}-{theme}.png"),
                                                           animations="disabled")
                                tab.emulate_media(forced_colors="active", reduced_motion="reduce")
                                self.assertTrue(tab.evaluate("matchMedia('(forced-colors: active)').matches"))
                                self.assertTrue(tab.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches"))
                                search.focus()
                                self.assertTrue(search.evaluate("el=>document.activeElement===el"))
                                search.fill("2139")
                                self.assertEqual(grid.locator(":scope > .table-scroll > table > tbody > tr:visible").count(), 1)
                                if output:
                                    tab.screenshot(path=str(preview / "comparison-forced-colors.png"),
                                                   animations="disabled")
                            self.assertEqual(errors, [])
                            tab.close()
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(), original)


    def test_large_coverage_distinguishes_observations_from_gap_groups(self):
        bundle = synthetic_bundle()
        entry = bundle["results"]["ACCESS_SWITCH"]
        records = entry["modules"]["layer2-vlan"]["scope_results"]
        for i in range(1000, 1120):
            sid = str(i)
            entry["scopes"].append({"id": sid, "kind": "device",
                                    "name": f"Synthetic switch {sid}"})
            records.append({
                "scope": sid, "scope_kind": "device",
                "local_view": {"status": "list_parsed", "profiles": {}, "count_confirmed": True},
                "effective_view": {"status": "request_rejected", "profiles": {},
                                   "http_error": 400 if i < 1080 else 503},
            })
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-large-coverage.json"
            capture = Path(directory) / name
            capture.write_text(json.dumps(bundle))
            original = capture.read_bytes()
            query = urlencode({"snapshot": name, "gap_reason": "HTTP 400"})
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
                    args=["--no-sandbox"])
                try:
                    for width in (1440, 390):
                        with self.subTest(width=width):
                            tab = browser.new_page(viewport={"width": width, "height": 900})
                            tab.set_default_timeout(5000)
                            errors = []
                            tab.on("pageerror", lambda exc: errors.append(str(exc)))
                            self.assertEqual(tab.goto(address + "coverage?" + query).status, 200)
                            gaps = tab.locator("#coverage-gaps")
                            rows = gaps.locator("table > tbody > tr")
                            self.assertEqual(rows.count(), 1)
                            self.assertEqual(rows.first.locator("td").nth(2).text_content(), "HTTP 400")
                            self.assertEqual(rows.first.locator("td").nth(3).text_content(), "80")
                            disclosure = gaps.locator(".gap-reason-filter")
                            self.assertIn("80 observations", disclosure.locator("summary").inner_text())
                            disclosure.locator("summary").click()
                            disclosure.locator('a[href*="gap_reason=HTTP+503"]').click()
                            self.assertEqual(rows.count(), 1)
                            self.assertEqual(rows.first.locator("td").nth(2).text_content(), "HTTP 503")
                            self.assertEqual(rows.first.locator("td").nth(3).text_content(), "40")
                            self.assertIn("40 observations", disclosure.locator("summary").inner_text())
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 2)
                            self.assertEqual(errors, [])
                            tab.close()
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(), original)
