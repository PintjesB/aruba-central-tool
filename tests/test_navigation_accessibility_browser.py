"""Keyboard navigation and shared theme contrast checks on real browser engines."""
import unittest
from aruba_central.workspace_ui import page,intro,navigation
from test_toolbox_visual_audit import audit_browser,task_surface_metrics
from test_management_workbench_browser import sync_playwright


# Synthetic event variants; this suite does not drive an OS input method.
IME_KEY = """(el, [key, isComposing, legacy]) => {
  const event = new KeyboardEvent('keydown', {key, isComposing, bubbles:true, cancelable:true});
  if(legacy)Object.defineProperty(event, 'keyCode', {value:229});
  return el.dispatchEvent(event);
}"""


@unittest.skipUnless(sync_playwright,"Browser test dependency unavailable")
class NavigationAccessibilityTests(unittest.TestCase):
    def test_escape_clears_the_overview_tool_filter_without_losing_focus(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-synthetic.json"
            original = json.dumps(populated_states()[0]).encode()
            capture.write_bytes(original)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
                    denied = []
                    def fixture_only(route):
                        req = route.request
                        if req.method == "GET" and urlsplit(req.url).netloc == urlsplit(root).netloc:
                            return route.continue_()
                        denied.append(req.method)
                        return route.abort()
                    tab.route("**/*", fixture_only)
                    self.assertEqual(tab.goto(root + "?snapshot=" + capture.name).status, 200)
                    launcher = tab.locator("[data-tool-launcher]")
                    groups = launcher.locator("[data-tool-category]")
                    groups.first.locator("summary").press("Enter")
                    group_states = lambda: groups.evaluate_all("nodes=>nodes.map(group=>group.open)")
                    original_states = group_states()
                    self.assertIn(True, original_states)
                    self.assertIn(False, original_states)
                    search = launcher.locator("[data-tool-filter]")
                    empty = launcher.locator("[data-tool-empty]")
                    search.fill("zzzz-unmatched-synthetic-phrase")
                    expect(empty).to_be_visible()
                    composition_escape = search.evaluate("""el => el.dispatchEvent(new KeyboardEvent(
                        'keydown', {key:'Escape', isComposing:true, bubbles:true, cancelable:true}))""")
                    self.assertTrue(composition_escape)
                    self.assertEqual(search.input_value(), "zzzz-unmatched-synthetic-phrase")
                    search.press("Escape")
                    self.assertEqual(search.input_value(), "")
                    expect(empty).to_be_hidden()
                    expect(search).to_be_focused()
                    self.assertEqual(group_states(), original_states)
                    self.assertEqual(denied, [])
                    self.assertEqual(capture.read_bytes(), original)
                finally:
                    browser.close()

    def test_short_mobile_worklist_keeps_an_operable_sort_control(self):
        from playwright.sync_api import expect
        from aruba_central.workspace_ui import table, tr

        records = [tr("Switch 10", "VLAN", "Observed", "Saved"), tr("Switch 2", "VLAN", "Observed", "Saved")]
        headers = ("Device", "Module", "State", "Evidence")
        html = page("Capture worklists", intro("Capture worklists")
                    + '<section id="short">' + table(headers, records, search=True) + '</section>'
                    + '<section id="single">' + table(headers, records[:1], search=True) + '</section>'
                    + '<section id="static">' + table(headers, records) + '</section>')
        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
                requests = []
                def deny_requests(route):
                    requests.append(route.request.url)
                    route.abort()
                tab.route("**/*", deny_requests)
                tab.set_content(html)
                short = tab.locator("#short")
                sort = short.get_by_role("combobox", name="Sort records")
                expect(sort).to_be_visible(timeout=1200)
                expect(short.locator("thead button").first).to_have_attribute("tabindex", "-1")
                sort.select_option("0:1")
                expect(short.locator("tbody tr").first.locator("td").first).to_have_text("Switch 2")
                expect(short.locator("th").first).to_have_attribute("aria-sort", "ascending")
                sort.select_option("")
                expect(short.locator("tbody tr").first.locator("td").first).to_have_text("Switch 10")
                self.assertEqual(short.locator("th[aria-sort]").count(), 0)
                self.assertEqual(tab.locator("#single select[aria-label='Sort records']").count(), 0)
                self.assertEqual(tab.locator("#static select[aria-label='Sort records']").count(), 0)
                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), 392)
                tab.set_viewport_size({"width": 1280, "height": 800})
                expect(sort).to_be_hidden()
                button = short.get_by_role("button", name="Device", exact=True)
                expect(button).to_be_visible()
                button.press("Enter")
                expect(short.locator("tbody tr").first.locator("td").first).to_have_text("Switch 2")
                self.assertEqual(requests, [])
            finally:
                browser.close()

    def test_configuration_search_history_tracks_the_selected_capture(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlencode, urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        from test_management_workbench_browser import served

        def bundle(prefix):
            result = fixture()
            views = result["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
            scope = next(item for item in views if item["scope"] == "3")
            for key in ("local_view", "effective_view"):
                scope[key]["profiles"].update(
                    {str(i): {"vlan": i, "name": f"{prefix} {i}"} for i in range(1000, 1012)})
            return json.dumps(result).encode()

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-report-fixture.json"
            capture.write_bytes(bundle("Previous synthetic VLAN"))
            replacement = bundle("New synthetic VLAN")
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
                    denied = []
                    def fixture_only(route):
                        request = route.request
                        if request.method == "GET" and urlsplit(request.url).netloc == urlsplit(root).netloc:
                            return route.continue_()
                        denied.append(request.method)
                        return route.abort()
                    tab.route("**/*", fixture_only)
                    address = root + "report?" + urlencode({"snapshot": capture.name, "persona": "ACCESS_SWITCH",
                                                           "module": "layer2-vlan", "scope": "3", "view": "local"})
                    self.assertEqual(tab.goto(address).status, 200)
                    worklist = tab.locator("#configuration-profile-worklist")
                    search = worklist.locator("[data-table-search]")
                    count = worklist.locator("[data-table-count]")

                    def reload_same_entry():
                        with tab.expect_navigation(wait_until="load") as navigation:
                            tab.evaluate("() => { setTimeout(() => location.reload(), 0); }")
                        self.assertEqual(navigation.value.status, 200)

                    search.fill("Previous synthetic VLAN")
                    expect(count).to_have_text("12 of 17 records")
                    reload_same_entry()
                    expect(search).to_have_value("Previous synthetic VLAN")
                    expect(count).to_have_text("12 of 17 records")

                    fresh = capture.with_suffix(".partial")
                    fresh.write_bytes(replacement)
                    fresh.replace(capture)
                    reload_same_entry()
                    expect(search).to_have_value("", timeout=1200)
                    expect(count).to_have_text("17 records")
                    expect(worklist.get_by_text("1000 · New synthetic VLAN 1000", exact=True)).to_be_visible()
                    self.assertEqual(denied, [])
                    self.assertEqual(capture.read_bytes(), replacement)
                finally:
                    browser.close()

    def test_quick_navigation_does_not_consume_text_composition(self):
        from playwright.sync_api import expect

        root = "/synthetic/"
        snapshot = "config-audit-fixture.json"
        html = page("Overview", intro("Overview"), navigation(root, snapshot))
        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(viewport={"width": 1280, "height": 800}, service_workers="block")
                requests = []
                def deny_requests(route):
                    requests.append(route.request.url)
                    route.abort()
                tab.route("**/*", deny_requests)
                tab.set_content(html)
                tab.evaluate("""() => {
                  window.commandClicks = [];
                  document.addEventListener('click', event => {
                    const result = event.target.closest('.command-result');
                    if(result){ event.preventDefault(); window.commandClicks.push(result.getAttribute('href')); }
                  }, true);
                }""")
                opener = tab.locator("#workspace-command")
                opener.click()
                palette = tab.locator("#workspace-palette")
                query = palette.locator("#command-query")
                query.fill("スイッチ A")
                selection = palette.locator("#command-results .selected")
                first = selection.get_attribute("href")
                self.assertIn("mode=entities", first)
                for key in ("Enter", "ArrowDown", "ArrowUp", "Escape"):
                    for composing, legacy in ((True, False), (False, True)):
                        with self.subTest(control="palette", key=key, composing=composing):
                            expect(palette).to_be_visible()
                            self.assertTrue(query.evaluate(IME_KEY, [key, composing, legacy]))
                            expect(query).to_be_focused()
                            self.assertEqual(selection.get_attribute("href"), first)
                            self.assertEqual(tab.evaluate("window.commandClicks"), [])
                query.press("ArrowDown")
                second = selection.get_attribute("href")
                self.assertNotEqual(second, first)
                query.press("Enter")
                self.assertEqual(tab.evaluate("window.commandClicks"), [second])
                query.press("Escape")
                expect(palette).to_be_hidden()
                expect(opener).to_be_focused()
                self.assertEqual(requests, [])
            finally:
                browser.close()

    def test_filter_escape_does_not_discard_text_composition(self):
        from playwright.sync_api import expect
        from aruba_central.workspace_ui import table, tool_launcher, tr

        root = "/synthetic/"
        snapshot = "config-audit-fixture.json"
        html = page("Overview", intro("Overview") + tool_launcher(root, snapshot)
                    + table(("Device",), [tr("スイッチ A"), tr("Switch B")], search=True, force_search=True),
                    navigation(root, snapshot))
        with sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(viewport={"width": 1280, "height": 800})
                tab.set_content(html)
                for selector in ("[data-tool-filter]", "[data-table-search]"):
                    search = tab.locator(selector)
                    for composing, legacy in ((True, False), (False, True)):
                        with self.subTest(control=selector, composing=composing):
                            search.fill("スイッチ")
                            self.assertTrue(search.evaluate(IME_KEY, ["Escape", composing, legacy]))
                            expect(search).to_have_value("スイッチ")
                    search.fill("スイッチ")
                    search.press("Escape")
                    expect(search).to_have_value("")
                    expect(search).to_be_focused()
            finally:
                browser.close()

    def test_snapshot_choice_does_not_navigate_until_opened(self):
        import json
        import os
        import tempfile
        from pathlib import Path
        from urllib.parse import parse_qs, urlencode, urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            captures = {}
            wide_name = "W" * 24 + "-synthetic-capture-" + "W" * 24
            names = [f"config-audit-{label}-{wide_name}.json" for label in ("new", "mid", "old")]
            for index, name in enumerate(names):
                path = Path(directory) / name
                captures[path] = json.dumps(populated_states()[0]).encode()
                path.write_bytes(captures[path])
                os.utime(path, (1700000003 - index,) * 2)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    for width, scripts in ((1440, True), (320, True), (390, False), (320, False)):
                        with self.subTest(width=width, scripts=scripts):
                            tab = browser.new_page(viewport={"width": width, "height": 844},
                                                   java_script_enabled=scripts, service_workers="block")
                            held = []
                            def fixture_requests(route):
                                req = route.request
                                if req.method == "GET" and urlsplit(req.url).netloc == urlsplit(root).netloc:
                                    return route.continue_()
                                held.append(req.method)
                                return route.abort()
                            tab.route("**/*", fixture_requests)
                            address = root + "advanced?" + urlencode({"snapshot": names[0], "workflow": "variants"})
                            self.assertEqual(tab.goto(address).status, 200)
                            picker = tab.locator(".snapshot-picker")
                            selector = picker.get_by_role("combobox", name="Snapshot")
                            expect(selector).to_have_value(names[0])
                            changes = []
                            tab.on("framenavigated", lambda frame: changes.append(frame.url) if frame == tab.main_frame else None)
                            selector.press("ArrowDown")
                            # Dispatch/route the native change, if it causes navigation.
                            tab.wait_for_timeout(175)
                            self.assertEqual(changes, [], "Choosing a snapshot navigates before the operator opens it")
                            expect(selector).to_have_value(names[1])
                            selector.press("ArrowDown")
                            expect(selector).to_have_value(names[2])
                            expect(selector).to_be_focused()
                            open_snapshot = picker.get_by_role("button", name="Open snapshot")
                            tab.keyboard.press("Tab")
                            expect(open_snapshot).to_be_focused()
                            box = open_snapshot.bounding_box()
                            self.assertGreaterEqual(box["x"], 0)
                            self.assertLessEqual(box["x"] + box["width"], width + 1)
                            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), width + 1)
                            with tab.expect_navigation() as opened:
                                tab.keyboard.press("Enter")
                            self.assertEqual(opened.value.status, 200)
                            self.assertEqual(parse_qs(urlsplit(tab.url).query),
                                             {"snapshot": [names[2]], "workflow": ["variants"]})
                            self.assertEqual(len(changes), 1)
                            self.assertEqual(held, [])
                            tab.close()
                finally:
                    browser.close()
            self.assertEqual({p: p.read_bytes() for p in captures}, captures)

    def test_connection_probe_does_not_show_collection_progress(self):
        import tempfile
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace

        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            html = workspace.home()
            with sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    requests = []
                    def deny_requests(route):
                        requests.append(route.request.url)
                        route.abort()

                    cases = (
                        ("Test connection only", "Testing connection…", "testing", False),
                        ("Connect and refresh", "Connecting to Central…", "running", True),
                    )
                    for action, title, state, show_progress in cases:
                        with self.subTest(action=action):
                            tab = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
                            tab.route("**/*", deny_requests)
                            tab.set_content(html)
                            form = tab.locator(".connection-form")
                            # Preserve native validation and submitter while stopping before navigation.
                            form.evaluate("""el => el.addEventListener('submit', event => {
                                event.preventDefault();
                                el.dataset.observedAction = event.submitter?.textContent.trim();
                            }, {capture:true, once:true})""")
                            form.get_by_label("Client ID", exact=True).fill("synthetic-client")
                            form.get_by_label("Client secret", exact=True).fill("synthetic-placeholder")
                            form.get_by_role("button", name=action, exact=True).press("Enter")
                            expect(form).to_have_attribute("data-observed-action", action)
                            self.assertEqual(tab.locator("#audit-title").inner_text(), title)
                            self.assertEqual(tab.locator("#audit-state").get_attribute("data-state"), state)
                            self.assertEqual(tab.locator("#audit-progress").is_visible(), show_progress)
                            if action == "Test connection only":
                                self.assertIn("No snapshot will be collected", tab.locator("#audit-detail").inner_text())
                                expect(tab.locator("#audit-count")).to_be_hidden()
                            for button in ("Test connection only", "Connect and refresh"):
                                expect(form.get_by_role("button", name=button, exact=True)).to_be_disabled()
                    self.assertEqual(requests, [])
                    self.assertEqual(workspace.status()["state"], "idle")
                    self.assertEqual(list(workspace.directory.iterdir()), [])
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


    def test_collection_requires_explicit_keyboard_action(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from urllib.parse import urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace, handler_for
        from test_consolidation import fixture
        from test_management_workbench_browser import served

        server_posts = []
        def fixture_handler(workspace):
            class RejectWrites(handler_for(workspace)):
                def do_POST(self):
                    server_posts.append(True)
                    self.reply("No writes allowed in this fixture", 405)
            return RejectWrites

        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(directory)
            capture = Path(directory) / "config-audit-synthetic.json"
            original = json.dumps(fixture()).encode()
            capture.write_bytes(original)
            with (patch("test_management_workbench_browser.handler_for", side_effect=fixture_handler),
                  served(workspace) as root, sync_playwright() as pw):
                browser = audit_browser(pw)
                try:
                    for width, scripts in ((1440, True), (390, False)):
                        with self.subTest(width=width, scripts=scripts):
                            tab = browser.new_page(viewport={"width": width, "height": 844},
                                                   java_script_enabled=scripts, service_workers="block")
                            submitted, denied = [], []
                            def fixture_requests(route):
                                req = route.request
                                target = urlsplit(req.url)
                                if target.netloc == urlsplit(root).netloc:
                                    if req.method == "GET":
                                        return route.continue_()
                                    if req.method == "POST":
                                        submitted.append(target.path.rsplit("/", 1)[-1])
                                        return route.fulfill(status=200, content_type="text/html",
                                                             body="<!doctype html><title>Synthetic result</title>")
                                denied.append(req.method)
                                return route.abort()
                            tab.route("**/*", fixture_requests)
                            address = root + "?snapshot=" + capture.name
                            self.assertEqual(tab.goto(address).status, 200)
                            form = tab.locator(".connection-form")
                            owner = form.get_by_label("Client ID", exact=True)
                            secret = form.get_by_label("Client secret", exact=True)
                            tenant = form.get_by_label("Tenant name (optional)", exact=True)
                            collect = form.get_by_role("button", name="Connect and refresh", exact=True)
                            probe = form.get_by_role("button", name="Test connection only", exact=True)
                            tab.get_by_text("Collect a new snapshot", exact=True).press("Enter")
                            owner.fill("synthetic-client")
                            secret.fill("synthetic-placeholder")
                            tenant.fill("Synthetic")
                            for field in (secret, owner, tenant):
                                field.press("Enter")
                                # Let the browser deliver a native navigation if it implicitly submitted.
                                tab.wait_for_timeout(175)
                                self.assertEqual(submitted, [], "Enter in an input implicitly starts a full capture")
                                expect(field).to_be_focused()
                            self.assertEqual(secret.get_attribute("aria-describedby"), "connection-action-help")
                            expect(tab.get_by_text("Choose an action to continue.", exact=True)).to_be_visible()
                            for button, suffix in ((probe, "test-connection"), (collect, "credentials")):
                                with tab.expect_navigation(wait_until="load") as posted:
                                    button.press("Enter")
                                self.assertEqual(posted.value.request.method, "POST")
                                self.assertTrue(urlsplit(posted.value.url).path.endswith("/" + suffix))
                                self.assertEqual(tab.goto(address).status, 200)
                                tab.get_by_text("Collect a new snapshot", exact=True).press("Enter")
                                owner.fill("synthetic-client")
                                secret.fill("synthetic-placeholder")
                            self.assertEqual(submitted, ["test-connection", "credentials"])
                            self.assertEqual(denied, [])
                            tab.close()
                finally:
                    browser.close()
            self.assertEqual(capture.read_bytes(), original)
            self.assertEqual(list(Path(directory).iterdir()), [capture])
            self.assertEqual(server_posts, [])

    def test_findings_search_history_is_bound_to_the_exact_saved_capture(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlencode, urlsplit
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        from test_management_workbench_browser import served
        from test_toolbox_visual_audit import populated_states

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-example.json"
            original = fixture()
            for scope in original["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]:
                if scope["scope"] in ("3", "4"):
                    for key in ("local_view", "effective_view"):
                        scope[key]["profiles"].update(
                            (str(i), {"vlan": i, "name": f"Synthetic segment {i:04d}"}) for i in range(1000, 1044))
            capture.write_text(json.dumps(original), encoding="utf-8")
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
                    search.fill("1043")
                    self.assertEqual(count.inner_text(), "1 of 47 records")
                    reload_same_history_entry()
                    self.assertEqual(search.input_value(), "1043")
                    self.assertEqual(tab.goto(root + "assessment?" + query + "&mode=customer-report").status, 200)
                    tab.go_back()
                    self.assertEqual(search.input_value(), "1043")

                    capture.write_text(replacement, encoding="utf-8")
                    reload_same_history_entry()
                    self.assertIn(capture.name, tab.url)
                    self.assertEqual(search.input_value(), "")
                    self.assertEqual(count.inner_text(), "3 records")
                    self.assertEqual(requests, [])
                    self.assertEqual(capture.read_text(encoding="utf-8"), replacement)
                finally:
                    browser.close()


    def test_inventory_search_history_does_not_hide_replacement_capture(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        from test_management_workbench_browser import served

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-inventory-fixture.json"
            original = fixture()
            original["results"]["ACCESS_SWITCH"]["scopes"][2]["name"] = "OriginalSwitchXYZ"
            capture.write_text(json.dumps(original), encoding="utf-8")
            replacement = fixture()
            replacement["results"]["ACCESS_SWITCH"]["scopes"][2]["name"] = "New Snapshot Device"
            replaced_bytes = json.dumps(replacement).encode()
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
                    denied = []
                    def fixture_only(route):
                        request = route.request
                        if request.method == "GET" and urlsplit(request.url).netloc == urlsplit(root).netloc:
                            return route.continue_()
                        denied.append(request.method)
                        return route.abort()
                    tab.route("**/*", fixture_only)
                    self.assertEqual(tab.goto(root + "scopes?snapshot=" + capture.name).status, 200)
                    search = tab.locator("[data-table-search]")
                    count = tab.locator("[data-table-count]")

                    def reload_same_entry():
                        with tab.expect_navigation(wait_until="load") as navigation:
                            tab.evaluate("() => { setTimeout(() => location.reload(), 0); }")
                        self.assertEqual(navigation.value.status, 200)

                    search.fill("OriginalSwitchXYZ")
                    expect(count).to_have_text("1 of 5 records")
                    reload_same_entry()
                    expect(search).to_have_value("OriginalSwitchXYZ")
                    expect(count).to_have_text("1 of 5 records")

                    staged = capture.with_suffix(".partial")
                    staged.write_bytes(replaced_bytes)
                    staged.replace(capture)
                    reload_same_entry()
                    expect(search).to_have_value("")
                    expect(count).to_have_text("5 records")
                    expect(tab.get_by_text("New Snapshot Device", exact=True)).to_be_visible()
                    self.assertEqual(denied, [])
                    self.assertEqual(capture.read_bytes(), replaced_bytes)
                finally:
                    browser.close()

    def test_library_search_history_does_not_hide_replacement_profiles(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlencode, urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        from test_management_workbench_browser import served

        def bundle(prefix):
            result = fixture()
            profiles = result["library"]["modules"]["layer2-vlan"]["profiles"]
            profiles.update({str(i): {"vlan": i, "name": f"{prefix} {i}"} for i in range(1000, 1012)})
            return json.dumps(result).encode()

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-library-fixture.json"
            capture.write_bytes(bundle("Previous synthetic VLAN"))
            replacement = bundle("New synthetic VLAN")
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
                    denied = []
                    def fixture_only(route):
                        request = route.request
                        if request.method == "GET" and urlsplit(request.url).netloc == urlsplit(root).netloc:
                            return route.continue_()
                        denied.append(request.method)
                        return route.abort()
                    tab.route("**/*", fixture_only)
                    address = root + "library?" + urlencode({"snapshot": capture.name, "module": "layer2-vlan"})
                    self.assertEqual(tab.goto(address).status, 200)
                    search = tab.locator("[data-table-search]")
                    count = tab.locator("[data-table-count]")

                    def reload_same_entry():
                        with tab.expect_navigation(wait_until="load") as navigation:
                            tab.evaluate("() => { setTimeout(() => location.reload(), 0); }")
                        self.assertEqual(navigation.value.status, 200)

                    search.fill("Previous synthetic VLAN")
                    expect(count).to_have_text("12 of 14 records")
                    reload_same_entry()
                    expect(search).to_have_value("Previous synthetic VLAN")
                    expect(count).to_have_text("12 of 14 records")

                    staged = capture.with_suffix(".partial")
                    staged.write_bytes(replacement)
                    staged.replace(capture)
                    reload_same_entry()
                    expect(search).to_have_value("", timeout=1200)
                    expect(count).to_have_text("14 records")
                    expect(tab.get_by_role("link", name="VLAN 1000 · New synthetic VLAN 1000", exact=True)).to_be_visible()
                    self.assertEqual(denied, [])
                    self.assertEqual(capture.read_bytes(), replacement)
                finally:
                    browser.close()

    def test_comparison_search_history_does_not_hide_replacement_findings(self):
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlencode, urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_toolbox_visual_audit import synthetic_bundle
        from test_management_workbench_browser import served

        def bundle(first_vlan):
            capture = synthetic_bundle()
            records = capture["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
            for scope, label in (("3", "Reference"), ("4", "Comparison")):
                row = next(record for record in records if record["scope"] == scope)
                row["effective_view"] = {
                    "status": "list_parsed", "count_confirmed": True,
                    "profiles": {str(i): {"vlan": i, "name": f"{label} VLAN {i}"}
                                 for i in range(first_vlan, first_vlan + 12)},
                }
            return json.dumps(capture).encode()

        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-compare-fixture.json"
            capture.write_bytes(bundle(2000))
            replacement = bundle(3000)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
                    denied = []
                    def fixture_only(route):
                        request = route.request
                        if request.method == "GET" and urlsplit(request.url).netloc == urlsplit(root).netloc:
                            return route.continue_()
                        denied.append(request.method)
                        return route.abort()
                    tab.route("**/*", fixture_only)
                    address = root + "compare?" + urlencode({"snapshot": capture.name, "persona": "ACCESS_SWITCH",
                                                           "left": "3", "right": "4", "module": "layer2-vlan"})
                    self.assertEqual(tab.goto(address).status, 200)
                    grid = tab.locator("#comparison-findings > .data-grid")
                    search = grid.locator("[data-table-search]")
                    count = grid.locator("[data-table-count]")

                    def evidence_bindings():
                        return [tab.locator("#" + section).get_attribute("data-snapshot-binding")
                                for section in ("comparison-findings", "comparison-module-evidence")]

                    def reload_same_entry():
                        with tab.expect_navigation(wait_until="load") as navigation:
                            tab.evaluate("() => { setTimeout(() => location.reload(), 0); }")
                        self.assertEqual(navigation.value.status, 200)

                    original_bindings = evidence_bindings()
                    self.assertTrue(original_bindings[0])
                    self.assertEqual(*original_bindings)
                    search.fill("2005")
                    expect(count).to_have_text("1 of 12 records")
                    reload_same_entry()
                    expect(search).to_have_value("2005")
                    expect(count).to_have_text("1 of 12 records")

                    staged = capture.with_suffix(".partial")
                    staged.write_bytes(replacement)
                    staged.replace(capture)
                    reload_same_entry()
                    expect(search).to_have_value("", timeout=1200)
                    new_bindings = evidence_bindings()
                    self.assertTrue(new_bindings[0])
                    self.assertEqual(*new_bindings)
                    self.assertNotEqual(original_bindings, new_bindings)
                    expect(count).to_have_text("12 records")
                    expect(grid.get_by_text("3005", exact=True).first).to_be_visible()
                    self.assertEqual(denied, [])
                    self.assertEqual(capture.read_bytes(), replacement)
                finally:
                    browser.close()

    def test_findings_sort_only_moves_the_displayed_page(self):
        import csv
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import expect
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        from test_management_workbench_browser import served

        # Use the real Findings page with more than five pages of synthetic rows.
        bundle = fixture()
        for scope in bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]:
            if scope["scope"] in ("3", "4"):
                for key in ("local_view", "effective_view"):
                    scope[key]["profiles"].update(
                        (str(i), {"vlan": i, "name": f"Office segment {i:04d}"}) for i in range(1000, 1150))
        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "config-audit-sort.json"
            original = json.dumps(bundle).encode()
            capture.write_bytes(original)
            with served(Workspace(directory)) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True,
                                           service_workers="block")
                    denied = []
                    def local_only(route):
                        if route.request.method == "GET" and urlsplit(route.request.url).netloc == urlsplit(root).netloc:
                            return route.continue_()
                        denied.append(route.request.method)
                        return route.abort()
                    tab.route("**/*", local_only)
                    self.assertEqual(tab.goto(root + "assessment?snapshot=" + capture.name).status, 200)
                    grid = tab.locator("#bulk-review-table")
                    visible = grid.locator("tbody tr:not([hidden]) [data-bulk-key]")
                    expect(visible).to_have_count(30)
                    selection = grid.get_by_role("checkbox", name="Select 1000", exact=True)
                    selection.press("Space")
                    expect(selection).to_be_checked()
                    grid.locator("tbody").evaluate("""body => {
                        const observer = new MutationObserver(rs => {
                            body.dataset.moves = String(Number(body.dataset.moves || 0) +
                                rs.reduce((sum,r) => sum + r.addedNodes.length + r.removedNodes.length,0));
                        });
                        observer.observe(body, {childList:true});
                    }""")
                    sort = grid.get_by_role("button", name="Finding", exact=True)
                    sort.press("Enter")
                    expect(visible.first).to_have_attribute("aria-label", "Select 10")
                    sort.press("Enter")
                    expect(sort).to_be_focused()
                    expect(visible.first).to_have_attribute("aria-label", "Select 1149")
                    self.assertLessEqual(int(grid.locator("tbody").get_attribute("data-moves") or 0), 116)
                    grid.locator("[data-next]").press("Enter")
                    expect(visible.first).to_have_attribute("aria-label", "Select 1119")
                    search = grid.locator("[data-table-search]")
                    search.fill("no synthetic finding matches this")
                    expect(grid.locator("[data-table-empty]")).to_be_visible()
                    self.assertTrue(grid.locator('[aria-label="Select 1000"]').is_checked())
                    search.fill("")
                    expect(visible.first).to_have_attribute("aria-label", "Select 1149")
                    with tab.expect_download() as downloaded:
                        grid.get_by_role("button", name="Export filtered CSV").press("Enter")
                    with downloaded.value.path().open(encoding="utf-8-sig", newline="") as stream:
                        exported = list(csv.reader(stream))
                    self.assertEqual([int(row[0].removeprefix("VLAN ").split()[0]) for row in exported[1:]], [*range(1149,999,-1),30,20,10])
                    self.assertEqual(denied, [])
                    self.assertEqual(capture.read_bytes(), original)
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
                            field = views.get_by_role("textbox", name="Save current view")
                            field.fill("スイッチ")
                            for composing, legacy in ((True, False), (False, True)):
                                self.assertTrue(field.evaluate(IME_KEY, ["Escape", composing, legacy]))
                                self.assertTrue(views.evaluate("el=>el.open"))
                                expect(field).to_be_focused()
                                expect(field).to_have_value("スイッチ")
                            field.press("Escape")
                            self.assertFalse(views.evaluate("el=>el.open"))
                            expect(trigger).to_be_focused()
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
                            page_errors = []
                            tab.on("pageerror", lambda exc: page_errors.append(str(exc)))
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
                            if width == 390:
                                # Keep the existing narrow-paper table layout when screen cards turn off.
                                tab.emulate_media(media="print")
                                sheet = table.locator(".advisor-table")
                                expect(sheet).to_have_css("min-width", "0px")
                                expect(row.locator("td").last).to_have_css("position", "static")
                            tab.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
                            self.assertEqual(page_errors, [])
                            self.assertEqual(denied, [])
                            context.close()
                    self.assertEqual(capture.read_bytes(), source)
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
