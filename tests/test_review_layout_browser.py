"""Result-first review surfaces and responsive assignment matrix."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode,parse_qs,urlsplit

from aruba_central.config_app import Workspace
from test_toolbox_visual_audit import synthetic_bundle
from test_management_workbench_browser import served,sync_playwright


@unittest.skipUnless(sync_playwright,"Browser test dependency unavailable")
class ReviewLayoutTests(unittest.TestCase):
    def test_mobile_review_results_and_matrix_cell_identity(self):
        bundle=synthetic_bundle()
        records=bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        for sid,label in (("3","Reference example"),("4","Comparison example")):
            next(row for row in records if row["scope"]==sid)["effective_view"]["profiles"]["777"]={"vlan":777,"name":label}
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as directory:
            capture=Path(directory)/name
            capture.write_text(json.dumps(bundle))
            original=capture.read_bytes()
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    for route,params,selector in (
                        ("overrides",{},".worklist"),
                        ("assignments",{},"main section"),
                        ("assessment",{"mode":"health"},"#scope-health-worklist"),
                        ("compare",{"persona":"ACCESS_SWITCH","left":"3","right":"4","module":"layer2-vlan"},"#comparison-findings"),
                    ):
                        with self.subTest(route=route):
                            self.assertEqual(tab.goto(address+route+"?"+urlencode({"snapshot":name,**params})).status,200)
                            section=tab.locator(selector).first
                            row=section.locator("tbody tr:visible,.empty-grid-message:visible").first
                            self.assertTrue(row.is_visible())
                            self.assertLess(row.bounding_box()["y"],844)
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    base={"snapshot":name,"mode":"assignment-matrix","persona":"ACCESS_SWITCH","module":"layer2-vlan"}
                    self.assertEqual(tab.goto(address+"library?"+urlencode(base)).status,200)
                    matrix=tab.locator("table.assignment-matrix")
                    cells=matrix.locator("a.matrix-cell")
                    original_links=cells.evaluate_all("els=>els.map(e=>e.getAttribute('href'))")
                    self.assertTrue(original_links)
                    for width in (320,390,1440,390):
                        tab.set_viewport_size({"width":width,"height":844})
                        self.assertEqual(cells.evaluate_all("els=>els.map(e=>e.getAttribute('href'))"),original_links)
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                        if width<761:
                            self.assertEqual(matrix.evaluate("e=>getComputedStyle(e).display"),"block")
                            self.assertLessEqual(matrix.locator("..").evaluate("e=>e.scrollWidth-e.clientWidth"),2)
                            self.assertTrue(matrix.locator("tbody td[data-record-label]").count())
                            self.assertLess(matrix.locator("tbody tr").first.bounding_box()["y"],844)
                        else:
                            self.assertEqual(matrix.evaluate("e=>getComputedStyle(e).display"),"table")
                    disclosure=tab.locator(".secondary-review-filters")
                    self.assertFalse(disclosure.evaluate("e=>e.open"))
                    disclosure.locator("summary").click()
                    disclosure.locator('[name="device_filter"]').fill("3")
                    tab.get_by_role("button",name="Compare",exact=True).click()
                    self.assertEqual(parse_qs(urlsplit(tab.url).query)["device_filter"],["3"])
                    self.assertIn("1 active",disclosure.locator("summary").inner_text())
                    self.assertTrue(all(parse_qs(urlsplit(href).query)["scope"]==["3"] for href in tab.locator("a.matrix-cell").evaluate_all("els=>els.map(e=>e.href)")))
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(),original)
