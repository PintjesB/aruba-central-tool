"""Browser regression for the shared inspector. Run with Playwright and Chromium."""
import unittest
import shutil
import importlib.util

from aruba_central.workspace_catalog import TOOL_GROUPS
from aruba_central.workspace_ui import page, table, tr, inspect, raw, setting_value, diff_table
from aruba_central.workspace_views import vlan_explanation


class SettingDisplayTests(unittest.TestCase):
    def test_values_preserve_types_and_escape_central_data(self):
        html = setting_value({"description": "<script>alert(1)</script>", "flags": [False, None, "", {}, []]})
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        for label in ("False", "Null", "Empty string", "Empty object", "Empty list"):
            self.assertIn(label, html)
        self.assertIn("value-object", html)
        self.assertIn("value-list", html)
        self.assertIn("Not returned", diff_table([{"path": ["flag"], "reference_value": False}]))


@unittest.skipUnless(importlib.util.find_spec("playwright"), "Optional browser test requires Playwright")
class BrowserLayoutTests(unittest.TestCase):
    def test_inspector_has_one_vertical_scroll_owner(self):
        from playwright.sync_api import sync_playwright

        saved = {"vlan": 1000}
        effective = {"vlan": 1000, "name": "VOICE", "enable": True, "dhcpv4-snooping": {"enable": False}}
        reference = {**effective, "igmp": {"snooping": False}, "mld": {"snooping": False}}
        content = (vlan_explanation(saved, reference, effective)
                   + table(("Scope", "Result"), [tr(f"Scope {i}", "Captured") for i in range(45)], search=True)
                   + raw({"evidence": ["Captured field " + str(i) for i in range(120)]}))
        html = page("Layout test", "<section>" + inspect("VLAN 1000", content)
                    + "<p>" + "</p><p>".join("Background row " + str(i) for i in range(100)) + "</p></section>")
        with sync_playwright() as pw:
            executable = shutil.which("google-chrome") or shutil.which("chromium")
            browser = pw.chromium.launch(executable_path=executable, args=["--no-sandbox"])
            try:
                for width, height in ((1440, 900), (850, 780), (390, 844)):
                    with self.subTest(width=width):
                        view = browser.new_page(viewport={"width": width, "height": height})
                        view.set_content(html)
                        view.locator("[data-inspect]").click()
                        self.assertEqual(view.locator("#workspace-inspector-title").inner_text(), "VLAN 1000")
                        self.assertTrue(view.locator("#workspace-close").is_visible())
                        self.assertEqual(view.locator("#workspace-inspector-body [data-page]").inner_text(), "Page 1 / 2")
                        view.locator("#workspace-inspector-body [data-next]").click()
                        self.assertEqual(view.locator("#workspace-inspector-body [data-page]").inner_text(), "Page 2 / 2")
                        view.locator("#workspace-inspector-body details.raw summary").click()
                        result = view.evaluate("""() => {
                            const dialog = document.querySelector('.inspector');
                            const body = document.querySelector('#workspace-inspector-body');
                            const overflow = [...body.querySelectorAll('*')].filter(el =>
                                el.clientHeight > 0 && el.scrollHeight > el.clientHeight + 2 &&
                                ['scroll','auto'].includes(getComputedStyle(el).overflowY));
                            return {locked: getComputedStyle(document.documentElement).overflowY,
                                dialogOverflow: getComputedStyle(dialog).overflowY,
                                bodyOverflow: getComputedStyle(body).overflowY,
                                bodyScrolls: body.scrollHeight > body.clientHeight,
                                nested: overflow.map(el => el.className || el.tagName)};
                        }""")
                        self.assertEqual(result["locked"], "hidden")
                        self.assertEqual(result["dialogOverflow"], "hidden")
                        self.assertEqual(result["bodyOverflow"], "auto")
                        self.assertTrue(result["bodyScrolls"])
                        self.assertEqual(result["nested"], [])
                        self.assertTrue(view.locator("#workspace-close").is_in_viewport() if hasattr(view.locator("#workspace-close"), "is_in_viewport") else view.locator("#workspace-close").bounding_box()["y"] >= 0)
                        view.keyboard.press("Escape")
                        view.wait_for_function("!document.documentElement.classList.contains('inspector-open')")
                        self.assertEqual(view.locator("[data-inspect]").evaluate("(el) => el === document.activeElement"), True)
                        view.locator("[data-inspect]").click()
                        self.assertEqual(view.locator("#workspace-inspector-body").evaluate("(el) => el.scrollTop"), 0)
                        view.close()
            finally:
                browser.close()


    def test_engineering_workflow_port_mapping_and_library_duplicate_review(self):
        import json
        import tempfile
        from pathlib import Path
        from playwright.sync_api import sync_playwright
        from aruba_central.config_app import Workspace, handler_for
        from http.server import ThreadingHTTPServer
        import threading
        from urllib.parse import urlencode
        from test_consolidation import fixture
        from aruba_central.workspace_views import port_group_label
        data = fixture()
        entry = data["results"]["ACCESS_SWITCH"]
        settings = {"switchport": {"access-vlan": 10}, "routing": False}
        def captured(profiles):
            return {"status": "list_parsed", "profiles": profiles}
        def scope(sid, profiles):
            return {"scope": sid, "scope_kind": "device",
                    "local_view": captured(profiles), "effective_view": captured(profiles)}
        entry["modules"]["ethernet-interfaces"] = {"device_scope_only": True, "scope_results": [
            scope("3", {"1/1/1": {"name": "1/1/1", **settings},
                        "1/1/2": {"name": "1/1/2", "description": "desk", **settings}}),
            scope("4", {"1/1/3": {"name": "1/1/3", **settings}})]}
        profiles = {name: {"profile-name": name, **settings} for name in ("Access-A", "Access-B")}
        data["library"]["modules"]["sw-port-profiles"] = captured(profiles)
        entry["modules"]["sw-port-profiles"] = {"scope_results": [scope("3", profiles), scope("4", {})]}
        self.assertEqual(port_group_label(settings), "Access VLAN 10")
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(data))
            workspace = Workspace(directory)
            executable = shutil.which("google-chrome") or shutil.which("chromium")
            browser = pw.chromium.launch(executable_path=executable, args=["--no-sandbox"])
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            root = f"http://127.0.0.1:{server.server_port}/{workspace.token}/advanced?"
            try:
                view = browser.new_page(viewport={"width": 1280, "height": 800})
                from unittest.mock import patch
                with patch("aruba_central.advanced_review.duplicate_migration_preview", side_effect=AssertionError("Unselected migration detail must not be generated")):
                    self.assertEqual(view.goto(root + urlencode({"snapshot": name, "workflow": "ports"})).status, 200)
                self.assertEqual(view.locator("section[data-panel]").count(), 1)
                self.assertEqual(view.locator("section[data-panel]").get_attribute("data-panel"), "ports")
                self.assertIn("Access VLAN 10", view.locator("section[data-panel]").inner_text())
                self.assertIn("3 ports", view.locator("section[data-panel]").inner_text())
                view.get_by_role("button", name="Review mapping").click()
                view.locator("[data-port-profile]").select_option("Access-B")
                self.assertEqual(view.locator("#workspace-inspector-body [data-port-target]").all_text_contents(), ["Access-B"] * 3)
                self.assertIn("Port dependencies", view.locator("#workspace-inspector-body").inner_text())
                view.locator("#workspace-close").click()
                self.assertEqual(view.goto(root + urlencode({"snapshot": name, "workflow": "duplicates"})).status, 200)
                self.assertEqual(view.locator("section[data-panel]").get_attribute("data-panel"), "duplicates")
                self.assertIn("Access-A", view.locator("section[data-panel]").inner_text())
                view.get_by_role("button", name="Plan consolidation").click()
                view.locator("[data-keep]").select_option("Access-A")
                self.assertIn("Access-B", view.locator("[data-migration-summary]").inner_text())
                self.assertIn("Affected device visibility", view.locator("[data-migration-summary]").inner_text())
                self.assertIn("Unresolved recipient observations", view.locator("[data-migration-summary]").inner_text())
                self.assertNotIn("Access-A:", view.locator("[data-migration-summary]").inner_text())
            finally:
                browser.close()
                server.shutdown()
                server.server_close()
                thread.join()


    def test_workspace_navigation_filters_and_preview(self):
        import copy
        import json
        import tempfile
        from pathlib import Path
        from playwright.sync_api import sync_playwright
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture

        data = fixture()
        second = copy.deepcopy(data["results"]["ACCESS_SWITCH"])
        second["modules"] = {"system-info": second["modules"]["system-info"]}
        for scope in second["scopes"]:
            scope["id"] = str(int(scope["id"]) + 100)
            scope["name"] = "AP " + scope["name"]
        for scope in second["modules"]["system-info"]["scope_results"]:
            scope["scope"] = str(int(scope["scope"]) + 100)
        data["results"]["CAMPUS_AP"] = second
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(data))
            w = Workspace(directory)
            q = {"snapshot": name}
            executable = shutil.which("google-chrome") or shutil.which("chromium")
            browser = pw.chromium.launch(executable_path=executable, args=["--no-sandbox"])
            try:
                screens = {
                    "overview": w.home(q), "overrides": w.overrides(q), "advisor": w.advisor(q),
                    "engineering": w.advanced(q), "configuration": w.report(q), "inventory": w.scopes(q),
                    "library": w.library(q), "collection": w.library({**q, "module": "layer2-vlan"}),
                    "compare": w.comparison(q), "coverage": w.coverage(q),
                }
                for screen, html in screens.items():
                    with self.subTest(screen=screen):
                        view = browser.new_page(viewport={"width": 1280, "height": 800})
                        view.set_default_timeout(5000)
                        errors = []
                        view.on("pageerror", lambda error: errors.append(str(error)))
                        view.set_content(html)
                        self.assertEqual(view.locator(".snapshot-picker").count(), 1)
                        self.assertEqual(view.locator("main h1").count(), 1)
                        self.assertEqual(view.locator("[aria-current=page]").count(), 1)
                        self.assertEqual(view.locator("#snapshot-slot .snapshot-picker").count(), 1)
                        self.assertLessEqual(view.evaluate("document.documentElement.scrollWidth"), 1282)
                        if screen in ("overview", "overrides", "advisor"):
                            # Synthetic fixture only. Captured for visual design review.
                            import os
                            preview_dir = os.environ.get("CENTRAL_UI_PREVIEW_DIR")
                            if preview_dir:
                                Path(preview_dir).mkdir(parents=True, exist_ok=True)
                                view.screenshot(path=str(Path(preview_dir) / (screen + ".png")))
                        if screen == "overview":
                            self.assertEqual(view.locator(".dashboard-tasks a").count(),4)
                            self.assertEqual(view.locator(".metric-link").count(),3)
                            self.assertIn("kind=device",view.locator(".metric-link").first.get_attribute("href"))
                            group=view.locator('[data-nav-group="Explore configuration"]')
                            group.locator(".nav-group-toggle").click()
                            self.assertFalse(group.locator(".nav-group-items").is_visible())
                            group.locator(".nav-group-toggle").click()
                            self.assertTrue(group.locator(".nav-group-items").is_visible())
                            self.assertEqual(view.locator(".opportunity-row").count(), 3)
                            self.assertIn("finding=remove_override", view.locator(".opportunity-row").first.get_attribute("href"))
                            view.locator("#workspace-menu").click()
                            self.assertTrue(view.locator("html").evaluate("(el)=>el.classList.contains('compact-nav')"))
                            self.assertEqual(view.locator('.sidebar a[data-nav="Library"]').get_attribute("aria-label"), "Library")
                            view.locator("#workspace-menu").click()
                            view.keyboard.press("Control+k")
                            self.assertTrue(view.locator("#workspace-palette").is_visible())
                            view.locator("#command-query").fill("library")
                            self.assertGreaterEqual(view.locator("#command-results a").count(), 2)
                            self.assertEqual(view.locator('#command-results a[aria-label="Library"]').count(), 1)
                            self.assertEqual(view.locator('#command-results a[aria-label="Library assignments"]').count(), 1)
                            view.locator("#command-query").fill("ssid")
                            self.assertEqual(view.locator('#command-results a[data-command-kind="tool"]').count(), 1)
                            self.assertIn("mode=wireless",view.locator('#command-results a[data-command-kind="tool"]').get_attribute("href"))
                            self.assertEqual(view.locator('#command-results a[data-command-kind="snapshot"]').count(),2)
                            view.keyboard.press("Escape")
                            self.assertFalse(view.locator("#workspace-palette").is_visible())
                            launcher=view.locator("[data-tool-launcher]")
                            self.assertEqual(launcher.locator("[data-tool-category]").count(), len(TOOL_GROUPS))
                            self.assertEqual(launcher.locator(".tool-card").count(), sum(len(labels) for _, labels in TOOL_GROUPS))
                            self.assertEqual(launcher.locator(".tool-card:visible").count(),0)
                            category=launcher.locator("[data-tool-category]").first
                            category.locator("summary").click()
                            self.assertEqual(category.locator(".tool-card:visible").count(),5)
                            launcher.locator("[data-tool-filter]").fill("bgp")
                            self.assertEqual(launcher.locator(".tool-card:visible").count(),1)
                            self.assertIn("mode=routing",launcher.locator(".tool-card:visible").get_attribute("href"))
                            launcher.locator("[data-tool-filter]").fill("not-a-tool")
                            self.assertTrue(launcher.locator("[data-tool-empty]").is_visible())
                            launcher.locator("[data-tool-filter]").fill("")
                            self.assertTrue(category.evaluate("(el)=>el.open"))
                            self.assertEqual(launcher.locator(".tool-card:visible").count(),5)
                            view.locator("#workspace-theme").click()
                            self.assertEqual(view.locator("html").get_attribute("data-theme"), "dark")
                            view.locator("#workspace-theme").click()
                            self.assertEqual(view.locator("html").get_attribute("data-theme"), "light")
                        if screen in ("overrides", "compare", "configuration"):
                            form = view.locator("form[data-scope-filters]")
                            self.assertEqual(form.count(), 1)
                            self.assertEqual(form.locator("button[type=submit]").count(), 1)
                            form.locator("[name=persona]").select_option("CAMPUS_AP")
                            self.assertEqual(form.locator("[name=module] option").evaluate_all("(items) => items.map(o => o.value)"), ["", "system-info"])
                            if screen == "overrides":
                                self.assertIn("103", form.locator("[name=device] option").evaluate_all("(items) => items.map(o => o.value)"))
                                self.assertNotIn("3", form.locator("[name=device] option").evaluate_all("(items) => items.map(o => o.value)"))
                        if screen == "advisor":
                            self.assertEqual(view.locator("#action-tabs").count(), 0)
                            self.assertEqual(view.locator("#advisor-table thead th").nth(2).inner_text(),"Recommendation")
                            self.assertEqual(view.locator(".advisor-head h2").inner_text(),"Recommendations")
                            self.assertFalse(view.locator("#advisor-extra-filters").is_visible())
                            self.assertFalse(view.locator("#advisor-selection").is_visible())
                            view.locator("#advisor-filter-toggle").click()
                            self.assertTrue(view.locator("#advisor-extra-filters").is_visible())
                            view.locator("#readiness").select_option("blocked")
                            self.assertEqual(view.locator("#advisor-filter-count").inner_text(),"1")
                            view.locator("#clear").click()
                            self.assertFalse(view.locator("#advisor-filter-count").is_visible())
                            self.assertTrue(view.locator("#advisor-extra-filters").is_visible())
                            view.locator("#finding-type").select_option("remove_override")
                            visible = view.locator("#advisor-table tbody > tr:visible")
                            self.assertGreater(visible.count(), 0)
                            self.assertTrue(all(x == "remove_override" for x in visible.evaluate_all("(rows) => rows.map(r=>r.dataset.action)")))
                            self.assertFalse(view.locator("#select-visible").is_visible())
                            self.assertFalse(view.locator("#advisor-table th").first.is_visible())
                            self.assertTrue(view.locator("#open-preview").is_disabled())
                            view.locator("#finding-type").select_option("reuse_library")
                            view.locator("#select-visible").click()
                            view.locator("#open-preview").click()
                            self.assertTrue(view.locator("#plan-dialog").is_visible())
                            self.assertEqual(view.locator(".plan-content").evaluate("(el)=>getComputedStyle(el).overflowY"), "auto")
                            self.assertTrue(view.locator("#export-plan").is_enabled())
                            view.keyboard.press("Escape")
                            self.assertFalse(view.locator("#plan-dialog").is_visible())
                            self.assertIn("Bulk review summary", view.locator("#preview").inner_text())
                            # Synthetic conflicting selection: both proposals touch
                            # the same identity at the same scope.
                            view.locator("#finding-type").select_option("")
                            view.locator("#clear-selection").click()
                            view.evaluate("""() => {
                                const checks=[...document.querySelectorAll('.choose:not(:disabled)')];
                                const a=checks[0], b=checks[1];
                                const plan=JSON.parse(a.dataset.plan);
                                a.dataset.plan=JSON.stringify({...plan,action:'reuse_library'});
                                b.dataset.plan=JSON.stringify({...plan,id:'conflicting-test',action:'reuse_library'});
                                a.checked=b.checked=true;
                                a.dispatchEvent(new Event('change'));
                            }""")
                            view.locator("#open-preview").click()
                            self.assertIn("Resolve overlapping proposals", view.locator("#preview").inner_text())
                            self.assertTrue(view.locator("#export-plan").is_disabled())
                            view.keyboard.press("Escape")
                            # Distinct selected proposals connected by observed
                            # effective dependencies are ordered prerequisite first.
                            view.locator("#clear-selection").click()
                            view.evaluate("""() => {
                                const checks=[...document.querySelectorAll('.choose:not(:disabled)')];
                                const a=checks[0], b=checks[1];
                                const plan=JSON.parse(a.dataset.plan);
                                const base={...plan, action:'reuse_library', fallbacks:[], sources:[]};
                                const dep=(source,target)=>({persona:plan.persona,source_module:plan.module,
                                    source,target_module:plan.module,target,status:'observed',
                                    source_view:'effective',device:'Test device'});
                                a.dataset.plan=JSON.stringify({...base,id:'consumer',identity:'consumer',
                                    dependency_review:{dependencies:[dep('consumer','prerequisite')]}});
                                b.dataset.plan=JSON.stringify({...base,id:'prerequisite',identity:'prerequisite',
                                    dependency_review:{dependencies:[]}});
                                a.checked=b.checked=true;a.dispatchEvent(new Event('change'));
                            }""")
                            view.locator("#open-preview").click()
                            self.assertIn("prerequisite", view.locator("#preview").inner_text())
                            phases = view.locator("#preview section > ol > li")
                            self.assertTrue(phases.nth(0).inner_text().index("prerequisite") < phases.nth(0).inner_text().index("consumer"))
                            self.assertTrue(phases.nth(2).inner_text().index("consumer") < phases.nth(2).inner_text().index("prerequisite"))
                            self.assertTrue(view.locator("#export-plan").is_enabled())
                            view.keyboard.press("Escape")
                            view.evaluate("""() => {
                                const checks=[...document.querySelectorAll('.choose:not(:disabled)')];
                                const b=checks[1], plan=JSON.parse(b.dataset.plan);
                                plan.dependency_review.dependencies=[{persona:plan.persona,source_module:plan.module,
                                    source:'prerequisite',target_module:plan.module,target:'consumer',
                                    status:'observed',source_view:'effective',device:'Test device'}];
                                b.dataset.plan=JSON.stringify(plan);b.dispatchEvent(new Event('change'));
                            }""")
                            view.locator("#open-preview").click()
                            self.assertIn("Dependency cycle or blocked order", view.locator("#preview").inner_text())
                            self.assertTrue(view.locator("#export-plan").is_disabled())
                            view.keyboard.press("Escape")
                        self.assertEqual(errors, [])
                        view.set_viewport_size({"width": 390, "height": 844})
                        self.assertLessEqual(view.evaluate("document.documentElement.scrollWidth"), 392)
                        if screen == "overview":
                            view.locator("#workspace-menu").click()
                            self.assertEqual(view.locator("#workspace-menu").get_attribute("aria-expanded"), "true")
                            self.assertTrue(view.locator("#workspace-nav-close").is_visible())
                            view.locator("#workspace-nav-close").click()
                            self.assertEqual(view.locator("#workspace-menu").get_attribute("aria-expanded"), "false")
                        view.close()
            finally:
                browser.close()




    def test_table_view_controls_preserve_search_paging_and_inspector_actions(self):
        from playwright.sync_api import sync_playwright
        content = table(("Profile","Device","Module","Status","Action"), [
            tr("Profile "+str(i),"Switch "+str(i),"VLAN","Observed",inspect("Details "+str(i),"<p>Private detail</p>"))
            for i in range(45)],search=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                for width in (1440,390):
                    tab=browser.new_page(viewport={"width":width,"height":900})
                    tab.set_content(page("View controls",content))
                    grid=tab.locator("[data-paginated]")
                    grid.locator("[data-table-view] summary").click()
                    grid.locator("[data-compact-table]").check()
                    self.assertIn("compact-table",grid.get_attribute("class"))
                    grid.get_by_label("Device",exact=True).uncheck()
                    self.assertFalse(grid.locator("thead th").nth(1).is_visible())
                    self.assertEqual(grid.locator("tbody tr:visible td:nth-child(2):visible").count(),0)
                    self.assertEqual(grid.get_by_label("Action",exact=True).count(),0)
                    grid.locator("[data-table-view] summary").click()
                    grid.locator("[data-next]").click()
                    self.assertEqual(grid.locator("tbody tr:visible").count(),15)
                    self.assertEqual(grid.locator("tbody tr:visible td:nth-child(2):visible").count(),0)
                    grid.locator("[data-table-search]").fill("Switch 44")
                    self.assertEqual(grid.locator("tbody tr:visible").count(),1)
                    grid.locator("tbody tr:visible [data-inspect]").click()
                    self.assertEqual(tab.locator("#workspace-inspector-title").inner_text(),"Details 44")
                    tab.locator("#workspace-close").click()
                    grid.locator("[data-table-view] summary").click()
                    grid.locator("[data-reset-table-view]").click()
                    self.assertIsNone(grid.locator("thead th").nth(1).get_attribute("hidden"))
                    self.assertTrue(grid.locator("tbody tr:visible td:nth-child(2)").first.is_visible())
                    self.assertNotIn("compact-table",grid.get_attribute("class"))
                    self.assertEqual(grid.locator("tbody tr:visible").count(),1)
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                    tab.close()
            finally:
                browser.close()



    def test_default_hidden_columns_preserve_search_export_and_reset(self):
        import csv
        from playwright.sync_api import sync_playwright
        content=table(("Profile","Device","Status","Action"),
                      [tr("Office","Switch 1","Observed","Review"),
                       tr("Guest","Switch 2","Unknown","Review")],
                      search=True,default_hidden=("Device","Action"))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                tab=browser.new_page(accept_downloads=True)
                tab.set_content(page("Default columns",content))
                grid=tab.locator("[data-paginated]")
                self.assertFalse(grid.locator("thead th").nth(1).is_visible())
                self.assertTrue(grid.locator("thead th").nth(3).is_visible())
                grid.locator("[data-table-search]").fill("Switch 2")
                self.assertEqual(grid.locator("tbody tr:visible").count(),1)
                with tab.expect_download() as downloaded:
                    grid.locator("[data-export-csv]").click()
                with downloaded.value.path().open(encoding="utf-8-sig",newline="") as stream:
                    rows=list(csv.reader(stream))
                self.assertEqual(rows,[["Profile","Device","Status","Action"],["Guest","Switch 2","Unknown","Review"]])
                self.assertEqual(downloaded.value.suggested_filename,"central-worklist-profile-device-status-filtered.csv")
                self.assertIsNone(grid.locator(".table-scroll").get_attribute("tabindex"))
                grid.locator("[data-table-view] summary").click()
                grid.get_by_label("Device",exact=True).check()
                self.assertTrue(grid.locator("thead th").nth(1).is_visible())
                grid.locator("[data-reset-table-view]").click()
                self.assertFalse(grid.locator("thead th").nth(1).is_visible())
                self.assertEqual(grid.locator("tbody tr:visible").count(),1)
            finally:
                browser.close()

    def test_server_filtered_grid_has_no_duplicate_search(self):
        import csv
        from playwright.sync_api import sync_playwright
        content=table(("Profile","Device","Status","Action"),
                      [tr("Profile "+str(i),"Switch "+str(i),"Observed","Review") for i in range(45)],
                      search=True,local_search=False)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                tab=browser.new_page(accept_downloads=True)
                tab.set_content(page("Server filtered grid",content))
                grid=tab.locator("[data-paginated]")
                self.assertEqual(grid.locator("[data-table-search]").count(),0)
                self.assertEqual(grid.locator("[data-table-count]").inner_text(),"45 loaded records")
                grid.locator("[data-next]").click()
                self.assertEqual(grid.locator("tbody tr:visible").count(),15)
                grid.locator('[data-sort-column="0"]').click()
                self.assertEqual(grid.locator("tbody tr:visible").count(),30)
                with tab.expect_download() as downloaded:
                    grid.get_by_role("button",name="Export batch CSV").click()
                with downloaded.value.path().open(encoding="utf-8-sig",newline="") as stream:
                    rows=list(csv.reader(stream))
                self.assertEqual(len(rows),46)
                self.assertEqual(rows[0],["Profile","Device","Status","Action"])
                self.assertEqual(downloaded.value.suggested_filename,"central-worklist-profile-device-status-batch.csv")
            finally:
                browser.close()

    def test_mobile_drawer_and_section_navigation(self):
        from playwright.sync_api import sync_playwright
        from aruba_central.workspace_ui import navigation, intro
        html=page("Overview",intro("Overview") + "".join(f'<section><h2>Section {i}</h2><p style="min-height:360px">Review</p></section>' for i in range(1,5)),navigation("/local/","config-audit-example.json"))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                tab=browser.new_page(viewport={"width":390,"height":844})
                tab.set_content(html)
                tab.locator("#workspace-menu").click()
                self.assertTrue(tab.locator("#workspace-nav-scrim").is_visible())
                self.assertTrue(tab.locator(".app-body").evaluate("el=>el.inert"))
                self.assertTrue(tab.locator("#workspace-nav-close").evaluate("el=>el===document.activeElement"))
                tab.locator("#workspace-nav-scrim").click(position={"x":370,"y":300})
                self.assertFalse(tab.locator("#workspace-nav-scrim").is_visible())
                self.assertFalse(tab.locator(".app-body").evaluate("el=>el.inert"))
                tab.locator("#workspace-menu").click()
                tab.keyboard.press("Escape")
                self.assertTrue(tab.locator("#workspace-menu").evaluate("el=>el===document.activeElement"))
                self.assertFalse(tab.locator(".section-index").evaluate("el=>el.open"))
                tab.locator(".section-index > summary").click()
                index=tab.get_by_role("navigation",name="Page sections")
                index.get_by_role("button",name="Section 3",exact=True).click()
                self.assertEqual(tab.evaluate("document.activeElement.textContent"),"Section 3")
                self.assertGreater(tab.evaluate("window.scrollY"),300)
                self.assertGreaterEqual(tab.get_by_role("heading",name="Section 3").bounding_box()["y"],58)
                index.get_by_role("button",name="Back to top").click()
                self.assertEqual(tab.evaluate("window.scrollY"),0)
                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                tab.set_viewport_size({"width":1440,"height":900})
                tab.locator("#workspace-menu").click()
                self.assertTrue(tab.locator("html").evaluate("el=>el.classList.contains('compact-nav')"))
                tab.close()
            finally:
                browser.close()


    def test_wide_matrix_review_action_remains_accessible(self):
        from playwright.sync_api import sync_playwright
        content = table(("Device","Configuration","Global reference","Fallback","Assessment","Action"),[
            tr("Switch A","Example configuration","Matching observed fields","Not established",
               "Verify before removal",inspect("Review exact profile","<p>Captured evidence</p>","Compare settings"))],
            search=True,style="wide-test")
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                for width in (1280,390):
                    tab=browser.new_page(viewport={"width":width,"height":800})
                    tab.set_content(page("Wide worklist",content,extra_css=".wide-test{min-width:1800px}"))
                    scroll=tab.locator(".table-scroll")
                    self.assertGreater(scroll.evaluate("el=>el.scrollWidth"),scroll.evaluate("el=>el.clientWidth"))
                    self.assertEqual(scroll.evaluate("el=>el.scrollLeft"),0)
                    action=tab.get_by_role("button",name="Compare settings")
                    if width==1280:
                        self.assertLessEqual(action.bounding_box()["x"]+action.bounding_box()["width"],
                                             scroll.bounding_box()["x"]+scroll.bounding_box()["width"]+2)
                    else:
                        self.assertEqual(action.locator("xpath=ancestor::td").evaluate("el=>getComputedStyle(el).position"),"static")
                        action.scroll_into_view_if_needed()
                        self.assertGreater(scroll.evaluate("el=>el.scrollLeft"),0)
                    action.click()
                    self.assertEqual(tab.locator("#workspace-inspector-title").inner_text(),"Review exact profile")
                    tab.locator("#workspace-close").click()
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                    tab.close()
            finally:
                browser.close()


    def test_empty_and_short_tables_use_compact_layout(self):
        from playwright.sync_api import sync_playwright
        content = ('<section><h2>Empty evidence</h2>' + table(("Object","State","Review"),[],search=True)
            + '</section><section><h2>Small summary</h2>' + table(("State","Count"),[tr("Observed","4")])
            + '</section><section><h2>Short worklist</h2>' + table(("Profile","State"),[tr("Office","Observed")],search=True)
            + '</section><section><h2>Selection</h2>' + table(("Select","Profile","Details","Review"),[
                tr('<input type="checkbox">',"Office","Test","Review")],search=True) + '</section>')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                tab=browser.new_page(viewport={"width":1440,"height":900})
                tab.set_content(page("Compact worklists",content))
                empty=tab.locator("[data-empty-grid]")
                self.assertFalse(empty.locator(".table-scroll").is_visible())
                self.assertFalse(empty.locator("[data-table-search]").is_visible())
                self.assertTrue(empty.get_by_text("No records in this view.").is_visible())
                small=tab.locator("[data-narrow-grid]").nth(1)
                self.assertLess(small.bounding_box()["width"], 500)
                short=tab.locator("[data-narrow-grid]").nth(2)
                self.assertFalse(short.locator("[data-page-size]").is_visible())
                self.assertEqual(short.locator("[data-table-search]").count(),0)
                self.assertEqual(short.locator("[data-table-view]").count(),0)
                self.assertEqual(short.locator("[data-table-count]").inner_text(),"1 record")
                self.assertTrue(short.locator("[data-export-csv]").is_enabled())
                self.assertTrue(short.locator("tbody tr").is_visible())
                self.assertLessEqual(tab.locator("[data-selection-grid] th").first.bounding_box()["width"],50)
                tab.set_viewport_size({"width":390,"height":844})
                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
            finally:
                browser.close()


    def test_mobile_native_filter_preserves_full_selected_value(self):
        from playwright.sync_api import sync_playwright
        long_label = "A very long captured configuration profile for an engineering task"
        content = ('<form class="filter-bar"><label>Profile<select name="profile">'
                   '<option value="long">' + long_label + '</option>'
                   '<option value="short">Office</option></select></label>'
                   '<label>Function<select name="function"><option>AP</option></select></label></form>')
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"), args=["--no-sandbox"])
            try:
                tab = browser.new_page(viewport={"width":390,"height":844})
                tab.set_content(page("Readable filters",content))
                field = tab.get_by_role("combobox",name="Profile")
                wrapper = tab.locator(".select-value-shell").first
                display = wrapper.locator(".select-value-display")
                self.assertEqual(field.input_value(),"long")
                self.assertTrue(display.is_visible())
                self.assertEqual(display.inner_text(),long_label)
                self.assertEqual(display.get_attribute("aria-hidden"),"true")
                self.assertLessEqual(display.evaluate("el=>el.scrollWidth-el.clientWidth"),2)
                self.assertEqual(tab.locator(".select-value-shell[data-wrapped-value]").count(),1)
                field.focus()
                self.assertTrue(field.evaluate("el=>document.activeElement===el"))
                field.select_option("short")
                self.assertFalse(display.is_visible())
                self.assertEqual(field.input_value(),"short")
                field.select_option("long")
                self.assertTrue(display.is_visible())
                tab.set_viewport_size({"width":1440,"height":900})
                display.wait_for(state="hidden")
                self.assertEqual(field.input_value(),"long")
                self.assertEqual(tab.evaluate("new FormData(document.querySelector('main form')).get('profile')"),"long")
                tab.set_viewport_size({"width":320,"height":844})
                display.wait_for(state="visible")
                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),322)
            finally:
                browser.close()

    def test_long_worklist_header_search_and_keyboard_scroll(self):
        from playwright.sync_api import sync_playwright
        content=table(("Device","Status","Review"),[tr("Switch "+str(i),"Observed",inspect("Evidence "+str(i),"<p>Captured data</p>")) for i in range(65)],search=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                for width in (1440,390):
                    tab=browser.new_page(viewport={"width":width,"height":844})
                    tab.set_content(page("Long worklist",content))
                    grid=tab.locator("[data-paginated]")
                    scroll=grid.locator(".table-scroll")
                    head=grid.locator("thead th").first
                    self.assertTrue(grid.evaluate("el=>el.hasAttribute('data-long-grid')"))
                    self.assertEqual(scroll.get_attribute("tabindex"),"0")
                    self.assertEqual(scroll.get_attribute("aria-label"),"Device, Status, Review")
                    self.assertGreater(scroll.evaluate("el=>el.scrollHeight"),scroll.evaluate("el=>el.clientHeight"))
                    scroll.evaluate("el=>el.scrollTop=200")
                    self.assertGreater(scroll.evaluate("el=>el.scrollTop"),0)
                    self.assertAlmostEqual(head.bounding_box()["y"],scroll.bounding_box()["y"]+1,delta=3)
                    grid.locator("[data-next]").click()
                    self.assertEqual(scroll.evaluate("el=>el.scrollTop"),0)
                    search=grid.locator("[data-table-search]")
                    search.fill("Switch 64")
                    self.assertEqual(grid.locator("tbody tr:visible").count(),1)
                    self.assertFalse(grid.locator("[data-page-size]").is_visible())
                    self.assertFalse(grid.evaluate("el=>el.hasAttribute('data-long-grid')"))
                    if width == 1440:
                        self.assertIsNone(scroll.get_attribute("tabindex"))
                    search.fill("not present")
                    self.assertFalse(scroll.is_visible())
                    self.assertTrue(grid.get_by_text("No matching records.").is_visible())
                    grid.get_by_role("button",name="Clear table search").click()
                    self.assertEqual(search.input_value(),"")
                    self.assertTrue(scroll.is_visible())
                    self.assertEqual(grid.locator("tbody tr:visible").count(),30)
                    search.fill("Switch 64")
                    search.press("Escape")
                    self.assertEqual(search.input_value(),"")
                    self.assertEqual(grid.locator("tbody tr:visible").count(),30)
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                    tab.close()
            finally:
                browser.close()


    def test_metric_status_typography_and_compact_action_layout(self):
        from playwright.sync_api import sync_playwright
        from aruba_central.workspace_ui import metrics
        content=metrics([("Qualified identities","Unavailable","No inventory saved"),("Qualified records","Unavailable","No count"),("Count matches",0,"Observed"),("Parsed scope views","45/48","Captured"),("Scope comparisons",3,"Review needed")])
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                for width in (1440,390):
                    tab=browser.new_page(viewport={"width":width,"height":844})
                    tab.set_content(page("Status metrics",content))
                    status=tab.locator(".metric-status").first
                    number=tab.locator(".metric-value:not(.metric-status)").first
                    self.assertEqual(status.inner_text(),"Unavailable")
                    self.assertLess(float(status.evaluate("el=>parseFloat(getComputedStyle(el).fontSize)")),float(number.evaluate("el=>parseFloat(getComputedStyle(el).fontSize)")))
                    self.assertLess(status.bounding_box()["height"],24)
                    self.assertEqual(tab.locator(".metric-status").count(),2)
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                    tab.close()
            finally:
                browser.close()

    def test_task_spacing_is_consistent_across_viewports(self):
        from playwright.sync_api import sync_playwright
        from aruba_central.workspace_ui import intro
        content=(intro("Task review","Review captured evidence")
                 + '<nav class="assessment-nav" aria-label="Task views"><a class="button" href="#first">Registrations</a><a class="button" href="#second">Authorization policies</a></nav>'
                 + '<section id="first"><h2>Review findings</h2><form class="filter-bar"><label>Search<input type="search"></label><button type="submit">Filter</button></form>'
                 + table(("Name","State","Review"),[tr("Example","Observed","Review")],search=True)+'</section>'
                 + '<section id="second"><h2>Supporting evidence</h2>'
                 + table(("Name","State","Review"),[tr("Example","Observed","Review")],search=True) + '</section>')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                for width in (1440,390):
                    tab=browser.new_page(viewport={"width":width,"height":900})
                    tab.set_content(page("Task review",content))
                    nav=tab.locator("main .assessment-nav").bounding_box()
                    header=tab.locator("main .page-intro").bounding_box()
                    first=tab.locator("#first").bounding_box()
                    second=tab.locator("#second").bounding_box()
                    self.assertGreaterEqual(nav["y"]-header["y"]-header["height"],16)
                    self.assertGreaterEqual(first["y"]-nav["y"]-nav["height"],16)
                    self.assertGreaterEqual(second["y"]-first["y"]-first["height"],16)
                    form=tab.locator("#first form").bounding_box()
                    grid=tab.locator("#first .data-grid").bounding_box()
                    self.assertGreaterEqual(grid["y"]-form["y"]-form["height"],16)
                    self.assertGreaterEqual(float(tab.locator("#first").evaluate("el=>parseFloat(getComputedStyle(el).paddingTop)")),16)
                    self.assertGreaterEqual(float(tab.locator("#second tbody td").first.evaluate("el=>parseFloat(getComputedStyle(el).paddingTop)")),9)
                    if width==390:
                        self.assertGreaterEqual(tab.locator("#first form button[type=submit]").bounding_box()["height"],40)
                        self.assertGreaterEqual(tab.locator("main .assessment-nav .button").first.bounding_box()["height"],40)
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),width+2)
                    tab.close()
            finally:
                browser.close()

    def test_mobile_records_preserve_all_values_sort_search_and_review(self):
        from playwright.sync_api import sync_playwright
        content=table(("Profile","Device","Module","State","Action"),[
            tr("Profile "+str(i),"Switch "+str(i),"VLAN","Observed",inspect("Exact "+str(i),"<p>Captured value</p>","Review"))
            for i in range(12)],search=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
            try:
                tab=browser.new_page(viewport={"width":390,"height":844})
                tab.set_content(page("Mobile records",content))
                grid=tab.locator("[data-mobile-records]")
                self.assertEqual(grid.count(),1)
                self.assertEqual(grid.locator("thead").evaluate("el=>getComputedStyle(el).clipPath"),"inset(50%)")
                self.assertGreater(grid.get_by_role("columnheader").count(),0)
                self.assertLessEqual(grid.locator(".table-scroll").evaluate("el=>el.scrollWidth-el.clientWidth"),2)
                row=grid.locator("tbody tr:visible").first
                bounds=row.bounding_box()
                for cell in row.locator("td").all():
                    box=cell.bounding_box()
                    self.assertGreaterEqual(box["x"],bounds["x"]-1)
                    self.assertLessEqual(box["x"]+box["width"],bounds["x"]+bounds["width"]+1)
                self.assertGreaterEqual(grid.locator("[data-table-search]").bounding_box()["width"],280)
                grid.get_by_role("combobox",name="Sort records").select_option("0:-1")
                self.assertEqual(grid.locator("tbody tr:visible td").first.inner_text(),"Profile 11")
                grid.locator("[data-table-search]").fill("Switch 7")
                self.assertEqual(grid.locator("tbody tr:visible").count(),1)
                grid.locator("tbody tr:visible").get_by_role("button",name="Review").click()
                self.assertEqual(tab.locator("#workspace-inspector-title").inner_text(),"Exact 7")
                tab.locator("#workspace-close").click()
                tab.set_viewport_size({"width":1440,"height":900})
                self.assertTrue(grid.locator("thead").is_visible())
                self.assertFalse(grid.get_by_role("combobox",name="Sort records").is_visible())
                self.assertEqual(grid.locator("tbody tr:visible").count(),1)
            finally:
                browser.close()

if __name__ == "__main__":
    unittest.main()
