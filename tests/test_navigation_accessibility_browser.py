"""Keyboard navigation and shared theme contrast checks on real browser engines."""
import unittest
from aruba_central.workspace_ui import CSS,page,intro,navigation
from test_toolbox_visual_audit import audit_browser,task_surface_metrics
from test_management_workbench_browser import sync_playwright


@unittest.skipUnless(sync_playwright,"Browser test dependency unavailable")
class NavigationAccessibilityTests(unittest.TestCase):
    def test_keyboard_pager_stays_operable_at_first_and_last_page(self):
        from aruba_central.workspace_ui import table, tr
        rows = [tr(f"Synthetic device {i}", str(i)) for i in range(1, 66)]
        html = page("Inventory", table(("Device", "Number"), rows, search=True))
        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page()
                tab.set_content(html)
                next_page = tab.get_by_role("button", name="Next page")
                prev_page = tab.get_by_role("button", name="Previous page")
                status = tab.locator("[data-page]")
                next_page.focus()
                def turn(expected, focused):
                    tab.keyboard.press("Enter")
                    self.assertEqual(status.inner_text(), f"Page {expected} / 3")
                    self.assertTrue(focused.evaluate("el => el === document.activeElement"),
                                    (expected, tab.evaluate("document.activeElement.tagName")))
                    self.assertEqual(tab.locator("tbody tr:visible td").first.inner_text(),
                                     f"Synthetic device {(expected - 1) * 30 + 1}")

                turn(2, next_page)
                turn(3, status)
                self.assertTrue(next_page.is_disabled())
                tab.keyboard.press("Enter")  # Holding Enter must not reverse the page.
                self.assertEqual(status.inner_text(), "Page 3 / 3")
                tab.keyboard.press("Shift+Tab")
                self.assertTrue(prev_page.evaluate("el => el === document.activeElement"))
                turn(2, prev_page)
                turn(1, status)
                self.assertTrue(prev_page.is_disabled())
                tab.keyboard.press("Tab")
                self.assertTrue(next_page.evaluate("el => el === document.activeElement"))
            finally:
                browser.close()

    def test_sidebar_focus_survives_switch_to_drawer_without_stealing_page_focus(self):
        html = page("Overview", intro("Overview") + '<button id="review">Review evidence</button>',
                    navigation("/local/", "config-audit-example.json"))
        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(viewport={"width": 821, "height": 650})
                tab.set_content(html)
                sidebar = tab.locator("#workspace-sidebar")
                link = sidebar.locator("a[href]:visible").first

                def resize(width, expanded):
                    tab.set_viewport_size({"width": width, "height": 650})
                    tab.wait_for_selector(f'#workspace-menu[aria-expanded="{expanded}"]')

                link.focus()
                self.assertTrue(sidebar.evaluate("el => el.contains(document.activeElement)"))
                resize(820, "false")
                self.assertEqual(tab.evaluate("document.activeElement.id"), "workspace-menu")
                self.assertFalse(sidebar.is_visible())
                tab.keyboard.press("Enter")
                self.assertEqual(tab.evaluate("document.activeElement.id"), "workspace-nav-close")
                tab.keyboard.press("Escape")
                self.assertEqual(tab.evaluate("document.activeElement.id"), "workspace-menu")

                resize(821, "true")
                link.focus()
                tab.keyboard.press("Control+k")
                resize(820, "false")
                self.assertEqual(tab.evaluate("document.activeElement.id"), "command-query")
                tab.keyboard.press("Escape")
                tab.wait_for_selector("#workspace-menu:focus")
                self.assertFalse(sidebar.is_visible())

                resize(821, "true")
                tab.locator("#review").focus()
                resize(820, "false")
                self.assertEqual(tab.evaluate("document.activeElement.id"), "review")
            finally:
                browser.close()

    def test_nested_evidence_keeps_back_focused_through_failure_and_retry(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import parse_qs, urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        from test_management_workbench_browser import served

        bundle = fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        keys = ("Employee", "employee")
        entry["modules"]["roles"] = {"scope_results": [{"scope": "3", "scope_kind": "device",
            "local_view": {"status": "list_parsed", "profiles": {}},
            "effective_view": {"status": "list_parsed", "profiles": {key: {"name": key} for key in keys}}}]}
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {"3": {"roles": {"Employee": {
            "effective": {"status": "schema_unresolved", "raw": {"name": "employee"}}}}}}}}
        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-identities.json"
            source = json.dumps(bundle).encode()
            capture.write_bytes(source)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                held, forbidden = [], []
                try:
                    tab = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
                    origin = urlsplit(root).netloc

                    def local_routes(route):
                        request = route.request
                        url = urlsplit(request.url)
                        query = parse_qs(url.query)
                        if request.method != "GET" or url.netloc != origin:
                            forbidden.append(request.method)
                            route.abort()
                        elif query.get("mode") == ["keyed"] and query.get("detail") == ["1"]:
                            held.append(route)
                        else:
                            route.continue_()

                    tab.route("**/*", local_routes)
                    self.assertEqual(tab.goto(root + "assessment?mode=identities&snapshot=" + capture.name).status, 200)
                    opener = tab.get_by_role("button", name="Inspect", exact=True).first
                    opener.press("Enter")
                    inspector = tab.locator("#workspace-inspector")
                    nested = inspector.get_by_role("button", name="Inspect response")
                    expect(nested).to_be_visible()
                    back = inspector.get_by_role("button", name="Back", exact=True)
                    close = inspector.get_by_role("button", name="Close inspector")

                    def start_then_focus_back(action):
                        with tab.expect_request(lambda request: "mode=keyed" in request.url):
                            action.press("Enter")
                        expect(close).to_be_focused()
                        tab.keyboard.press("Shift+Tab")
                        expect(back).to_be_focused()

                    start_then_focus_back(nested)
                    self.assertEqual(len(held), 1)
                    held.pop().fulfill(status=503, content_type="text/plain", body="Synthetic outage")
                    retry = inspector.get_by_role("button", name="Retry evidence")
                    expect(retry).to_be_visible()
                    expect(back).to_be_focused(timeout=1500)
                    tab.keyboard.press("Tab")
                    tab.keyboard.press("Tab")
                    expect(retry).to_be_focused()
                    start_then_focus_back(retry)
                    self.assertEqual(len(held), 1)
                    held.pop().continue_()
                    expect(tab.locator("#workspace-inspector-title")).to_have_text("Employee")
                    expect(back).to_be_focused(timeout=1500)
                    tab.keyboard.press("Enter")
                    expect(nested).to_be_focused()
                    tab.keyboard.press("Escape")
                    expect(opener).to_be_focused()
                    self.assertEqual(held, [])
                    self.assertEqual(forbidden, [])
                    self.assertEqual(capture.read_bytes(), source)
                finally:
                    browser.close()

    def test_saved_views_keyboard_actions_stay_visible_in_short_windows(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import parse_qs, urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from aruba_central.filter_presets import save_preset
        from aruba_central.review_dispositions import snapshot_binding
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-scaled-menu.json"
            source = json.dumps(populated_states()[0]).encode()
            capture.write_bytes(source)
            workspace = Workspace(directory)
            binding = snapshot_binding(workspace, capture.name, workspace.reviewed_snapshot(capture.name))
            names = [f"Synthetic saved view {i:02d}" for i in range(10)]
            for name in names:
                save_preset(workspace, capture.name, "overrides", {"module": "layer2-vlan"}, name, binding)
            with served(workspace) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    for width, height, density in ((1024, 576, 1.5), (768, 432, 2), (390, 475, 2), (320, 320, 2)):
                        with self.subTest(width=width, height=height):
                            context = browser.new_context(viewport={"width": width, "height": height},
                                                          device_scale_factor=density, service_workers="block")
                            tab = context.new_page()
                            denied = []
                            def local_only(route):
                                req = route.request
                                if req.method == "GET" and urlsplit(req.url).netloc == urlsplit(root).netloc:
                                    route.continue_()
                                else:
                                    denied.append(req.method)
                                    route.abort()
                            tab.route("**/*", local_only)
                            self.assertEqual(tab.goto(root + "overrides?snapshot=" + capture.name).status, 200)
                            views = tab.locator(".saved-view-menu")
                            trigger = views.locator("summary")
                            def tab_into_presets():
                                tab.keyboard.press("Tab")
                                # Firefox exposes the scroll container itself before its links.
                                if views.locator(".saved-view-list").evaluate("el=>el===document.activeElement"):
                                    tab.keyboard.press("Tab")

                            trigger.press("Enter")
                            tab_into_presets()
                            for i, name in enumerate(names):
                                if i:
                                    tab.keyboard.press("Tab")
                                expect(views.get_by_role("link", name=name, exact=True)).to_be_focused()
                            for control in (views.get_by_role("textbox", name="Save current view"),
                                            views.get_by_role("button", name="Save view"),
                                            views.get_by_role("link", name="Manage saved views")):
                                tab.keyboard.press("Tab")
                                expect(control).to_be_focused()
                                expect(control).to_be_in_viewport(ratio=0.95, timeout=1600)
                                self.assertTrue(control.evaluate("""el => {
                                    const r=el.getBoundingClientRect();
                                    return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                }"""), (width, height))
                            tab.keyboard.press("Escape")
                            expect(trigger).to_be_focused()
                            self.assertFalse(views.evaluate("el=>el.open"))
                            if width == 768:
                                trigger.press("Enter")
                                tab_into_presets()
                                with tab.expect_navigation() as applied:
                                    tab.keyboard.press("Enter")
                                self.assertEqual(applied.value.status, 200)
                                query = parse_qs(urlsplit(tab.url).query)
                                self.assertEqual(query["snapshot"], [capture.name])
                                self.assertEqual(query["module"], ["layer2-vlan"])
                            self.assertEqual(denied, [])
                            context.close()
                    self.assertEqual(capture.read_bytes(), source)
                finally:
                    browser.close()

    def test_mobile_modal_focus_and_skip_link(self):
        html=page("Overview",intro("Overview")+'<section><h2>Review</h2><label>Notes<textarea></textarea></label><button>Review evidence</button></section>',navigation("/local/","config-audit-example.json"))
        with sync_playwright() as pw:
            browser=audit_browser(pw)
            try:
                tab=browser.new_page(viewport={"width":390,"height":844})
                tab.set_content(html)
                tab.keyboard.press("Tab")
                self.assertEqual(tab.evaluate("document.activeElement.className"),"skip-link")
                tab.keyboard.press("Enter")
                self.assertEqual(tab.evaluate("document.activeElement.id"),"main-content")
                menu=tab.locator("#workspace-menu")
                menu.click()
                drawer=tab.get_by_role("dialog",name="Workspace navigation")
                self.assertEqual(drawer.get_attribute("aria-modal"),"true")
                self.assertTrue(tab.locator(".app-body").evaluate("el=>el.inert"))
                self.assertTrue(tab.locator(".skip-link").evaluate("el=>el.inert"))
                self.assertEqual(tab.evaluate("document.activeElement.id"),"workspace-nav-close")
                tab.keyboard.press("Shift+Tab")
                self.assertTrue(drawer.evaluate("el=>el.contains(document.activeElement)"))
                self.assertNotEqual(tab.evaluate("document.activeElement.id"),"workspace-nav-close")
                tab.keyboard.press("Tab")
                self.assertEqual(tab.evaluate("document.activeElement.id"),"workspace-nav-close")
                tab.keyboard.press("Escape")
                self.assertEqual(tab.evaluate("document.activeElement.id"),"workspace-menu")
                self.assertFalse(tab.locator(".skip-link").evaluate("el=>el.inert"))
                self.assertEqual(drawer.count(),0)
                tab.set_viewport_size({"width":1440,"height":900})
                tab.wait_for_function("!matchMedia('(max-width:820px)').matches")
                self.assertEqual(tab.locator("#workspace-sidebar").get_attribute("role"),None)
            finally:
                browser.close()

    def test_keyboard_quick_search_has_a_visible_focus_ring(self):
        html = page("Overview", intro("Overview"), navigation("/local/", "config-audit-example.json"))
        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                for width, theme in ((1440, "light"), (320, "dark")):
                    tab = browser.new_page(viewport={"width": width, "height": 450}, color_scheme=theme)
                    try:
                        tab.set_content(html)
                        tab.keyboard.press("Control+k")
                        query = tab.locator("#command-query")
                        self.assertTrue(query.evaluate("el => el === document.activeElement"))
                        style = query.evaluate("el => { const s = getComputedStyle(el); return [s.outlineStyle, s.outlineWidth] }")
                        self.assertEqual(style, ["solid", "2px"])
                        shortcut = tab.locator(".command-input kbd")
                        hint = shortcut.evaluate("""el => {
                            const r = document.createRange();
                            r.selectNodeContents(el);
                            return [getComputedStyle(el).fontSize, r.getBoundingClientRect().width];
                        }""")
                        self.assertEqual(hint[0], "12px")
                        self.assertGreater(hint[1], 6)
                        tab.keyboard.press("Escape")
                        self.assertFalse(tab.get_by_role("dialog", name="Quick navigation").is_visible())
                    finally:
                        tab.close()
            finally:
                browser.close()

    def test_snapshot_and_quick_navigation_do_not_overlap_at_toolbar_breakpoint(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlencode
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "config-audit-example.json").write_text(json.dumps(populated_states()[0]), encoding="utf-8")
            query = urlencode({"mode": "audit-rules", "persona": "ACCESS_SWITCH", "module": "layer2-vlan",
                               "field": "vlan", "operator": "equals", "expected": "777", "scope": "3", "identity": "777"})
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                tab = browser.new_page(viewport={"width": 1101, "height": 720}, device_scale_factor=1.5)
                try:
                    self.assertEqual(tab.goto(root + "assessment?" + query).status, 200)
                    pick = tab.locator("#snapshot-slot select")
                    quick = tab.get_by_role("button", name="Quick navigation", exact=True)
                    for width in (1101, 1100, 1102, 1120, 1280, 390):
                        with self.subTest(width=width):
                            tab.set_viewport_size({"width": width, "height": 720})
                            boxes = [e.bounding_box() for e in (pick, quick)]
                            self.assertLessEqual(boxes[0]["x"] + boxes[0]["width"], boxes[1]["x"] + 1, boxes)
                            self.assertTrue(pick.evaluate("""el => {
                                const r = el.getBoundingClientRect();
                                return document.elementFromPoint(r.right - 2, r.y + r.height / 2) === el;
                            }"""))
                            quick.focus()
                            tab.keyboard.press("Enter")
                            self.assertTrue(tab.get_by_role("searchbox", name="Find a workspace page").evaluate(
                                "el => el === document.activeElement && getComputedStyle(el).outlineWidth === '2px'"))
                            tab.keyboard.press("Escape")
                            self.assertTrue(quick.evaluate("el => el === document.activeElement"))
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 1)
                finally:
                    browser.close()

    def test_findings_resize_keeps_native_selects_without_browser_errors(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlencode, urlsplit
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-example.json"
            original = json.dumps(populated_states()[0]).encode()
            capture.write_bytes(original)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                tab = browser.new_page(viewport={"width": 1440, "height": 900}, service_workers="block")
                errors = []
                tab.on("pageerror", lambda exc: errors.append(str(exc)))
                tab.route("**/*", lambda route: route.continue_()
                          if route.request.method == "GET" and urlsplit(route.request.url).netloc == urlsplit(root).netloc
                          else route.abort())
                try:
                    self.assertEqual(tab.goto(root + "assessment?" + urlencode({"snapshot": capture.name})).status, 200)
                    status = tab.locator("#bulk-review-table .assessment-filters select[name=state]")
                    selected = status.input_value()
                    for width, height, theme in ((1440, 900, "light"), (390, 844, "light"),
                                                 (1440, 900, "dark"), (320, 844, "light")):
                        tab.set_viewport_size({"width": width, "height": height})
                        tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme", theme)
                        tab.evaluate("window.scrollTo(0,0)")
                        tab.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                        self.assertTrue(status.is_visible())
                        self.assertEqual(status.input_value(), selected)
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 1)
                    self.assertEqual(errors, [])
                    self.assertEqual(capture.read_bytes(), original)
                finally:
                    browser.close()

    def test_unsaved_finding_review_close_preserves_or_discards_on_request(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-example.json"
            original = json.dumps(populated_states()[0]).encode()
            capture.write_bytes(original)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    for width, action in ((911, "Escape"), (390, "Close inspector")):
                        with self.subTest(width=width, action=action):
                            tab = browser.new_page(viewport={"width": width, "height": 660}, service_workers="block")
                            prompts, writes = [], []
                            accept_discard = False
                            def reply(prompt):
                                prompts.append((prompt.type, prompt.message))
                                (prompt.accept if accept_discard else prompt.dismiss)()
                            def read_only(route):
                                if route.request.method == "GET" and urlsplit(route.request.url).netloc == urlsplit(root).netloc:
                                    return route.continue_()
                                writes.append(route.request.method)
                                return route.abort()
                            tab.on("dialog", reply)
                            tab.route("**/*", read_only)
                            try:
                                self.assertEqual(tab.goto(root + "assessment").status, 200)
                                row = tab.locator("#bulk-review-table tbody tr:not([hidden])").first
                                open_review = row.get_by_role("button", name="Open", exact=True)
                                dlg = tab.get_by_role("dialog", name="Set status")
                                note, state = dlg.get_by_label("Review note"), dlg.get_by_label("Review status")
                                def close():
                                    if action == "Escape":
                                        tab.keyboard.press("Escape")
                                    else:
                                        dlg.get_by_role("button", name="Close inspector").click()
                                open_review.click()
                                close()
                                expect(dlg).to_be_hidden()
                                expect(open_review).to_be_focused()
                                self.assertEqual(prompts, [])

                                open_review.click()
                                state.select_option("investigate")
                                note.fill("Synthetic review draft")
                                close()
                                self.assertEqual(prompts, [("confirm", "Discard unsaved review changes?")])
                                expect(dlg).to_be_visible()
                                expect(note).to_have_value("Synthetic review draft")
                                expect(state).to_have_value("investigate")
                                self.assertTrue(dlg.evaluate("el=>el.contains(document.activeElement)"))
                                if action == "Escape":
                                    expect(note).to_be_focused()

                                accept_discard = True
                                close()
                                expect(dlg).to_be_hidden()
                                expect(open_review).to_be_focused()
                                self.assertEqual(len(prompts), 2)
                                open_review.click()
                                expect(note).to_have_value("")
                                expect(state).to_have_value("open")
                                note.fill("Resettable draft")
                                note.fill("")
                                state.select_option("investigate")
                                state.select_option("open")
                                close()
                                expect(dlg).to_be_hidden()
                                self.assertEqual(len(prompts), 2)
                                self.assertEqual(writes, [])
                            finally:
                                tab.close()
                    self.assertEqual(capture.read_bytes(), original)
                finally:
                    browser.close()

    def test_coverage_view_options_keep_the_keyboard_control_onscreen(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit

        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-example.json"
            source = json.dumps(populated_states()[0]).encode()
            capture.write_bytes(source)
            with served(Workspace(directory)) as origin, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    for width in (600, 601, 720, 820, 821):
                        with self.subTest(width=width):
                            tab = browser.new_page(viewport={"width": width, "height": 600}, service_workers="block")
                            denied = []
                            def allow_fixture_get(route):
                                if route.request.method == "GET" and urlsplit(route.request.url).netloc == urlsplit(origin).netloc:
                                    return route.continue_()
                                denied.append(route.request.method)
                                return route.abort()
                            tab.route("**/*", allow_fixture_get)
                            try:
                                response = tab.goto(origin + "coverage?snapshot=" + capture.name + "&coverage_table=library&coverage_q=layer2-vlan")
                                self.assertEqual(response.status, 200)
                                outer = tab.locator("details.coverage-group").filter(has=tab.locator("#coverage-release-review"))
                                if not outer.evaluate("el => el.open"):
                                    outer.locator(":scope > summary").press("Enter")
                                view = tab.locator("#coverage-release-review .table-view-control")
                                trigger = view.locator(":scope > summary")
                                expect(trigger).to_have_text("View")
                                trigger.press("Enter")
                                panel = view.locator(".table-view-panel")
                                control = panel.get_by_role("checkbox", name="Compact rows", exact=True)
                                expect(panel).to_be_visible()
                                tab.keyboard.press("Tab")
                                expect(control).to_be_focused()
                                for element in (panel, control):
                                    rect = element.bounding_box()
                                    self.assertGreaterEqual(rect["x"], 0, "view options clip to the left")
                                    self.assertLessEqual(rect["x"] + rect["width"], width + 1)
                                tab.keyboard.press("Space")
                                expect(control).to_be_checked()
                                tab.keyboard.press("Escape")
                                expect(panel).to_be_hidden()
                                expect(trigger).to_be_focused()
                                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 1)
                                self.assertEqual(denied, [])
                            finally:
                                tab.close()
                    self.assertEqual(capture.read_bytes(), source)
                finally:
                    browser.close()

    def test_grid_reads_cell_text_once_without_changing_search_or_csv(self):
        import csv
        from aruba_central.workspace_ui import table, tr
        from playwright.sync_api import expect

        rows = [tr(f"Node <strong>{i:03d}</strong><template>fixture-only-note</template>",
                   f"port-{100+i}", str(i)) for i in range(41)]
        # Mixed child nodes must preserve the literal whitespace between cells.
        rows[10] = rows[10].replace("</td><td>", "</td> <!-- spacing --> <td>", 1)
        counter = """<script>
  window.sampleTextWalks=0;
  const originalTextWalk=Document.prototype.createTreeWalker;
  Document.prototype.createTreeWalker=function(node,...args){
    if(node.closest?.('.worklist-text-sample'))window.sampleTextWalks++;
    return originalTextWalk.call(this,node,...args);
  };
</script>"""
        html = page("Synthetic worklist", counter + table(("Device", "Destination", "Count"), rows,
                    search=True, style="worklist-text-sample"))
        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(accept_downloads=True)
                tab.set_content(html)
                search = tab.locator("[data-table-search]")
                visible = tab.locator("tbody tr:not([hidden])")
                # A scope with one evidence template per cell needs at most one
                # walk per normal row, plus the unusual row-level fallback.
                self.assertLessEqual(tab.evaluate("window.sampleTextWalks"), len(rows) + 1)
                search.fill("000port-100")
                expect(visible).to_have_count(1)
                expect(visible.first).to_contain_text("port-100")
                search.fill("010port-110")
                expect(visible).to_have_count(0)
                search.fill("node 010 port-110")
                expect(visible).to_have_count(1)
                with tab.expect_download() as downloaded:
                    tab.get_by_role("button", name="Export filtered CSV").press("Enter")
                with downloaded.value.path().open(encoding="utf-8-sig", newline="") as stream:
                    self.assertEqual(list(csv.reader(stream)), [["Device", "Destination", "Count"],
                                                               ["Node 010", "port-110", "10"]])
                search.fill("fixture-only-note")
                expect(visible).to_have_count(0)
                search.press("Escape")
                sort = tab.get_by_role("button", name="Count", exact=True)
                sort.press("Enter")
                sort.press("Enter")
                expect(sort).to_be_focused()
                expect(visible.first).to_contain_text("port-140")
            finally:
                browser.close()

    def test_large_findings_order_moves_only_visible_rows_and_preserves_selection(self):
        import csv
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_assessment_fast_review import findings_fixture
        from test_management_workbench_browser import served

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-large.json"
            source = json.dumps(findings_fixture(1004)).encode()
            capture.write_bytes(source)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    for width in (1440, 390):
                        with self.subTest(width=width):
                            tab = browser.new_page(viewport={"width": width, "height": 844},
                                                   accept_downloads=True, service_workers="block")
                            denied = []
                            def local_only(route):
                                req = route.request
                                if req.method == "GET" and urlsplit(req.url).netloc == urlsplit(root).netloc:
                                    route.continue_()
                                else:
                                    denied.append(req.method)
                                    route.abort()
                            tab.route("**/*", local_only)
                            self.assertEqual(tab.goto(root + "assessment?snapshot=" + capture.name).status, 200)
                            grid = tab.locator("#bulk-review-table")
                            visible = grid.locator("tbody tr:not([hidden]) [data-bulk-key]")
                            selection = grid.locator('[aria-label="Select 1000"]')
                            expect(visible).to_have_count(30)
                            selection.press("Space")
                            expect(selection).to_be_checked()
                            grid.locator("tbody").evaluate("""body => {
                                const observer = new MutationObserver(rs => {
                                    body.dataset.rowMoves = String(Number(body.dataset.rowMoves || 0)
                                        + rs.reduce((count,r) => count + r.removedNodes.length + r.addedNodes.length,0));
                                });
                                observer.observe(body, {childList:true});
                            }""")
                            if width == 390:
                                sort = grid.get_by_role("combobox", name="Sort records")
                                sort.focus()
                                sort.select_option(label="Finding (descending)")
                            else:
                                sort = grid.get_by_role("button", name="Finding", exact=True)
                                sort.press("Enter")
                                expect(visible.first).to_have_attribute("aria-label", "Select 10")
                                sort.press("Enter")
                            expect(sort).to_be_focused()
                            expect(visible.first).to_have_attribute("aria-label", "Select 2003")
                            self.assertLessEqual(int(grid.locator("tbody").get_attribute("data-row-moves") or 0), 116)
                            grid.locator("[data-next]").press("Enter")
                            expect(visible.first).to_have_attribute("aria-label", "Select 1973")
                            search = grid.locator("[data-table-search]")
                            search.fill("no synthetic finding matches this")
                            expect(grid.locator("[data-table-empty]")).to_be_visible()
                            expect(selection).to_be_checked()
                            search.press("Escape")
                            expect(search).to_be_focused()
                            expect(visible.first).to_have_attribute("aria-label", "Select 2003")
                            with tab.expect_download() as downloaded:
                                grid.get_by_role("button", name="Export filtered CSV").press("Enter")
                            with downloaded.value.path().open(encoding="utf-8-sig", newline="") as stream:
                                exported = list(csv.reader(stream))
                            self.assertEqual(exported[0][0], "Finding")
                            self.assertEqual([int(row[0].split()[0]) for row in exported[1:]],
                                             [*range(2003, 999, -1), 30, 20, 10])
                            if width == 390:
                                sort.focus()
                                sort.select_option(label="Original order")
                                expect(sort).to_be_focused()
                                expect(visible.first).to_have_attribute("aria-label", "Select 1000")
                                expect(selection).to_be_checked()
                            self.assertEqual(denied, [])
                            tab.close()
                    self.assertEqual(capture.read_bytes(), source)
                finally:
                    browser.close()

    def test_consolidation_reflows_before_review_covers_matching_devices(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-scaled-advisor.json"
            source = json.dumps(populated_states()[0]).encode()
            capture.write_bytes(source)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                summary = None
                try:
                    # CSS viewport and pixel ratio are scale proxies, not Windows acceptance.
                    for width, height, density, layout in ((1229, 691, 1.25, "table-row"),
                            (1024, 576, 1.5, "grid"), (878, 494, 1.75, "grid"),
                            (821, 475, 1.85, "grid"), (768, 432, 2, "grid"), (390, 640, 2, "grid")):
                        with self.subTest(width=width, density=density):
                            context = browser.new_context(viewport={"width": width, "height": height},
                                                          device_scale_factor=density, service_workers="block")
                            tab = context.new_page()
                            denied = []
                            def local_only(route):
                                req = route.request
                                if req.method == "GET" and urlsplit(req.url).netloc == urlsplit(root).netloc:
                                    route.continue_()
                                else:
                                    denied.append(req.method)
                                    route.abort()
                            tab.route("**/*", local_only)
                            address = root + "advisor?finding=promote_local&snapshot=" + capture.name
                            self.assertEqual(tab.goto(address).status, 200)
                            table = tab.locator("#advisor-table")
                            row = table.locator("tbody tr:visible").first
                            devices = row.locator("td").nth(5)
                            review = row.get_by_role("button", name="Review", exact=True)
                            expect(row).to_have_css("display", layout, timeout=1000)
                            self.assertLessEqual(table.locator(".table-scroll").evaluate(
                                "el=>el.scrollWidth-el.clientWidth"), 1)
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 1)
                            if summary is None:
                                summary = devices.inner_text()
                            self.assertEqual(devices.inner_text(), summary)
                            for theme in ("light", "dark"):
                                tab.evaluate("theme=>document.documentElement.dataset.theme=theme", theme)
                                device_edges = devices.bounding_box()
                                review_edges = review.locator("..").bounding_box()
                                overlap_x = min(device_edges["x"] + device_edges["width"],
                                                review_edges["x"] + review_edges["width"]) - max(device_edges["x"], review_edges["x"])
                                overlap_y = min(device_edges["y"] + device_edges["height"],
                                                review_edges["y"] + review_edges["height"]) - max(device_edges["y"], review_edges["y"])
                                self.assertTrue(overlap_x <= 1 or overlap_y <= 1, (width, theme, overlap_x, overlap_y))
                            if width in (1024, 390):
                                review.press("Enter")
                                inspector = tab.locator("#workspace-inspector")
                                expect(inspector.locator(".evidence-disclosure").first).to_be_visible(timeout=5000)
                                tab.keyboard.press("Escape")
                                expect(review).to_be_focused()
                                tab.locator("#finding-type").select_option("reuse_library")
                                choice = table.locator(".choose:enabled:visible").first
                                choice.check(timeout=3000)
                                expect(choice).to_be_checked()
                                choice.press("Space")
                                expect(choice).not_to_be_checked()
                            self.assertEqual(denied, [])
                            context.close()
                    self.assertEqual(capture.read_bytes(), source)
                finally:
                    browser.close()

    def test_consolidation_clear_restores_focus_without_stealing_it(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-clear-consolidation.json"
            original = json.dumps(populated_states()[0]).encode()
            capture.write_bytes(original)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    for width, height in ((320, 480), (390, 844), (1440, 900)):
                        with self.subTest(width=width):
                            tab = browser.new_page(viewport={"width": width, "height": height},
                                                   service_workers="block")
                            denied = []
                            def only_local_get(route):
                                req = route.request
                                if req.method == "GET" and urlsplit(req.url).netloc == urlsplit(root).netloc:
                                    route.continue_()
                                else:
                                    denied.append(req.method)
                                    route.abort()
                            tab.route("**/*", only_local_get)
                            try:
                                address = root + "advisor?finding=reuse_library&snapshot=" + capture.name
                                self.assertEqual(tab.goto(address).status, 200)
                                table = tab.locator("#advisor-table")
                                eligible_check = table.locator(".choose:enabled:visible").first
                                bar = tab.locator("#advisor-selection")
                                clear = bar.locator("#clear-selection")
                                eligible = tab.locator("#select-visible")
                                search = tab.locator("#search")
                                for filtered in (False, True):
                                    eligible_check.press("Space")
                                    expect(eligible_check).to_be_checked()
                                    expect(bar).to_be_visible()
                                    if filtered:
                                        search.fill("no matching synthetic proposal")
                                        expect(eligible).to_be_hidden()
                                    clear.press("Enter")
                                    expect(bar).to_be_hidden()
                                    expect(table.locator(".choose:checked")).to_have_count(0)
                                    target = search if filtered else eligible
                                    expect(target).to_be_focused()
                                    expect(target).to_be_in_viewport(ratio=0.95)
                                    self.assertTrue(target.evaluate("""el => {
                                        const r=el.getBoundingClientRect();
                                        return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                    }"""))
                                    if filtered:
                                        expect(search).to_have_value("no matching synthetic proposal")
                                        search.press("Escape")
                                    else:
                                        # The replacement focus is immediately usable by keyboard.
                                        tab.keyboard.press("Enter")
                                        expect(bar).to_be_visible()
                                        expect(eligible_check).to_be_checked()
                                        search.focus()
                                        clear.evaluate("el => el.click()")
                                        expect(search).to_be_focused()
                                        expect(bar).to_be_hidden()
                                self.assertEqual(denied, [])
                            finally:
                                tab.close()
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(), original)

    def test_findings_sort_retains_keyboard_focus_when_the_table_returns(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-example.json"
            original = json.dumps(populated_states()[0]).encode()
            capture.write_bytes(original)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    for narrow, wide in ((911, 1280), (390, 1440)):
                        with self.subTest(narrow=narrow, wide=wide):
                            tab = browser.new_page(viewport={"width": narrow, "height": 620}, service_workers="block")
                            tab.route("**/*", lambda route: route.continue_()
                                      if route.request.method == "GET" and urlsplit(route.request.url).netloc == urlsplit(root).netloc
                                      else route.abort())
                            try:
                                self.assertEqual(tab.goto(root + "assessment").status, 200)
                                sorter = tab.get_by_role("combobox", name="Sort records")
                                sorter.select_option(label="Finding (ascending)")
                                sorter.focus()
                                expect(sorter).to_be_focused()
                                tab.set_viewport_size({"width": wide, "height": 620})
                                expect(tab.locator("#bulk-review-table tbody tr:visible").first).to_have_css("display", "table-row")
                                expect(sorter).to_be_focused(timeout=1800)
                                self.assertTrue(sorter.is_visible())
                                self.assertEqual(sorter.input_value(), "1:1")
                                tab.keyboard.press("Tab")
                                expect(tab.locator("#bulk-review-table [data-table-search]")).to_be_focused()
                                expect(sorter).to_be_hidden()
                                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), wide + 1)
                            finally:
                                tab.close()
                    self.assertEqual(capture.read_bytes(), original)
                finally:
                    browser.close()

    def test_fullscreen_mobile_controls_keep_viewport_unit_fallback(self):
        # Headless browsers do not model changing Safari/Chrome toolbars. Verify
        # the fallback and stable small viewport declaration, not a native pass.
        self.assertRegex(CSS, r"\.app-shell \.sidebar \{ position: fixed; [^\n]*height: 100vh; height: 100svh;")
        self.assertRegex(CSS, r"\.inspector \{ width: 100vw; height: 100vh; height: 100svh;")

    def test_shared_theme_contrast(self):
        with sync_playwright() as pw:
            browser=audit_browser(pw)
            try:
                tab=browser.new_page()
                tab.set_content(page("Overview",intro("Overview")))
                for theme in ("light","dark"):
                    tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme",theme)
                    ratios=tab.evaluate("""() => {
                        const css=getComputedStyle(document.documentElement);
                        const rgb=s=>{let hex=s.trim().replace('#','');if(hex.length===3)hex=[...hex].map(v=>v+v).join('');if(!/^[0-9a-f]{6}$/i.test(hex))throw Error('Invalid RGB token: '+s);return hex.match(/../g).map(v=>parseInt(v,16)/255);};
                        const luminance=s=>rgb(s).map(v=>v<=0.04045?v/12.92:((v+0.055)/1.055)**2.4).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
                        const color=s=>s.startsWith('--')?css.getPropertyValue(s):s;
                        const pairs=[['--text','--surface',4.5],['--text','--bg',4.5],['--muted','--surface',4.5],['--muted','--bg',4.5],['--accent','--surface',4.5],['--accent','--soft',4.5],['--green','--green-bg',4.5],['--warn','--warn-bg',4.5],['#ffffff','--primary',4.5],['--control-line','--surface',3],['--control-line','--bg',3],['--nav-text','--nav',4.5],['--nav-muted','--nav',4.5]];
                        return pairs.map(([fg,bg,min])=>{const a=luminance(color(fg)),b=luminance(color(bg));return {fg,bg,min,ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};});
                    }""")
                    for pair in ratios:
                        self.assertGreaterEqual(pair["ratio"],pair["min"],(theme,pair))
            finally:
                browser.close()


    def test_native_select_value_reflows_with_container_and_viewport(self):
        long_label = "Verify observed outcome after manual changes"
        html = page("Readable filters", '<form class="filter-bar" style="max-width:310px">'
                    '<label>Purpose<select name="operation"><option value="verify">'
                    + long_label + '</option><option value="short">Office</option></select></label>'
                    '<label>Function<select name="function"><option>AP</option></select></label></form>')
        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(viewport={"width":1440,"height":900})
                tab.set_content(html)
                field = tab.get_by_role("combobox", name="Purpose")
                wrapper = field.locator("..")
                display = wrapper.locator(".select-value-display")
                # A constrained desktop container is also eligible for wrapping.
                tab.locator("main form").evaluate("el=>el.style.maxWidth='180px'")
                display.wait_for(state="visible")
                self.assertEqual(display.inner_text(), long_label)
                for width in (390,320,768,1440):
                    tab.set_viewport_size({"width":width,"height":900})
                    display.wait_for(state="visible")
                    self.assertLessEqual(display.evaluate("el=>el.scrollWidth-el.clientWidth"),2)
                    self.assertEqual(display.get_attribute("aria-hidden"),"true")
                    field.focus()
                    self.assertTrue(field.evaluate("el=>document.activeElement===el"))
                    self.assertEqual(tab.evaluate("new FormData(document.querySelector('main form')).get('operation')"),"verify")
                field.select_option("short")
                display.wait_for(state="hidden")
                self.assertEqual(field.input_value(),"short")
                field.select_option("verify")
                display.wait_for(state="visible")
                tab.locator("main form").evaluate("el=>el.style.maxWidth='100%'")
                display.wait_for(state="hidden")
                self.assertEqual(field.input_value(),"verify")
            finally:
                browser.close()


    def test_findings_search_history_is_bound_to_the_exact_saved_capture(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlencode, urlsplit
        from aruba_central.config_app import Workspace
        from test_assessment_fast_review import findings_fixture
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-example.json"
            capture.write_text(json.dumps(findings_fixture(44)), encoding="utf-8")
            replacement = json.dumps(populated_states()[0])
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                tab = browser.new_page(viewport={"width": 911, "height": 620}, service_workers="block")
                requests = []
                def read_only(route):
                    if route.request.method == "GET" and urlsplit(route.request.url).netloc == urlsplit(root).netloc:
                        return route.continue_()
                    requests.append(route.request.method)
                    return route.abort()
                tab.route("**/*", read_only)

                def saved_history():
                    return tab.evaluate("""() => [history.length,
                        Object.values(history.state?.centralWorklistSearch?.terms ?? {})]""")

                def reload_same_history_entry():
                    saved = saved_history()
                    self.assertEqual(saved[1], ["1043"])
                    # Playwright's Firefox reload command can create a new entry
                    # instead of reloading the current one (upstream #22640).
                    # Use a web reload with the normal browser profile instead.
                    with tab.expect_navigation(wait_until="load") as navigation:
                        tab.evaluate("() => { setTimeout(() => location.reload(), 0); }")
                    self.assertEqual(navigation.value.status, 200)
                    self.assertEqual(saved_history(), saved)

                try:
                    query = urlencode({"snapshot": capture.name})
                    self.assertEqual(tab.goto(root + "assessment?" + query).status, 200)
                    search = tab.locator("#bulk-review-table [data-table-search]")
                    count = tab.locator("#bulk-review-table [data-table-count]")
                    binding = tab.locator("#assessment-ticket-form [name=binding]")
                    original_binding = binding.input_value()
                    search.fill("1043")
                    self.assertEqual(count.inner_text(), "1 of 47 records")
                    reload_same_history_entry()
                    self.assertEqual(search.input_value(), "1043")
                    self.assertEqual(tab.goto(root + "assessment?" + query + "&mode=customer-report").status, 200)
                    tab.go_back()
                    self.assertEqual(search.input_value(), "1043")
                    self.assertEqual(binding.input_value(), original_binding)

                    capture.write_text(replacement, encoding="utf-8")
                    reload_same_history_entry()
                    self.assertNotEqual(binding.input_value(), original_binding)
                    self.assertEqual(tab.locator(".snapshot-picker select").input_value(), capture.name)
                    self.assertEqual(search.input_value(), "")
                    self.assertEqual(count.inner_text(), "3 records")
                    self.assertEqual(requests, [])
                    self.assertEqual(capture.read_text(encoding="utf-8"), replacement)
                finally:
                    browser.close()

    def test_selected_value_audit_distinguishes_native_option_width(self):
        html=page("Selected value evidence",'<form class="filter-bar" style="max-width:180px">'
                  '<label>Purpose<select name="purpose"><option value="short">Office</option>'
                  '<option value="long">A considerably longer selected purpose for captured configuration review</option></select></label></form>')
        with sync_playwright() as pw:
            browser=audit_browser(pw)
            try:
                tab=browser.new_page(viewport={"width":390,"height":844})
                tab.set_content(html)
                field=tab.get_by_role("combobox",name="Purpose")
                def result():
                    return next(v for v in task_surface_metrics(tab)["selected_value_review"] if v["name"]=="purpose")
                self.assertEqual(result()["status"],"native_fit_estimate")
                self.assertEqual(result()["selected_label"],"Office")
                field.select_option("long")
                tab.locator(".select-value-display").wait_for(state="visible")
                self.assertEqual(result()["status"],"wrapped_readable")
                # A deliberate mutation demonstrates the metric detects a lost label.
                tab.locator(".select-value-display").evaluate("el=>el.textContent='wrong value'")
                self.assertEqual(result()["status"],"wrapped_missing_or_mismatch")
                self.assertIn("wrapped_selected_value_defect",task_surface_metrics(tab)["review_flags"])
                field.select_option("short")
                self.assertEqual(result()["status"],"native_fit_estimate")
            finally:
                browser.close()


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class AuditSourceNavigationTests(unittest.TestCase):
    def test_collection_fragment_keeps_focus_on_its_named_disclosure(self):
        import json
        import tempfile
        from pathlib import Path

        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-Synthetic.json"
            (Path(directory) / name).write_text(json.dumps(populated_states()[0]), encoding="utf-8")
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    for width in (1440, 390):
                        with self.subTest(width=width):
                            tab = browser.new_page(viewport={"width": width, "height": 600})
                            try:
                                home = root + "?snapshot=" + name
                                disclosed = home + "#snapshot-collection"
                                tab.goto(disclosed)
                                summary = tab.locator(".connection-details > summary")
                                detail = tab.locator(".connection-details")
                                client = tab.get_by_label("Client ID", exact=True)
                                self.assertEqual(summary.inner_text(), "Collect a new snapshot")
                                self.assertIn("Collect a new snapshot", summary.aria_snapshot())
                                self.assertTrue(detail.evaluate("el => el.open"))
                                self.assertTrue(summary.evaluate("el => el === document.activeElement"),
                                                "cold fragment must retain focus on the disclosure")
                                tab.keyboard.press("Tab")
                                self.assertTrue(client.evaluate("el => el === document.activeElement"))
                                tab.keyboard.press("Shift+Tab")
                                self.assertTrue(summary.evaluate("el => el === document.activeElement"))
                                tab.reload()
                                self.assertTrue(summary.evaluate("el => el === document.activeElement"))

                                tab.goto(home)
                                self.assertFalse(detail.evaluate("el => el.open"))
                                tab.keyboard.press("Tab")
                                self.assertEqual(tab.evaluate("document.activeElement.className"), "skip-link")
                                source = tab.get_by_role("navigation", name="Audit source").get_by_role(
                                    "link", name="Collect snapshot", exact=True)
                                tab.evaluate("""() => {
                                    window.addEventListener('hashchange', () => { document.body.dataset.testSourceChanged = ''; }, { once: true });
                                }""")
                                source.focus()
                                tab.keyboard.press("Enter")
                                tab.wait_for_url(disclosed)
                                expect(tab.locator("body[data-test-source-changed]")).to_have_count(1)
                                expect(summary).to_be_focused()
                                tab.keyboard.press("Enter")
                                expect(tab.locator(".connection-details[open]")).to_have_count(0)
                                source.focus()
                                tab.keyboard.press("Enter")
                                expect(summary).to_be_focused()
                                self.assertTrue(detail.evaluate("el => el.open"))
                                tab.go_back()
                                self.assertEqual(tab.url, home)
                                tab.go_forward()
                                self.assertEqual(tab.url, disclosed)
                                expect(summary).to_be_focused()
                                self.assertEqual(tab.locator("#snapshot-slot select").input_value(), name)
                            finally:
                                tab.close()
                finally:
                    browser.close()

    def test_source_links_review_and_private_report_keep_selected_capture(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from urllib.parse import parse_qs, urlsplit

        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import synthetic_bundle

        with (tempfile.TemporaryDirectory() as directory, served(Workspace(directory)) as root,
              patch("aruba_central.local_ssh.available", return_value=True),
              patch("aruba_central.local_ssh.read_device") as read,
              patch("aruba_central.config_app.credential_refresh") as capture,
              sync_playwright() as pw):
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(viewport={"width": 390, "height": 844}, accept_downloads=True)
                tab.set_default_timeout(6000)
                posts = []
                tab.on("request", lambda r: posts.append(r.url) if r.method != "GET" else None)
                tab.goto(root)
                sources = tab.get_by_role("navigation", name="Audit source")
                self.assertEqual(sources.get_by_role("link").count(), 3)
                # Text and fill must switch together. Interpolating only the
                # fill briefly renders light-on-light at a theme boundary.
                for theme in ("dark", "light"):
                    self.assertTrue(sources.evaluate("""(nav, theme) => {
                        const link = nav.querySelector('a:not([aria-current])');
                        getComputedStyle(link).backgroundColor;
                        document.documentElement.dataset.theme = theme;
                        const surface = getComputedStyle(document.querySelector('.topbar')).backgroundColor;
                        return getComputedStyle(link).backgroundColor === surface;
                    }""", theme))
                controller = sources.get_by_role("link", name="Local controller")
                self.assertLess(controller.bounding_box()["y"], tab.get_by_label("Client ID").bounding_box()["y"])
                controller.focus()
                tab.keyboard.press("Enter")
                self.assertEqual(tab.get_by_label("Platform").input_value(), "wlc")
                self.assertFalse(tab.get_by_role("checkbox", name="I have permission").is_checked())
                self.assertIn("known_hosts", tab.locator("main").inner_text())
                sources.get_by_role("link", name="Saved snapshots").click()
                self.assertIn("config-audit-*.json", tab.locator("#saved-snapshots").inner_text())
                for name in ("config-audit-first.json", "config-audit-second.json"):
                    (Path(directory) / name).write_text(json.dumps(synthetic_bundle()), encoding="utf-8")
                chosen = "config-audit-first.json"
                home = root + "?snapshot=" + chosen
                tab.goto(home)
                for width in (320, 390, 768, 1024, 1440):
                    tab.set_viewport_size({"width": width, "height": 844})
                    for theme in ("light", "dark"):
                        tab.evaluate("m => document.documentElement.dataset.theme = m", theme)
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 1)
                sources.get_by_role("link", name="Saved snapshots").click()
                self.assertTrue(tab.locator(".snapshot-picker select").evaluate("el => el === document.activeElement"))
                sources.get_by_role("link", name="Local controller").click()
                sources.get_by_role("link", name="Saved snapshots").click()
                self.assertEqual(tab.locator(".snapshot-picker select").input_value(), chosen)
                sources.get_by_role("link", name="Local controller").click()
                sources.get_by_role("link", name="Collect snapshot").click()
                self.assertEqual(tab.locator(".snapshot-picker select").input_value(), chosen)
                self.assertTrue(tab.locator(".connection-form").is_visible())
                tab.get_by_text("Collect a new snapshot", exact=True).click()
                self.assertFalse(tab.locator(".connection-form").is_visible())
                sources.get_by_role("link", name="Collect snapshot").click()
                self.assertTrue(tab.locator(".connection-form").is_visible())
                self.assertTrue(tab.locator("#snapshot-collection").evaluate(
                    "el => el === document.activeElement"))
                for label in ("Inspect coverage", "Review findings", "Open private report"):
                    tab.goto(home)
                    with tab.expect_navigation() as navigation:
                        tab.get_by_role("link", name=label, exact=True).click()
                    self.assertEqual(navigation.value.status, 200)
                    self.assertEqual(parse_qs(urlsplit(tab.url).query)["snapshot"], [chosen])
                self.assertTrue(tab.get_by_role("button", name="Print / save PDF").is_visible())
                with tab.expect_download() as downloaded:
                    tab.get_by_role("link", name="Export Excel").click()
                self.assertTrue(downloaded.value.suggested_filename.endswith(".xlsx"))
                self.assertFalse(posts)
                read.assert_not_called()
                capture.assert_not_called()
            finally:
                browser.close()

    def test_architecture_report_print_hides_exports_but_keeps_report_evidence(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit
        from zipfile import ZipFile

        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import synthetic_bundle

        with tempfile.TemporaryDirectory() as directory:
            bundle = synthetic_bundle()
            names = [f"Synthetic-Device-{i}" for i in range(75)]
            bundle["results"]["ACCESS_SWITCH"]["scopes"].extend(
                {"id": str(3000 + i), "kind": "device", "name": name}
                for i, name in enumerate(names))
            capture = Path(directory) / "config-audit-report.json"
            capture.write_text(json.dumps(bundle), encoding="utf-8")
            captured = capture.read_bytes()
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                attempted = []
                try:
                    tab = browser.new_page(viewport={"width": 390, "height": 844}, accept_downloads=True)
                    origin = urlsplit(root).netloc

                    def synthetic_only(route):
                        req = route.request
                        if req.method == "GET" and urlsplit(req.url).netloc == origin:
                            route.continue_()
                        else:
                            attempted.append(req.method)
                            route.abort()

                    tab.route("**/*", synthetic_only)
                    self.assertEqual(tab.goto(root + "assessment?mode=architecture&snapshot=" + capture.name).status, 200)
                    print_action = tab.locator("#print-architecture")
                    json_action = tab.locator("[data-private-report]")
                    excel_action = tab.locator('a[href*="/architecture-xlsx?"]')
                    for action in (print_action, json_action, excel_action):
                        self.assertTrue(action.is_visible())

                    with tab.expect_download() as downloaded:
                        json_action.press("Enter")
                    report = json.loads(downloaded.value.path().read_bytes())
                    observed = {device["name"] for function in report["report"]["functions"]
                                for device in function["devices"]}
                    self.assertTrue(set(names) <= observed)
                    self.assertEqual(report["snapshot"], capture.name)
                    self.assertFalse(report["safe_to_apply"])
                    with tab.expect_download() as downloaded:
                        excel_action.press("Enter")
                    with ZipFile(downloaded.value.path()) as workbook:
                        self.assertIsNone(workbook.testzip())

                    tab.evaluate("window.print = () => { document.documentElement.dataset.printRequested = 'yes'; }")
                    print_action.press("Enter")
                    self.assertEqual(tab.locator("html").get_attribute("data-print-requested"), "yes")
                    tab.emulate_media(media="print")
                    for width in (390, 1440):
                        tab.set_viewport_size({"width": width, "height": 844})
                        for action in (print_action, json_action, excel_action):
                            self.assertFalse(action.is_visible(), (width, action))
                        for name in (names[0], names[-1]):
                            self.assertTrue(tab.get_by_text(name, exact=True).is_visible())
                        self.assertTrue(tab.get_by_text("Contains private names and identities", exact=False).is_visible())
                    self.assertFalse(attempted)
                    self.assertEqual(capture.read_bytes(), captured)
                finally:
                    browser.close()

    def test_collection_requires_an_explicit_action_after_typing_credentials(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from urllib.parse import urlsplit

        from aruba_central.config_app import Workspace, handler_for
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        received = []

        def read_only(workspace):
            base = handler_for(workspace)

            class ReadOnly(base):
                def do_POST(self):
                    received.append(True)
                    self.reply("No writes permitted in this fixture", 405)

            return ReadOnly

        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-Synthetic.json"
            capture = Path(directory) / name
            capture.write_text(json.dumps(populated_states()[0]), encoding="utf-8")
            before = capture.read_bytes()
            workspace = Workspace(directory)
            with workspace.lock:
                workspace.state = "failed; OAuth returned HTTP 401"
                workspace.phase = "Failed"
                workspace.detail = workspace.state
            with (patch("test_management_workbench_browser.handler_for", side_effect=read_only),
                  served(workspace) as root, sync_playwright() as pw):
                browser = audit_browser(pw)
                attempted = []
                netloc = urlsplit(root).netloc
                context = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                try:
                    def route(request_route):
                        request = request_route.request
                        url = urlsplit(request.url)
                        if request.method == "GET" and url.netloc == netloc:
                            return request_route.continue_()
                        attempted.append(url.path.split("/")[-1])
                        if request.method == "POST" and url.netloc == netloc:
                            # Commit a synthetic document: Firefox may omit response
                            # events for intercepted no-content navigations.
                            return request_route.fulfill(status=200, content_type="text/html",
                                                         body="<!doctype html><title>Synthetic result</title>")
                        return request_route.abort()

                    context.route("**/*", route)
                    tab = context.new_page()
                    url = root + "?snapshot=" + name
                    client = tab.get_by_label("Client ID", exact=True)
                    secret = tab.get_by_label("Client secret", exact=True)
                    connect = tab.get_by_role("button", name="Connect and refresh", exact=True)
                    test = tab.get_by_role("button", name="Test connection only", exact=True)
                    form = tab.locator(".connection-form")
                    self.assertEqual(tab.goto(url).status, 200)
                    form.evaluate("""el => {
                        el.dataset.observedSubmits = '0';
                        el.addEventListener('submit', event => {
                            if (!el.hasAttribute('data-observed-submits')) return;
                            el.dataset.observedSubmits = String(Number(el.dataset.observedSubmits) + 1);
                            // Keep the fixture open if a negative control fails.
                            event.preventDefault();
                        }, { capture: true });
                    }""")
                    test.focus()
                    tab.keyboard.press("Enter")
                    self.assertEqual(form.get_attribute("data-observed-submits"), "0", "required fields still validate")
                    self.assertEqual(secret.get_attribute("type"), "password")
                    self.assertEqual(secret.get_attribute("autocomplete"), "new-password")
                    client.fill("synthetic-client")
                    secret.fill("synthetic-placeholder")
                    for entry in (secret, client):
                        entry.press("Enter")
                        self.assertEqual(form.get_attribute("data-observed-submits"), "0",
                                         "Enter while typing must not start a full audit")
                    self.assertFalse(attempted)
                    form.evaluate("el => el.removeAttribute('data-observed-submits')")
                    self.assertEqual(secret.get_attribute("aria-describedby"), "connection-action-help")
                    self.assertTrue(tab.get_by_text("Choose a button to continue.", exact=True).is_visible())
                    secret.focus()
                    tab.keyboard.press("Tab")
                    self.assertTrue(connect.evaluate("el => el === document.activeElement"))
                    tab.keyboard.press("Tab")
                    self.assertTrue(test.evaluate("el => el === document.activeElement"))
                    with tab.expect_navigation(wait_until="load") as check:
                        tab.keyboard.press("Enter")
                    self.assertEqual(check.value.request.method, "POST")
                    self.assertTrue(urlsplit(check.value.url).path.endswith("/test-connection"))
                    self.assertEqual(tab.goto(url).status, 200)
                    self.assertEqual(tab.locator("#snapshot-slot select").input_value(), name)
                    client.fill("synthetic-client")
                    secret.fill("synthetic-placeholder")
                    connect.focus()
                    with tab.expect_navigation(wait_until="load") as start:
                        tab.keyboard.press("Enter")
                    self.assertEqual(start.value.request.method, "POST")
                    self.assertTrue(urlsplit(start.value.url).path.endswith("/credentials"))
                    self.assertEqual(attempted, ["test-connection", "credentials"])
                    self.assertFalse(received)
                    self.assertEqual(capture.read_bytes(), before)
                    self.assertEqual(list(Path(directory).iterdir()), [capture])
                finally:
                    context.close()
                    browser.close()
