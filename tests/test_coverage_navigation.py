import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.coverage_navigation import gap_summary
from aruba_central.workspace_views import collection_gap_rows
from test_consolidation import fixture


class CoverageNavigationTests(unittest.TestCase):
    def test_coverage_links_and_exact_reason_filter(self):
        bundle = fixture()
        row = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]
        row["effective_view"] = {"status": "request_rejected", "http_error": 400, "profiles": {}}
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            gaps = collection_gap_rows(workspace.reviewed_snapshot(name))
            self.assertTrue(any(g["reason"] == "HTTP 400" for g in gaps))
            html = workspace.coverage({"snapshot": name})
            self.assertIn('aria-label="Coverage sections"', html)
            for target in ("coverage-gaps", "coverage-health", "coverage-keyed", "coverage-library", "coverage-operations"):
                self.assertIn(f'href="#{target}"', html)
                self.assertIn(f'id="{target}"', html)
            filtered = workspace.coverage({"snapshot": name, "gap_reason": "HTTP 400"})
            self.assertIn('gap_reason=HTTP+400#coverage-gaps', filtered)
            self.assertIn(f"1 of {len(gaps)} module/context/reason groups.", filtered)
            with self.assertRaises(ValueError):
                workspace.coverage({"snapshot": name, "gap_reason": "unknown"})

    def test_reason_counts_sum_observations_not_groups(self):
        html = gap_summary("/test/", "config-audit-example.json",
            [{"reason": "HTTP 400", "observations": 2}, {"reason": "HTTP 400", "observations": 5}], "HTTP 400")
        self.assertIn('<strong>7</strong><span>HTTP 400</span>', html)
        self.assertIn('aria-current="true"', html)

    def test_overview_previews_and_full_table_search(self):
        from aruba_central.coverage_navigation import coverage_batch
        records=[f"row-{i:03}" for i in range(125)]
        args=("/test/","config-audit-example.json")
        rows,html=coverage_batch(*args,{},"operations",records,str)
        self.assertEqual(rows,records[:15])
        self.assertIn("Open full table",html)
        self.assertIn("coverage_offset=0",html)
        self.assertIn("Showing 1–15 of 125 rows.",html)
        self.assertNotIn("CSV export contains",html)
        self.assertNotIn("(125 total)",html)
        rows,html=coverage_batch(*args,{"coverage_table":"operations"},"operations",records,str)
        self.assertEqual(rows,records[:100])
        self.assertIn("coverage_offset=100",html)
        rows,html=coverage_batch(*args,{"coverage_table":"operations","coverage_offset":"100"},"operations",records,str)
        self.assertEqual(rows,records[100:])
        self.assertIn("Previous batch",html)
        rows,html=coverage_batch(*args,{"coverage_table":"operations","coverage_q":"row-124"},"operations",records,str)
        self.assertEqual(rows,["row-124"])
        self.assertIn("of 1 matching rows (125 total)",html)
        rows,html=coverage_batch(*args,{},"operations",[],str)
        self.assertEqual(rows,[])
        self.assertIn("No rows.",html)


    def test_expected_qualification_matrix_is_searchable(self):
        bundle = fixture()
        row = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]
        row["effective_view"] = {"status": "list_parsed", "profiles": {"20": {"vlan": 20}},
                                 "count_confirmed": False, "pagination_status": "request_failed", "http_error": 400}
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            html = workspace.coverage({"snapshot": name, "coverage_table": "qualification",
                                      "coverage_q": "layer2-vlan partial collection"})
            self.assertIn('href="#coverage-qualification"', html)
            self.assertIn('id="coverage-qualification"', html)
            self.assertIn("Partial collection: 1", html)
            self.assertIn("Device-only Library exclusions", html)
            self.assertIn("1 matching rows", html)


    def test_unavailable_evidence_register_is_visible(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            html = Workspace(directory).coverage({"snapshot": name})
            self.assertIn('href="#coverage-unavailable"', html)
            self.assertIn("Known unavailable evidence", html)
            self.assertIn("Authoritative tenant identity", html)
            self.assertIn("qualification backlog, separate from this snapshot", html)

    def test_complete_catalog_renders_with_removed_and_unqualified_paths(self):
        from aruba_central.api_coverage import INVENTORY_PATH, ReadCoverage
        bundle = fixture()
        bundle["api_read_coverage"] = ReadCoverage(None).report()
        bundle["api_read_coverage"]["operations"] += [
            {"path": INVENTORY_PATH, "attempted": 1, "received": 1},
            {"path": "/PRIVATE-UNREGISTERED-PATH", "attempted": 1, "received": 1},
        ]
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle), encoding="utf-8")
            workspace = Workspace(directory)
            html = workspace.coverage({"snapshot": name, "coverage_table": "operations",
                                       "coverage_q": "disposition:vendor_removed"})
            self.assertIn("of 4 matching rows", html)
            self.assertIn("/network-config/v1alpha1/device-certificates", html)
            self.assertIn("Vendor removal documented", html)
            self.assertNotIn("PRIVATE-UNREGISTERED-PATH", html)
            html = workspace.coverage({"snapshot": name, "coverage_table": "operations",
                                       "coverage_q": "disposition:ledger_unqualified"})
            self.assertIn(INVENTORY_PATH, html)
            self.assertIn("Unqualified read ledger", html)


    def test_module_contract_register_is_searchable(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            html = Workspace(directory).coverage({"snapshot":name,"coverage_table":"contracts","coverage_q":"layer2-vlan"})
            self.assertIn('href="#coverage-contracts"',html)
            self.assertIn("Named module contract evidence",html)
            self.assertIn("counted multi-profile collections",html)
            self.assertIn("No row establishes complete schema",html)

    def test_coverage_disclosure_keeps_navigation_and_search_accessible(self):
        import shutil
        from urllib.parse import urlencode
        from test_management_workbench_browser import served, sync_playwright
        if not sync_playwright:
            self.skipTest("Browser test dependency unavailable")
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            capture=Path(directory)/name
            capture.write_text(json.dumps(fixture()))
            original=capture.read_bytes()
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    base=address+"coverage?"+urlencode({"snapshot":name})
                    self.assertEqual(tab.goto(base).status,200)
                    self.assertEqual(tab.locator("main [data-page-section-nav]").count(),1)
                    self.assertEqual(tab.locator("main .section-index").count(),0)
                    self.assertEqual(tab.locator("[data-coverage-group]").count(),4)
                    self.assertEqual(tab.locator("[data-coverage-group][open]").count(),0)
                    self.assertTrue(tab.locator("#coverage-gaps").is_visible())
                    self.assertFalse(tab.locator("#coverage-library").is_visible())
                    tab.locator("[data-page-section-nav] > summary").click()
                    tab.locator('[aria-label="Coverage sections"] a[href="#coverage-library"]').click()
                    self.assertTrue(tab.locator("#coverage-library").is_visible())
                    tab.locator("#coverage-library input[name=coverage_q]").fill("layer2-vlan")
                    tab.locator("#coverage-library").get_by_role("button",name="Search",exact=True).click()
                    self.assertTrue(tab.locator("#coverage-library").is_visible())
                    self.assertEqual(tab.locator("#coverage-library input[name=coverage_q]").input_value(),"layer2-vlan")
                    self.assertEqual(tab.goto(base+"#coverage-contracts").status,200)
                    self.assertTrue(tab.locator("#coverage-contracts").is_visible())
                    self.assertFalse(tab.locator("#coverage-library").is_visible())
                    for width in (390,1440):
                        tab.set_viewport_size({"width":width,"height":900})
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(),original)
