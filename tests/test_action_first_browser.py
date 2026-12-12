"""Interaction acceptance for the action-first engineering screens."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch
from urllib.parse import urlencode, parse_qs, urlsplit

from aruba_central.config_app import Workspace, audit_files
from aruba_central.central_tool import EU_REGIONS
from test_toolbox_visual_audit import audit_browser, synthetic_bundle
from test_management_workbench_browser import served, sync_playwright
from test_consolidation import fixture
import test_switch_security_review


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class ActionFirstBrowserTests(unittest.TestCase):
    def test_mobile_collection_keeps_optional_defaults_and_separates_test_from_capture(self):
        release_capture = Event()

        def capture(progress):
            progress("Reading inventory", 1, 2, "Fixture collection")
            if not release_capture.wait(15):
                raise RuntimeError("Fixture capture timed out")
            return synthetic_bundle()

        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            with (served(workspace) as address, sync_playwright() as pw,
                  patch("aruba_central.config_app.credential_connection_test", return_value={"status": "connected"}) as probe,
                  patch("aruba_central.config_app.credential_refresh", return_value=capture) as collector):
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width":390,"height":844})
                    tab.set_default_timeout(5000)
                    tab.goto(address)
                    collect = tab.get_by_role("button", name="Connect and refresh")
                    form = tab.locator(".connection-form")
                    self.assertLess(collect.bounding_box()["y"], 420)
                    self.assertFalse(form.locator("select[name=region]").is_visible())
                    self.assertEqual(form.evaluate("(el)=>new FormData(el).get('depth')"), "deep")
                    self.assertEqual(form.evaluate("(el)=>new FormData(el).get('checkpoint')"), "")
                    form.get_by_label("Client ID").fill("fixture-id")
                    form.get_by_label("Client secret").fill("fixture-secret")
                    form.get_by_text("Collection options", exact=True).click()
                    form.get_by_label("API region").select_option(EU_REGIONS[0])
                    form.get_by_role("button", name="Test connection only").click()
                    self.assertTrue(tab.get_by_role("heading", name="Connection test").is_visible())
                    self.assertNotIn("fixture-secret", tab.locator("main").inner_text())
                    probe.assert_called_once_with("fixture-id", "fixture-secret", EU_REGIONS[0])
                    collector.assert_not_called()
                    self.assertEqual(audit_files(workspace.directory), [])

                    tab.get_by_role("link", name="Return to workspace").click()
                    form.get_by_label("Client ID").fill("fixture-id")
                    form.get_by_label("Client secret").fill("fixture-secret")
                    form.get_by_text("Collection options", exact=True).click()
                    form.get_by_label("Collection depth").select_option("standard")
                    form.get_by_label("Collection recovery").select_option("fresh")
                    collect.click()
                    tab.get_by_role("status").filter(has_text="Audit in progress").wait_for()
                    self.assertTrue(tab.get_by_role("progressbar", name="Current phase progress").is_visible())
                    self.assertFalse(form.is_visible())
                    collector.assert_called_once_with("fixture-id", "fixture-secret", "", deep_catalog=False)
                    release_capture.set()
                    tab.get_by_role("link", name="Open new configuration snapshot").wait_for()
                    self.assertEqual(len(audit_files(workspace.directory)), 1)

                    tab.goto(address)
                    tab.get_by_text("Collect a new snapshot", exact=True).click()
                    self.assertFalse(form.is_visible())
                    tab.get_by_role("link", name="Collect snapshot", exact=True).click()
                    form.wait_for()
                finally:
                    release_capture.set()
                    browser.close()

    def test_mobile_profile_search_clears_and_exports_the_filtered_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            query = {"snapshot": name, "persona": "ACCESS_SWITCH", "scope": "3",
                     "module": "layer2-vlan", "view": "all"}
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width":390,"height":844}, accept_downloads=True)
                    tab.set_default_timeout(5000)
                    tab.goto(address + "report?" + urlencode(query))
                    worklist = tab.locator("#configuration-profile-worklist")
                    search = worklist.get_by_role("search", name="Captured profiles")
                    search.get_by_label("Search profiles").fill("Local repeat")
                    search.get_by_role("button", name="Search", exact=True).click()
                    self.assertIn("Showing 1–1 of 1 matching rows.", worklist.inner_text())
                    with tab.expect_download() as downloaded:
                        worklist.get_by_role("link", name="Export filtered CSV").click()
                    csv_text = Path(downloaded.value.path()).read_text(encoding="utf-8-sig")
                    self.assertIn("20 · Local repeat", csv_text)
                    self.assertNotIn("40 · Exception", csv_text)
                    worklist.get_by_role("button", name="Inspect", exact=True).click()
                    tab.get_by_role("dialog").get_by_role("heading", name="20 · Local repeat").wait_for()
                    tab.get_by_role("button", name="Close inspector").click()
                    worklist.get_by_role("link", name="Clear search").click()
                    self.assertEqual(parse_qs(urlsplit(tab.url).query), {key:[value] for key,value in query.items()})
                    self.assertEqual(search.get_by_label("Search profiles").input_value(), "")
                finally:
                    browser.close()

    def test_snapshot_recovery_form_correction_and_worklist_refresh(self):
        bundle=synthetic_bundle()
        with tempfile.TemporaryDirectory() as directory:
            good="config-audit-good.json"
            bad="config-audit-bad.json"
            (Path(directory)/good).write_text(json.dumps(bundle))
            (Path(directory)/bad).write_text("private malformed data")
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    response=tab.goto(address+"scopes?"+urlencode({"snapshot":bad,"mode":"wireless"}))
                    self.assertEqual(response.status,400)
                    self.assertIn("Snapshot unavailable",tab.locator("main").inner_text())
                    self.assertNotIn("private malformed data",tab.locator("main").inner_text())
                    recovery=tab.get_by_role("link",name=good,exact=True)
                    self.assertEqual(parse_qs(urlsplit(recovery.get_attribute("href")).query),{"snapshot":[good],"mode":["wireless"]})
                    recovery.click()
                    self.assertEqual(parse_qs(urlsplit(tab.url).query)["mode"],["wireless"])
                    response=tab.goto(address+"assessment?"+urlencode({"snapshot":good,"mode":"audit-rules","field":"enable","expected":"not-json"}))
                    self.assertEqual(response.status,400)
                    self.assertIn("valid JSON",tab.get_by_role("alert").inner_text())
                    self.assertEqual(tab.locator('input[name="field"]').input_value(),"enable")
                    self.assertEqual(tab.locator('#audit-value-text').input_value(),"not-json")
                    self.assertEqual(tab.locator('[name="expected"]').input_value(),"not-json")
                    tab.locator('#audit-value-kind').select_option("boolean")
                    tab.locator('#audit-value-boolean').select_option("true")
                    with tab.expect_navigation() as navigation:
                        tab.get_by_role("button",name="Evaluate rule").click()
                    self.assertEqual(navigation.value.status,200)
                    tab.goto(address+"assessment?"+urlencode({"snapshot":good}))
                    search=tab.locator("#bulk-review-table [data-table-search]")
                    search.fill("unlikely-private-search")
                    tab.reload()
                    self.assertEqual(search.input_value(),"unlikely-private-search")
                    search.press("Escape")
                    tab.reload()
                    self.assertEqual(search.input_value(),"")
                    tab.goto(address+"advisor?"+urlencode({"snapshot":good}))
                    search=tab.locator("#search")
                    search.fill("another-private-search")
                    tab.reload()
                    self.assertEqual(search.input_value(),"another-private-search")
                    tab.locator("#clear").click()
                    tab.reload()
                    self.assertEqual(search.input_value(),"")
                finally:
                    browser.close()
            self.assertEqual((Path(directory)/bad).read_text(),"private malformed data")

    def test_scenario_result_first_and_advanced_parameters(self):
        bundle=synthetic_bundle()
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    for mode in ("combined-optimizer","optimizer"):
                        response=tab.goto(address+"assessment?"+urlencode({"snapshot":name,"mode":mode}))
                        self.assertEqual(response.status,200)
                        result=tab.locator("#scenario-results")
                        self.assertLess(result.bounding_box()["y"],510)
                        self.assertLess(result.locator(".table-scroll:visible, .empty-grid-message:visible").first.bounding_box()["y"],720)
                        self.assertEqual(tab.locator("main .metric-card").count(),0)
                        self.assertEqual(tab.locator("main").get_by_text("Saved filters",exact=True).count(),0)
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    tab.goto(address+"assessment?"+urlencode({"snapshot":name,"mode":"combined-optimizer"}))
                    advanced=tab.locator(".scenario-advanced")
                    self.assertFalse(advanced.evaluate("(el)=>el.open"))
                    advanced.locator("summary").click()
                    advanced.locator('select[name="limit"]').select_option("10")
                    advanced.locator('select[name="propagation"]').select_option("review")
                    advanced.locator('select[name="validation_budget"]').select_option("100")
                    with tab.expect_navigation() as nav:
                        tab.get_by_role("button",name="Build scenario").click()
                    self.assertEqual(nav.value.status,200)
                    params=parse_qs(urlsplit(tab.url).query)
                    self.assertEqual(params["limit"],["10"])
                    self.assertEqual(params["propagation"],["review"])
                    self.assertEqual(params["validation_budget"],["100"])
                    self.assertFalse(advanced.evaluate("(el)=>el.open"))
                    self.assertIn("modified",advanced.locator("summary").inner_text())
                    self.assertEqual(advanced.locator('select[name="limit"]').input_value(),"10")
                finally:
                    browser.close()

    def test_snapshot_task_context_and_keyboard_selection(self):
        bundle=synthetic_bundle()
        with tempfile.TemporaryDirectory() as directory:
            first="config-audit-first.json"
            second="config-audit-second.json"
            for name in (first,second):
                (Path(directory)/name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    for route,key,value in (("scopes","mode","wireless"),("advanced","workflow","variants"),
                                            ("assessment","mode","combined-optimizer"),("report","mode","search"),
                                            ("library","mode","services"),("compare","mode","matrix")):
                        with self.subTest(route=route,value=value):
                            response=tab.goto(address+route+"?"+urlencode({"snapshot":first,key:value}))
                            self.assertEqual(response.status,200)
                            picker=tab.locator(".snapshot-picker")
                            self.assertEqual(picker.locator('input[type=hidden]').count(),1)
                            self.assertEqual(picker.locator(f'input[name="{key}"]').input_value(),value)
                            with tab.expect_navigation():
                                picker.locator("select").select_option(second)
                            self.assertEqual(parse_qs(urlsplit(tab.url).query),{"snapshot":[second],key:[value]})
                    tab.locator("#workspace-command").click()
                    query=tab.locator("#command-query")
                    status=tab.locator("#command-selection-status")
                    self.assertTrue(status.inner_text().startswith("1 of "))
                    query.press("ArrowDown")
                    self.assertTrue(status.inner_text().startswith("2 of "))
                    query.press("Escape")
                    self.assertEqual(tab.evaluate("document.activeElement.id"),"workspace-command")
                finally:
                    browser.close()

    def test_assessment_variants_and_wireless_drilldown(self):
        bundle=synthetic_bundle()
        records=bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        for sid,body in (("3",{"vlan":777,"name":"Evidence only","enable":True}),
                         ("4",{"vlan":777,"name":"Evidence only"})):
            record=next(row for row in records if row["scope"]==sid)
            record["effective_view"]["profiles"]["777"]=body
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            snapshot=Path(directory)/name
            snapshot.write_text(json.dumps(bundle))
            original=snapshot.read_bytes()
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                tab=browser.new_page(viewport={"width":1440,"height":900})
                tab.set_default_timeout(5000)
                errors=[]
                tab.on("pageerror",lambda exc:errors.append(str(exc)))
                try:
                    def go(route,**params):
                        response=tab.goto(address+route+"?"+urlencode({"snapshot":name,**params}))
                        self.assertEqual(response.status,200)
                    go("assessment")
                    evidence=tab.locator("#assessment-evidence")
                    self.assertFalse(evidence.evaluate("(el)=>el.open"))
                    self.assertTrue(tab.locator("#optimization-worklist").is_visible())
                    self.assertLess(tab.locator("#bulk-review-table").bounding_box()["y"], 850)
                    support=tab.locator(".assessment-support")
                    self.assertFalse(support.evaluate("(el)=>el.open"))
                    self.assertEqual(tab.locator("main").get_by_text("Saved filters",exact=True).count(),0)
                    self.assertEqual(tab.locator("#optimization-worklist .data-grid > .table-toolbar:not(.paging)").count(),1)
                    self.assertEqual(tab.locator("#optimization-worklist .table-toolbar .assessment-filters").count(),1)
                    for width in (390,1440):
                        tab.set_viewport_size({"width":width,"height":900})
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                        self.assertEqual(tab.locator("#optimization-worklist table[data-sticky-action]").count(),0)
                        if width==390:
                            row=tab.locator("#bulk-review-table tbody tr:visible").first
                            bounds=row.bounding_box()
                            for cell in row.locator("td").all():
                                box=cell.bounding_box()
                                self.assertGreaterEqual(box["x"],bounds["x"]-1)
                                self.assertLessEqual(box["x"]+box["width"],bounds["x"]+bounds["width"]+1)
                            self.assertLessEqual(row.bounding_box()["y"],450)
                            self.assertGreaterEqual(tab.locator("#bulk-review-table [data-table-search]").bounding_box()["width"],280)
                    support.locator(":scope > summary").click()
                    self.assertLess(tab.locator("#optimization-worklist").bounding_box()["y"], tab.locator(".review-overview").bounding_box()["y"])
                    evidence.locator(":scope > summary").click()
                    self.assertTrue(evidence.get_by_role("heading",name="Evidence to resolve").is_visible())
                    evidence.locator(":scope > summary").click()
                    support.locator(":scope > summary").click()
                    tab.evaluate("location.hash='assessment-evidence'")
                    evidence.wait_for(state="visible")
                    self.assertTrue(support.evaluate("(el)=>el.open"))
                    self.assertTrue(evidence.evaluate("(el)=>el.open"))
                    finding=tab.locator("#bulk-review-table").get_by_role("link",name="Review finding").first
                    self.assertTrue(finding.is_visible())
                    self.assertEqual(parse_qs(urlsplit(finding.get_attribute("href")).query)["snapshot"],[name])
                    go("advanced",workflow="variants")
                    gaps=tab.locator("details.variant-omissions")
                    self.assertFalse(gaps.evaluate("(el)=>el.open"))
                    gaps.locator(":scope > summary").click()
                    row=gaps.locator("tbody tr").filter(has_text="777")
                    self.assertEqual(row.count(),1)
                    self.assertTrue(row.is_visible())
                    row.get_by_role("button",name="Compare variants").click()
                    inspector=tab.locator("#workspace-inspector-body")
                    inspector.get_by_text("Variant 1",exact=False).first.wait_for(state="visible")
                    self.assertIn("Evidence only",inspector.inner_text())
                    go("scopes",mode="wireless",persona="CAMPUS_AP",fleet_identity="Office")
                    groups=tab.locator("details.fleet-variant")
                    self.assertEqual(groups.count(),2)
                    groups.first.locator(":scope > summary").click()
                    self.assertTrue(groups.first.get_by_text("Captured effective settings",exact=True).is_visible())
                    devices=tab.locator("details.fleet-device-evidence")
                    self.assertFalse(devices.evaluate("(el)=>el.open"))
                    devices.locator(":scope > summary").click()
                    link=devices.get_by_role("link",name="Review AP evidence").first
                    self.assertTrue(link.is_visible())
                    target=parse_qs(urlsplit(link.get_attribute("href")).query)
                    self.assertEqual(target["snapshot"],[name])
                    self.assertEqual(target["identity"],["Office"])
                    self.assertEqual(target["persona"],["CAMPUS_AP"])
                    for width in (390,1440):
                        tab.set_viewport_size({"width":width,"height":900})
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                    link.click()
                    self.assertIn("Wireless access review",tab.locator("main h1").inner_text())
                    self.assertTrue(tab.locator("#wireless-detail").is_visible())
                    self.assertEqual(errors,[])
                finally:
                    browser.close()
            self.assertEqual(snapshot.read_bytes(),original)

    def test_switch_security_filter_keeps_all_fields_accessible(self):
        bundle=test_switch_security_review.SwitchSecurityReviewTests().fixture()
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    tab.set_default_timeout(5000)
                    response=tab.goto(address+"scopes?"+urlencode({"snapshot":name,"mode":"security","persona":"ACCESS_SWITCH","device":"3"}))
                    self.assertEqual(response.status,200)
                    control=tab.locator('select[name="security_state"]')
                    self.assertEqual(control.input_value(),"useful")
                    count=tab.get_by_role("link",name="Open profile",exact=True).count()
                    self.assertGreater(count,0)
                    control.select_option("all")
                    tab.get_by_role("button",name="Review security").click()
                    self.assertEqual(control.input_value(),"all")
                    self.assertGreater(tab.get_by_role("link",name="Open profile",exact=True).count(),count)
                    evidence=tab.locator("details.security-family-evidence")
                    self.assertFalse(evidence.evaluate("(el)=>el.open"))
                    evidence.locator(":scope > summary").click()
                    self.assertTrue(evidence.locator("table").is_visible())
                finally:
                    browser.close()

    def test_nac_prioritization_preserves_exact_registration_and_policy_navigation(self):
        from test_nac_policy_review import policy_fixture
        bundle=policy_fixture()
        bundle["nac_registrations"]={"status":"count_confirmed","count_confirmed":True,"rows":[
            {"id":"clean","displayName":"A clean","macAddress":"00:11:22:33:44:55","enable":True,"staticTags":["t1"]},
            {"id":"dup1","displayName":"B duplicate","macAddress":"00:11:22:33:44:66","enable":True,"staticTags":[]},
            {"id":"dup2","displayName":"C duplicate","macAddress":"0011.2233.4466","enable":False,"staticTags":["missing-tag"]},
            {"id":"bad","displayName":"D invalid","macAddress":"invalid","enable":True,"staticTags":[]}]}
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            snapshot=Path(directory)/name
            snapshot.write_text(json.dumps(bundle))
            original=snapshot.read_bytes()
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    tab.set_default_timeout(5000)
                    self.assertEqual(tab.goto(address+"nac?"+urlencode({"snapshot":name})).status,200)
                    registrations=tab.locator("#nac-registrations tbody tr")
                    self.assertIn("C duplicate",registrations.first.inner_text())
                    self.assertIn("A clean",registrations.last.inner_text())
                    first=registrations.first.get_by_role("link",name="Review registration")
                    self.assertEqual(parse_qs(urlsplit(first.get_attribute("href")).query)["registration"],["2"])
                    first.click()
                    self.assertIn("C duplicate",tab.locator("main").inner_text())
                    self.assertIn("missing-tag",tab.locator("main").inner_text())
                    tab.get_by_role("link",name="Back to MAC registration worklist").click()
                    tab.get_by_role("navigation",name="NAC worklists").get_by_role("link",name="Authorization policies").click()
                    policy=tab.locator("#nac-policies")
                    self.assertEqual(policy.locator("[data-table-view]").count(),0)
                    self.assertFalse(policy.get_by_text("Review condition differences",exact=True).is_visible())
                    self.assertFalse(tab.get_by_text("Full private NAC report",exact=True).is_visible())
                    self.assertNotIn("Count-confirmed policy order:",policy.inner_text())
                    tab.get_by_role("navigation",name="NAC worklists").get_by_role("link",name="Service inventory").click()
                    self.assertTrue(tab.get_by_role("link",name="Full private NAC report",exact=True).is_visible())
                    tab.get_by_role("navigation",name="NAC worklists").get_by_role("link",name="Authorization policies").click()
                    policy.get_by_role("link",name="Devices",exact=True).click()
                    self.assertIn("Policy default",tab.locator("main").inner_text())
                    for width in (390,1440):
                        tab.set_viewport_size({"width":width,"height":900})
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                finally:
                    browser.close()
            self.assertEqual(snapshot.read_bytes(),original)

    def test_consolidation_has_one_recommendation_selector(self):
        bundle=synthetic_bundle()
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            snapshot=Path(directory)/name
            snapshot.write_text(json.dumps(bundle))
            original=snapshot.read_bytes()
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    self.assertEqual(tab.goto(address+"advisor?"+urlencode({"snapshot":name})).status,200)
                    control=tab.get_by_role("combobox",name="Recommendation",exact=True)
                    self.assertEqual(control.count(),1)
                    self.assertTrue(control.is_visible())
                    self.assertEqual(tab.locator("[data-advisor-category]").count(),0)
                    self.assertEqual(control.input_value(),"opportunities")
                    for key in ("review","optional","","opportunities","remove_override"):
                        control.select_option(key)
                        self.assertEqual(control.input_value(),key)
                        if key in ("review","remove_override"):
                            actions=("conflict","default_review") if key=="review" else ("remove_override",)
                            rows=tab.locator("#advisor-table tbody > tr:visible")
                            self.assertTrue(all(action in actions for action in
                                                rows.evaluate_all("(rows)=>rows.map(r=>r.dataset.action)")))
                    self.assertFalse(tab.locator("#advisor-extra-filters").is_visible())
                    tab.locator("#advisor-filter-toggle").click()
                    self.assertEqual(tab.locator("#advisor-extra-filters #finding-type").count(),0)
                    tab.locator("#readiness").select_option("blocked")
                    self.assertEqual(tab.locator("#advisor-filter-count").inner_text(),"1")
                    tab.locator("#clear").click()
                    self.assertEqual(control.input_value(),"opportunities")
                    self.assertFalse(tab.locator("#advisor-filter-count").is_visible())
                    for width in (320,390,1440):
                        tab.set_viewport_size({"width":width,"height":900})
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                        if width<760:
                            grid=tab.locator("#advisor-table [data-mobile-records]")
                            self.assertEqual(grid.count(),1)
                            scroll=grid.locator(".table-scroll")
                            self.assertLessEqual(scroll.evaluate("(el)=>el.scrollWidth-el.clientWidth"),2)
                            self.assertEqual(grid.locator("table").evaluate("(el)=>getComputedStyle(el).display"),"block")
                finally:
                    browser.close()
            self.assertEqual(snapshot.read_bytes(),original)

    def test_device_comparison_puts_changed_settings_before_collection_evidence(self):
        bundle=synthetic_bundle()
        records=bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        for sid, vlan_name in (("3","Reference test"),("4","Comparison test")):
            record=next(row for row in records if row["scope"]==sid)
            record["effective_view"]["profiles"]["777"]={"vlan":777,"name":vlan_name}
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            snapshot=Path(directory)/name
            snapshot.write_text(json.dumps(bundle))
            original=snapshot.read_bytes()
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    self.assertEqual(tab.goto(address+"compare?"+urlencode({"snapshot":name,"persona":"ACCESS_SWITCH","left":"3","right":"4","module":"layer2-vlan"})).status,200)
                    evidence=tab.locator("#comparison-module-evidence")
                    self.assertFalse(evidence.evaluate("(el)=>el.open"))
                    findings=tab.locator("#comparison-findings")
                    row=findings.locator("tbody > tr").filter(has_text="777")
                    self.assertEqual(row.count(),1)
                    self.assertIn("name",row.locator("td").nth(1).inner_text())
                    self.assertTrue(row.is_visible())
                    row.get_by_role("button",name="Review").click()
                    inspector=tab.locator("#workspace-inspector-body")
                    inspector.get_by_text("Reference test",exact=True).first.wait_for(state="visible")
                    self.assertIn("Comparison test",inspector.inner_text())
                    tab.keyboard.press("Escape")
                    evidence.locator(":scope > summary").click()
                    self.assertTrue(evidence.locator("table").is_visible())
                    for width in (390,1440):
                        tab.set_viewport_size({"width":width,"height":900})
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                    self.assertEqual(tab.goto(address+"scopes?"+urlencode({"snapshot":name,"persona":"ACCESS_SWITCH","mode":"vlan-lifecycle","identity":"1"})).status,200)
                    worklist=tab.locator("#vlan-lifecycle-worklist")
                    self.assertEqual(worklist.locator("th").nth(1).inner_text().strip(),"Review state")
                    self.assertGreater(worklist.locator("td:nth-child(2) .tag").count(),0)
                finally:
                    browser.close()
            self.assertEqual(snapshot.read_bytes(),original)

    def test_library_visibility_and_matrix_use_single_context_controls(self):
        bundle=synthetic_bundle()
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            snapshot=Path(directory)/name
            snapshot.write_text(json.dumps(bundle))
            original=snapshot.read_bytes()
            with served(Workspace(directory)) as address, sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    self.assertEqual(tab.goto(address+"library?"+urlencode({"snapshot":name,"module":"layer2-vlan"})).status,200)
                    visibility=tab.locator('select[name="visibility"]')
                    self.assertEqual(visibility.count(),1)
                    visibility.select_option("unknown_devices")
                    tab.get_by_role("button",name="Filter profiles",exact=True).click()
                    self.assertEqual(tab.locator('select[name="visibility"]').input_value(),"unknown_devices")
                    self.assertEqual(tab.goto(address+"library?"+urlencode({"snapshot":name,"mode":"assignment-matrix","persona":"ACCESS_SWITCH","module":"layer2-vlan"})).status,200)
                    form=tab.locator("form[data-scope-filters]")
                    self.assertEqual(form.count(),1)
                    self.assertEqual(form.locator("button[type=submit]").count(),1)
                    persona=form.locator('select[name="persona"]')
                    cohort=form.locator('select[name="cohort"]')
                    persona.select_option("CAMPUS_AP")
                    expected=[""]+[s["id"] for s in bundle["results"]["CAMPUS_AP"]["scopes"] if s["kind"] in ("global","collection","site","group","device")]
                    self.assertEqual(cohort.locator("option").evaluate_all("(items)=>items.map(o=>o.value)"),expected)
                    form.get_by_role("button",name="Compare",exact=True).click()
                    self.assertEqual(tab.locator('select[name="persona"]').input_value(),"CAMPUS_AP")
                    summary=tab.locator("details").filter(has=tab.locator("summary",has_text="Current window summary"))
                    self.assertFalse(summary.evaluate("(el)=>el.open"))
                    summary.locator(":scope > summary").click()
                    self.assertTrue(summary.locator("table").is_visible() or summary.locator("[data-table-empty]").is_visible())
                    self.assertEqual(summary.locator("[data-table-search]").count(),0)
                finally:
                    browser.close()
            self.assertEqual(snapshot.read_bytes(),original)

    def test_device_and_nac_remove_redundant_navigation(self):
        bundle=synthetic_bundle()
        row=next(r for r in bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"] if r["scope"]=="3")
        row["effective_view"]={"status":"request_rejected","http_error":400,"profiles":{}}
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            snapshot=Path(directory)/name
            snapshot.write_text(json.dumps(bundle))
            original=snapshot.read_bytes()
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    self.assertEqual(tab.goto(address+"scopes?"+urlencode({"snapshot":name,"mode":"device","persona":"ACCESS_SWITCH","device":"3"})).status,200)
                    actions=tab.locator("section").filter(has=tab.get_by_role("heading",name="Device review actions",exact=True))
                    self.assertEqual(actions.locator('a[href*="view=diagnostics"]').count(),1)
                    specialized=actions.locator("details")
                    self.assertFalse(specialized.evaluate("(el)=>el.open"))
                    specialized.locator("summary").click()
                    self.assertTrue(specialized.get_by_role("link",name="Review routing configuration").is_visible())
                    self.assertEqual(tab.goto(address+"nac?"+urlencode({"snapshot":name})).status,200)
                    self.assertEqual(tab.locator("main [data-page-section-nav]").count(),1)
                    self.assertEqual(tab.locator("main .section-index").count(),0)
                    registrations=tab.locator("#nac-registrations")
                    self.assertEqual(registrations.get_by_text("Duplicate MAC",exact=True).count(),2)
                    self.assertEqual(registrations.get_by_text("1 unresolved tags",exact=True).count(),1)
                    self.assertEqual(tab.locator("[data-nac-task]:visible").count(),1)
                    self.assertFalse(tab.locator("#nac-services").is_visible())
                    for task in ("nac-policies","nac-tags","nac-vlan","nac-roles","nac-services"):
                        tab.locator(f'nav[aria-label="NAC worklists"] a[href="#{task}"]').click()
                        self.assertTrue(tab.locator("#"+task).is_visible())
                        self.assertEqual(tab.locator("[data-nac-task]:visible").count(),1)
                    tab.go_back()
                    self.assertTrue(tab.locator("#nac-roles").is_visible())
                    tab.reload()
                    self.assertTrue(tab.locator("#nac-roles").is_visible())
                    self.assertEqual(tab.locator("[data-nac-task]:visible").count(),1)
                    for width in (390,1440):
                        tab.set_viewport_size({"width":width,"height":900})
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                finally:
                    browser.close()
            self.assertEqual(snapshot.read_bytes(),original)

    def test_engineering_workflows_have_one_task_picker_and_heading(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            snapshot=Path(directory)/name
            snapshot.write_text(json.dumps(synthetic_bundle()))
            original=snapshot.read_bytes()
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844})
                    for task,title in (("ports","Port consolidation"),("shadow","Scope precedence"),
                                       ("variants","Policy variants"),("rules","Policy rule review"),
                                       ("duplicates","Duplicate Library profiles"),("references","Reference review"),
                                       ("resolved","Observed references")):
                        self.assertEqual(tab.goto(address+"advanced?"+urlencode({"snapshot":name,"workflow":task})).status,200)
                        self.assertEqual(tab.locator("main h1").inner_text(),title)
                        picker=tab.locator(".engineering-task-picker")
                        self.assertEqual(picker.count(),1)
                        self.assertEqual(picker.locator("select").input_value(),task)
                        self.assertEqual(tab.locator("main .workflow-tabs,main nav[aria-label='Engineering workbenches']").count(),0)
                        self.assertEqual(tab.locator("main").get_by_text("Saved filters",exact=True).count(),0)
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    self.assertEqual(picker.get_by_role("button",name="Open task").count(),0)
                    with tab.expect_navigation():
                        picker.locator("select").select_option("variants")
                    self.assertEqual(tab.locator("main h1").inner_text(),"Policy variants")
                    self.assertEqual(parse_qs(urlsplit(tab.url).query)["snapshot"],[name])
                finally:
                    browser.close()
            self.assertEqual(snapshot.read_bytes(),original)
