import json
import tempfile
import unittest
from pathlib import Path

from aruba_central.configuration_health import configuration_health
from aruba_central.config_app import Workspace
from test_consolidation import fixture


class ConfigurationHealthTests(unittest.TestCase):
    def test_unknown_membership_stays_separate_and_rollup_preserves_counts(self):
        bundle = fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        entry["scopes"][2]["metadata"] = {"siteId": 2}
        sites = configuration_health(bundle, group_by="site")
        devices = configuration_health(bundle, group_by="device")
        self.assertEqual(sum(r["devices"] for r in sites), len(devices))
        self.assertEqual(sum(r["devices"] for r in sites if r["membership_unknown"]), 2)
        for key in ("expected_views", "parsed_views", "local_definitions", "global_matches"):
            self.assertEqual(sum(r["counts"].get(key, 0) for r in sites), sum(r["counts"].get(key, 0) for r in devices))
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            html = Workspace(directory).assessment({"snapshot": name, "mode": "health", "group_by": "site"})
            self.assertIn("Membership not established", html)
            self.assertIn("Unreadable views", html)
            self.assertIn("not a health score", html)

    def test_drilldown_only_shows_selected_members(self):
        bundle = fixture()
        bundle["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"] = {"siteId": 2}
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle))
            workspace = Workspace(directory)
            query = {"snapshot": name, "mode": "health", "persona": "ACCESS_SWITCH", "group_by": "device", "parent_kind": "site"}
            html = workspace.assessment({**query, "drill": "scope:2"})
            self.assertIn("Devices in Site", html)
            self.assertIn("device=3", html)
            self.assertNotIn("device=4", html)
            html = workspace.assessment({**query, "drill": "unknown"})
            self.assertNotIn("device=3", html)
            self.assertIn("device=4", html)
            with self.assertRaises(ValueError):
                workspace.assessment({**query, "drill": "scope:999"})

    def test_filtered_device_counts_match_full_rollup(self):
        bundle = fixture()
        full = configuration_health(bundle, persona="ACCESS_SWITCH", group_by="device")
        selected = configuration_health(bundle, persona="ACCESS_SWITCH", group_by="device", device_ids={"3"})
        self.assertEqual(selected, [row for row in full if row["scope"] == "3"])
        self.assertEqual(configuration_health(bundle, group_by="device", device_ids=set()), [])

    def test_duplicate_collection_and_device_scope_do_not_supply_health_evidence(self):
        import copy
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        rows=entry["modules"]["layer2-vlan"]["scope_results"]
        row=next(r for r in rows if r["scope"]=="3")
        row["local_view"]["count_confirmed"]=True
        row["effective_view"]["count_confirmed"]=True
        row["effective_view"]["pagination_status"]="request_failed"
        before=configuration_health(data,group_by="device",device_ids={"3"})[0]["counts"]
        self.assertEqual(before["count_confirmed_views"],1)
        rows.append(copy.deepcopy(row))
        after=configuration_health(data,group_by="device",device_ids={"3"})[0]["counts"]
        self.assertEqual(after["expected_views"],before["expected_views"])
        self.assertEqual(after["ambiguous_views"],2)
        self.assertEqual(after.get("parsed_views",0),before.get("parsed_views",0)-2)
        rows.pop()
        entry["scopes"].append(copy.deepcopy(next(s for s in entry["scopes"] if s["id"]=="3")))
        result=configuration_health(data,group_by="device",device_ids={"3"})[0]
        self.assertTrue(result["scope_ambiguous"])
        self.assertEqual(result["counts"]["ambiguous_views"],result["counts"]["expected_views"])

    def test_scope_health_export_uses_exact_drilldown_selection(self):
        import io,zipfile
        from aruba_central.configuration_health import health_selection
        from aruba_central.private_xlsx import scope_health_xlsx
        bundle=fixture()
        bundle["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        query={"persona":"ACCESS_SWITCH","group_by":"device","parent_kind":"site","drill":"scope:2"}
        persona,grouping,selected,records=health_selection(bundle,query)
        self.assertEqual([r["scope"] for r in records],["3"])
        with zipfile.ZipFile(io.BytesIO(scope_health_xlsx("capture",persona,grouping,records,selected=selected))) as archive:
            sheet=archive.read("xl/worksheets/sheet2.xml").decode()
            self.assertIn("Switch A",sheet)
            self.assertNotIn("Switch B",sheet)
            self.assertIn("Count-confirmed views",sheet)
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-example.json"
            (Path(d)/name).write_text(json.dumps(bundle))
            html=Workspace(d).assessment({"snapshot":name,"mode":"health",**query})
            self.assertIn("scope-health-xlsx",html)
            self.assertIn("drill=scope%3A2",html)

    def test_unknown_parent_drilldown_retains_uncertain_membership_in_export(self):
        import io,zipfile
        from aruba_central.configuration_health import health_selection
        from aruba_central.private_xlsx import scope_health_xlsx
        bundle=fixture()
        bundle["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        query={"persona":"ACCESS_SWITCH","group_by":"device","parent_kind":"site","drill":"unknown"}
        persona,grouping,selected,records=health_selection(bundle,query)
        self.assertTrue(selected["membership_unknown"])
        self.assertEqual(selected["kind"],"site")
        self.assertEqual({sid for row in records for sid in row["device_ids"]},{"4","5"})
        with zipfile.ZipFile(io.BytesIO(scope_health_xlsx("capture",persona,grouping,records,selected=selected))) as archive:
            sheet=archive.read("xl/worksheets/sheet2.xml").decode()
            recipients=archive.read("xl/worksheets/sheet3.xml").decode()
            self.assertIn("membership_unknown",sheet)
            self.assertIn("membership_unknown",recipients)
            self.assertNotIn("Switch A",recipients)
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-example.json"
            (Path(d)/name).write_text(json.dumps(bundle))
            html=Workspace(d).assessment({"snapshot":name,"mode":"health",**query})
            self.assertIn("no established membership",html)


    def test_dense_scope_worklist_keeps_secondary_counts_in_export(self):
        import csv,io
        from urllib.parse import urlencode
        from test_management_workbench_browser import served,sync_playwright
        from test_toolbox_visual_audit import audit_browser
        if not sync_playwright:
            self.skipTest("Browser test dependency unavailable")
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            capture = Path(directory) / name
            capture.write_text(json.dumps(fixture()))
            original = capture.read_bytes()
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width":1280,"height":720},accept_downloads=True)
                    self.assertEqual(tab.goto(address+"assessment?"+urlencode({"snapshot":name,"mode":"health"})).status,200)
                    grid = tab.locator("#scope-health-worklist")
                    self.assertLessEqual(grid.locator(".table-scroll").evaluate("el=>el.scrollWidth-el.clientWidth"),2)
                    self.assertTrue(grid.locator("thead th").nth(8).is_hidden())
                    self.assertTrue(grid.locator("thead th").nth(9).is_hidden())
                    with tab.expect_download() as downloaded:
                        grid.locator("[data-export-csv]").click()
                    records = list(csv.reader(io.StringIO(downloaded.value.path().read_text(encoding="utf-8-sig"))))
                    self.assertIn("Global matches",records[0])
                    self.assertIn("Local definitions",records[0])
                    self.assertGreater(len(records),1)
                    self.assertEqual(len(records[0]),10)
                    self.assertEqual(capture.read_bytes(),original)
                finally:
                    browser.close()
