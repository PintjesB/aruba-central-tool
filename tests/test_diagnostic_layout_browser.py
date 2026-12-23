"""Result-first diagnostic workbench acceptance with synthetic capture."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from aruba_central.config_app import Workspace
from test_toolbox_visual_audit import synthetic_bundle
from test_management_workbench_browser import served, sync_playwright


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class DiagnosticLayoutTests(unittest.TestCase):
    def test_mobile_coverage_and_topology_result_order(self):
        name="config-audit-example.json"
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory)/name).write_text(json.dumps(synthetic_bundle()))
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    base=address+"coverage?"+urlencode({"snapshot":name})
                    self.assertEqual(tab.goto(base).status,200)
                    gaps=tab.locator("#coverage-gaps")
                    self.assertLess(gaps.locator("tbody tr:visible").first.bounding_box()["y"],844)
                    self.assertEqual(tab.locator("main .metric-card:visible").count(),0)
                    self.assertTrue(gaps.locator("select[name=gap_reason]").is_visible())
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    self.assertEqual(tab.goto(base+"&coverage_table=library&coverage_q=layer2-vlan").status,200)
                    library=tab.locator("#coverage-library")
                    self.assertEqual(library.locator('[name="coverage_q"]').input_value(),"layer2-vlan")
                    self.assertLess(library.locator("tbody tr:visible").first.bounding_box()["y"],844)
                    self.assertFalse(gaps.is_visible())
                    self.assertLess(library.bounding_box()["y"],tab.locator("#coverage-structured").bounding_box()["y"])
                    self.assertEqual(tab.goto(address+"library?"+urlencode({"snapshot":name,"module":"layer2-vlan"})).status,200)
                    card=tab.locator(".library-card")
                    heading,toolbar,sort,row=(card.locator(q).first.bounding_box() for q in ("h2",".table-toolbar","[aria-label='Sort records']","tbody tr"))
                    self.assertLessEqual(heading["y"]+heading["height"],toolbar["y"])
                    self.assertLessEqual(toolbar["y"]+toolbar["height"],row["y"])
                    self.assertGreater(sort["width"],200)
                    self.assertEqual(tab.goto(address+"scopes?"+urlencode({"snapshot":name,"mode":"topology","persona":"ACCESS_SWITCH"})).status,200)
                    worklist=tab.locator("#topology-membership")
                    self.assertLess(worklist.locator("tbody tr:visible").first.bounding_box()["y"],844)
                    self.assertEqual(tab.locator("main .metric-card:visible").count(),0)
                    nodes=tab.locator(".scope-topology-browser")
                    self.assertFalse(nodes.evaluate("el=>el.open"))
                    nodes.locator("summary").click()
                    self.assertTrue(nodes.locator(".scope-topology-node").first.is_visible())
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                finally:
                    browser.close()
