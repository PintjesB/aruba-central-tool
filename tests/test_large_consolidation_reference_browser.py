"""Exercise large consolidation and reference worklists with synthetic captures."""
import csv
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from time import perf_counter
from urllib.parse import urlencode

from aruba_central.config_app import Workspace
from test_consolidation import fixture
from test_management_workbench_browser import served, sync_playwright


def collection(profiles, confirmed=True):
    return {"status": "list_parsed", "count_confirmed": confirmed, "profiles": profiles}


def preview(tab, slug):
    output = os.environ.get("CENTRAL_UI_PREVIEW_DIR")
    if output:
        directory = Path(output) / "large-workbench"
        directory.mkdir(parents=True, exist_ok=True)
        for theme in ("light", "dark"):
            tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme", theme)
            tab.screenshot(path=str(directory / f"{slug}-{theme}.png"), animations="disabled")


def record_metrics(tab, slug, timings):
    """Report aggregate synthetic performance, not tenant data or CI speed claims."""
    output = os.environ.get("CENTRAL_UI_PREVIEW_DIR")
    if not output:
        return
    directory = Path(output) / "large-workbench"
    directory.mkdir(parents=True, exist_ok=True)
    navigation = tab.evaluate("""() => {
        const n=performance.getEntriesByType('navigation')[0];
        return n?{request_to_first_byte_ms:n.responseStart-n.requestStart,
                  response_to_dom_content_loaded_ms:n.domContentLoadedEventEnd-n.responseEnd,
                  total_navigation_ms:n.domContentLoadedEventEnd-n.startTime,
                  dom_nodes:document.querySelectorAll('*').length}:null;
    }""")
    (directory / f"{slug}-performance.json").write_text(json.dumps({
        "synthetic_only": True, "browser_navigation": navigation,
        "driver_action_seconds": timings,
        "timing_scope": "Browser timings include local HTTP and driver overhead; not server CPU or production latency.",
    }, indent=2), encoding="utf-8")


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class LargeConsolidationReferenceBrowserTests(unittest.TestCase):
    def test_consolidation_paging_selection_and_filtered_export(self):
        bundle = fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        profiles = {str(i): {"vlan": i, "name": f"Scale VLAN {i}"} for i in range(2000, 2070)}
        for row in entry["modules"]["layer2-vlan"]["scope_results"]:
            if row["scope"] in ("3", "4"):
                for side in ("local_view", "effective_view"):
                    row[side]["profiles"].update(profiles)
        bundle["library"]["modules"]["layer2-vlan"]["profiles"].update(profiles)
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-scale-consolidation.json"
            capture = Path(directory) / name
            capture.write_text(json.dumps(bundle))
            original = capture.read_bytes()
            query = urlencode({"snapshot": name, "finding": "reuse_library"})
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
                    args=["--no-sandbox"])
                try:
                    for width in (1440, 390):
                        with self.subTest(width=width):
                            tab = browser.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
                            tab.set_default_timeout(10000)
                            errors = []
                            tab.on("pageerror", lambda exc: errors.append(str(exc)))
                            self.assertEqual(tab.goto(address + "advisor?" + query).status, 200)
                            search = tab.locator("#search")
                            rows = tab.locator("#advisor-table > .data-grid > .table-scroll > table > tbody > tr")
                            visible = tab.locator("#advisor-table > .data-grid > .table-scroll > table > tbody > tr:visible")
                            timings = {}
                            started = perf_counter()
                            search.fill("config-audit-scale-consolidation")
                            self.assertTrue(tab.locator("#advisor-empty").is_visible())
                            self.assertTrue(tab.locator("#advisor-export-csv").is_disabled())
                            started = perf_counter()
                            search.fill("Scale VLAN")
                            timings["filter_70"] = perf_counter() - started
                            self.assertIn("70 of ", tab.locator("#visible-count").inner_text())
                            self.assertEqual(visible.count(), 30)
                            self.assertEqual(tab.locator("#advisor-page").inner_text(), "1 / 3")
                            # A page transition must not detach or reinsert the existing rows.
                            tab.evaluate("""() => {
                                const body=document.querySelector('#advisor-table tbody');
                                window.scaleMutations={children:0,hidden:0};
                                window.scaleObserver=new MutationObserver(records=>{
                                    for(const r of records){
                                        if(r.type==='childList')window.scaleMutations.children+=r.addedNodes.length+r.removedNodes.length;
                                        else window.scaleMutations.hidden++;
                                    }
                                });
                                window.scaleObserver.observe(body,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden']});
                            }""")
                            started = perf_counter()
                            tab.locator("#advisor-next").click()
                            timings["next_page"] = perf_counter() - started
                            self.assertEqual(tab.locator("#advisor-page").inner_text(), "2 / 3")
                            changes = tab.evaluate("window.scaleMutations")
                            self.assertEqual(changes["children"], 0, changes)
                            self.assertLessEqual(changes["hidden"], 60, changes)
                            tab.evaluate("window.scaleObserver.disconnect()")
                            # Selection includes all eligible matches, including other pages.
                            expected = rows.evaluate_all("""rows=>rows.filter(r=>r.dataset.action==='reuse_library'&&r.dataset.search.includes('Scale VLAN')&&!r.querySelector('.choose').disabled).map(r=>JSON.parse(r.querySelector('.choose').dataset.plan).identity)""")
                            self.assertGreater(len(expected), 30)
                            started = perf_counter()
                            tab.locator("#select-visible").click()
                            timings["select_all_eligible"] = perf_counter() - started
                            self.assertEqual(tab.locator("#selected").inner_text(), f"{len(expected)} selected")
                            self.assertEqual(rows.locator(".choose:checked").count(), len(expected))
                            started = perf_counter()
                            with tab.expect_download() as downloaded:
                                tab.locator("#advisor-export-csv").click()
                            timings["filtered_csv_download"] = perf_counter() - started
                            with open(downloaded.value.path(), encoding="utf-8-sig", newline="") as stream:
                                exported = list(csv.DictReader(stream))
                            self.assertEqual(len(exported), 70)
                            self.assertEqual({row["Profile"] for row in exported}, set(profiles))
                            self.assertEqual({row["Profile"] for row in exported if row["Selected for preview"] == "Yes"}, set(expected))
                            search.fill("no-such-profile")
                            self.assertTrue(tab.locator("#advisor-empty").is_visible())
                            self.assertTrue(tab.locator("#advisor-export-csv").is_disabled())
                            self.assertIn(f"{len(expected)} selected outside current filters", tab.locator("#hidden-selected").inner_text())
                            search.press("Escape")
                            self.assertEqual(search.input_value(), "")
                            self.assertEqual(rows.locator(".choose:checked").count(), len(expected))
                            tab.locator("#clear-selection").click()
                            self.assertEqual(rows.locator(".choose:checked").count(), 0)
                            self.assertTrue(tab.locator("#advisor-selection").is_hidden())
                            # Search again after explicit sort changes, keeping exact identity.
                            search.fill("Scale VLAN 2069")
                            self.assertEqual(visible.count(), 1)
                            tab.locator("#advisor-filter-toggle").click()
                            tab.locator("#advisor-sort").select_option("copies")
                            self.assertEqual(visible.count(), 1)
                            tab.locator("#advisor-filter-toggle").click()
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 2)
                            search.fill("Scale VLAN")
                            record_metrics(tab, f"consolidation-{width}", timings)
                            preview(tab, f"consolidation-{width}")
                            self.assertEqual(errors, [])
                            tab.close()
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(), original)

    def test_reference_batches_preserve_exact_evidence_and_private_export(self):
        bundle = fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        for sid in ("3", "4", "5"):
            vlan = next(row for row in entry["modules"]["layer2-vlan"]["scope_results"] if row["scope"] == sid)
            vlan["effective_view"] = collection({"10": {"vlan": 10, "name": "Office"}}, confirmed=sid != "5")
            ports = next(row for row in entry["modules"]["ethernet-interfaces"]["scope_results"] if row["scope"] == sid)
            ports["local_view"] = collection({})
            ports["effective_view"] = collection({
                f"1/1/{i}": {"name": f"1/1/{i}", "switchport": {"access-vlan": 10 if i <= 24 else 3999}, "routing": False}
                for i in range(1, 49)
            })
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-scale-references.json"
            capture = Path(directory) / name
            capture.write_text(json.dumps(bundle))
            original = capture.read_bytes()
            common = {"snapshot": name, "ref_persona": "ACCESS_SWITCH",
                      "ref_source": "ethernet-interfaces", "ref_module": "layer2-vlan"}
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
                    args=["--no-sandbox"])
                try:
                    for width in (1440, 390):
                        with self.subTest(width=width):
                            tab = browser.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
                            tab.set_default_timeout(10000)
                            errors = []
                            tab.on("pageerror", lambda exc: errors.append(str(exc)))
                            for workflow, target in (("references", "3999"), ("resolved", "10")):
                                params = {**common, "workflow": workflow, "ref_target": target}
                                self.assertEqual(tab.goto(address + "advanced?" + urlencode(params)).status, 200)
                                rows = tab.locator("#reference-observations > .data-grid > .table-scroll > table > tbody > tr")
                                self.assertEqual(rows.count(), 50)
                                self.assertIn("Showing 1–50 of 72 matching observations", tab.locator("main").inner_text())
                                timings = {}
                                started = perf_counter()
                                tab.get_by_role("link", name="Next", exact=True).click()
                                timings["next_server_batch"] = perf_counter() - started
                                self.assertEqual(rows.count(), 22)
                                self.assertIn("Showing 51–72 of 72 matching observations", tab.locator("main").inner_text())
                                self.assertEqual(tab.locator("input[name=ref_target]").input_value(), target)
                                inspect = rows.last.locator("[data-inspect]")
                                inspect.focus()
                                started = perf_counter()
                                inspect.press("Enter")
                                dialog = tab.locator("#workspace-inspector")
                                dialog.get_by_role("heading", name="Reference evidence", exact=True).wait_for()
                                timings["exact_inspector"] = perf_counter() - started
                                self.assertIn(target, dialog.inner_text())
                                tab.keyboard.press("Escape")
                                tab.wait_for_function("document.activeElement?.hasAttribute('data-inspect')")
                                self.assertEqual(rows.count(), 22)
                                record_metrics(tab, f"{workflow}-{width}", timings)
                                preview(tab, f"{workflow}-{width}")
                                tab.get_by_role("link", name="Export all matching private JSON").click()
                                with tab.expect_download() as downloaded:
                                    tab.get_by_role("button", name="Export private report JSON").click()
                                report = json.loads(downloaded.value.path().read_text(encoding="utf-8"))
                                self.assertFalse(report["safe_to_apply"])
                                self.assertFalse(report["complete"])
                                records = report["references"]
                                self.assertEqual(len(records), 72)
                                self.assertEqual({str(row["target"]) for row in records}, {target})
                                start = 25 if workflow == "references" else 1
                                self.assertEqual({(row["scope"], row["source"]) for row in records},
                                                 {(sid, f"1/1/{i}") for sid in ("3", "4", "5") for i in range(start, start + 24)})
                                if workflow == "references":
                                    from collections import Counter
                                    self.assertEqual(Counter(row["status"] for row in records),
                                                     {"not_observed": 48, "unresolved": 24})
                                else:
                                    self.assertEqual({row["status"] for row in records}, {"observed"})
                                self.assertEqual(errors, [])
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 2)
                            tab.close()
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(), original)
