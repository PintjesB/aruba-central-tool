"""Browser qualification for local reusable audit definitions."""
import json, tempfile, unittest, os
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from aruba_central.config_app import Workspace
from aruba_central.local_audit_collections import save_collection, list_collections, read_collection
from aruba_central.audit_rule_collection_view import EXAMPLE
from test_consolidation import fixture
from test_management_workbench_browser import served, sync_playwright
from test_toolbox_visual_audit import audit_browser


@unittest.skipUnless(sync_playwright, "Browser dependency unavailable")
class AuditCollectionBrowserTests(unittest.TestCase):
    def test_import_and_compose_saved_definitions(self):
        with tempfile.TemporaryDirectory() as d:
            name = "config-audit-test.json"
            capture = Path(d) / name
            capture.write_text(json.dumps(fixture()))
            original = capture.read_bytes()
            a, b = deepcopy(EXAMPLE), deepcopy(EXAMPLE)
            b["name"] = "Other"; b["rules"][0]["name"] = "Other check"
            b["rules"][0]["expected"] = 9007199254740993
            left, right = save_collection(d, a), save_collection(d, b)
            w = Workspace(d)
            q = {"snapshot": name, "mode": "audit-collections"}
            with served(w) as address, sync_playwright() as pw:
                browser = audit_browser(pw)
                try:
                    tab = browser.new_page(viewport={"width":390,"height":844}, accept_downloads=True)
                    tab.set_default_timeout(5000)
                    self.assertEqual(tab.goto(address+"assessment?"+urlencode(q)).status,200)
                    self.assertEqual(tab.locator("#audit-collection-editor").count(),0)
                    combine = tab.get_by_text("Combine saved collections",exact=True)
                    combine.click()
                    tab.locator("#combine-audit-form button").click()
                    self.assertIn("Choose two to ten",tab.locator("#combine-status").inner_text())
                    tab.get_by_role("link",name="Create or import collection").click()
                    editor = tab.locator('textarea[name="collection"]')
                    tab.get_by_text("Import or edit JSON",exact=True).click()
                    for doc in (b, {"report":{"collection":"decoy","private":"ignored"}, "collection":b}):
                        tab.locator("#audit-collection-file").set_input_files({"name":"review.json","mimeType":"application/json","buffer":json.dumps(doc).encode()})
                        tab.wait_for_function("document.querySelector('#audit-import-status').textContent.startsWith('Collection loaded')")
                        self.assertEqual(json.loads(editor.input_value()),b)
                    tab.locator("#audit-collection-file").set_input_files({"name":"bad.json","mimeType":"application/json","buffer":b"not JSON"})
                    tab.wait_for_function("document.querySelector('#audit-import-status').textContent.startsWith('Invalid')")
                    self.assertEqual(json.loads(editor.input_value()),b)
                    tab.get_by_role("button",name="Open structured editor").click()
                    self.assertTrue(tab.locator("#audit-structured").is_visible())
                    self.assertEqual(tab.locator('[data-key="value"]').input_value(),"9007199254740993")
                    tab.get_by_role("button",name="Save local copy").click()
                    tab.locator("#audit-rule-results").wait_for()
                    saved = [record for record in list_collections(d) if record["id"] not in (left,right)]
                    self.assertEqual(len(saved),1)
                    self.assertEqual(read_collection(d,saved[0]["id"]),b)
                    tab.get_by_role("link",name="Edit a copy").click()
                    tab.locator("#audit-json-tools > summary").click()
                    tab.get_by_role("button",name="Edit JSON",exact=True).click()
                    self.assertEqual(json.loads(editor.input_value()),b)
                    tab.goto(address+"assessment?"+urlencode({**q,"combine":left+","+right,"combined_name":"Joined"}))
                    tab.get_by_text("Edit collection",exact=True).click()
                    tab.locator("#audit-json-tools > summary").click()
                    tab.get_by_role("button",name="Edit JSON",exact=True).click()
                    result=json.loads(editor.input_value())
                    guard=lambda:tab.evaluate("()=>{const event=new Event('beforeunload',{cancelable:true});window.dispatchEvent(event);return event.defaultPrevented;}")
                    self.assertTrue(guard())
                    self.assertTrue(tab.get_by_text("Not saved locally",exact=True).is_visible())
                    self.assertEqual(result["name"],"Joined")
                    self.assertEqual([rule["expected"] for rule in result["rules"]],[20,9007199254740993])
                    self.assertEqual(capture.read_bytes(),original)
                finally:
                    browser.close()

    def test_structured_rules_evaluate_export_and_recover_invalid_draft(self):
        from zipfile import ZipFile
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            capture=Path(d)/name
            capture.write_text(json.dumps(fixture()))
            original=capture.read_bytes()
            q={"snapshot":name,"mode":"audit-collections","collection_task":"edit"}
            with served(Workspace(d)) as address,sync_playwright() as pw:
                browser=audit_browser(pw)
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844},accept_downloads=True)
                    tab.set_default_timeout(5000)
                    tab.goto(address+"assessment?"+urlencode(q))
                    self.assertTrue(tab.locator("#audit-structured").is_visible())
                    self.assertFalse(tab.locator('textarea[name="collection"]').is_visible())
                    tab.locator("#audit-collection-name").fill("Offline VLAN review")
                    first=tab.locator("#audit-rules > details").first
                    def fill_rule(row,title,field,kind,value):
                        row.locator('[data-key="name"]').fill(title)
                        row.locator('[data-key="persona"]').select_option("ACCESS_SWITCH")
                        row.locator('[data-key="module"]').select_option("layer2-vlan")
                        row.locator('[data-key="field"]').fill(field)
                        row.locator('[data-key="kind"]').select_option(kind)
                        row.locator('[data-key="value"]').fill(value)
                    fill_rule(first,"VLAN identity","vlan","number","20")
                    first.locator('[data-key="operator"]').select_option("at_least")
                    self.assertEqual(first.locator('[data-key="kind"]').evaluate("el=>Array.from(el.options,o=>o.value)"),["number"])
                    self.assertEqual(first.locator('[data-key="value"]').input_value(),"20")
                    first.locator(".audit-selectors > summary").click()
                    first.locator('[data-key="scope"]').fill("3")
                    first.locator('[data-key="identity"]').fill("20")
                    tab.get_by_role("button",name="Add rule").click()
                    second=tab.locator("#audit-rules > details").nth(1)
                    fill_rule(second,"Profile text","name","string","Local repeat")
                    second.locator('[data-key="operator"]').select_option("one_of")
                    self.assertEqual(second.locator('[data-key="kind"]').input_value(),"json")
                    self.assertEqual(second.locator('[data-key="kind"]').evaluate("el=>Array.from(el.options,o=>o.value)"),["json"])
                    second.locator('[data-key="value"]').fill("{}")
                    tab.get_by_role("button",name="Evaluate collection").click()
                    self.assertIn("one to fifty values",tab.locator("#audit-editor-error").inner_text())
                    self.assertEqual(list_collections(d),[])
                    second.locator('[data-key="operator"]').select_option("equals")
                    self.assertIn("string",second.locator('[data-key="kind"]').evaluate("el=>Array.from(el.options,o=>o.value)"))
                    second.locator('[data-key="kind"]').select_option("string")
                    second.locator('[data-key="value"]').fill("Local repeat")
                    tab.get_by_role("button",name="Add rule").click()
                    third=tab.locator("#audit-rules > details").nth(2)
                    fill_rule(third,"Allowed VLAN","vlan","number","20")
                    third.locator('[data-key="operator"]').select_option("one_of")
                    third.locator('[data-key="value"]').fill("[20,9007199254740993]")
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"),392)
                    preview=os.environ.get("CENTRAL_UI_PREVIEW_DIR")
                    if preview:
                        output=Path(preview)/"audit-collection-editor"
                        output.mkdir(parents=True,exist_ok=True)
                        for width,theme in ((390,"light"),(1440,"light"),(390,"dark"),(1440,"dark")):
                            tab.set_viewport_size({"width":width,"height":900})
                            tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme",theme)
                            tab.evaluate("window.scrollTo(0,0)")
                            tab.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                            tab.screenshot(path=str(output/f"editor-{width}-{theme}.png"),animations="disabled",full_page=True)
                    tab.get_by_role("button",name="Evaluate collection").click()
                    results=tab.locator("#audit-rule-results")
                    self.assertTrue(results.is_visible())
                    self.assertIn("VLAN identity",results.inner_text())
                    self.assertIn("Profile text",results.inner_text())
                    self.assertIn("Allowed VLAN",results.inner_text())
                    tab.get_by_text("Edit collection",exact=True).click()
                    self.assertEqual(tab.locator("#audit-rules > details").count(),3)
                    with tab.expect_download() as downloaded:
                        tab.get_by_role("button",name="Export Excel").click()
                    with ZipFile(downloaded.value.path()) as archive:
                        self.assertIsNone(archive.testzip())
                    self.assertEqual(list_collections(d),[])
                    tab.locator("#audit-json-tools > summary").click()
                    tab.get_by_role("button",name="Edit JSON",exact=True).click()
                    raw=tab.locator('textarea[name="collection"]')
                    doc=json.loads(raw.input_value())
                    self.assertEqual(doc["rules"][0]["scope"],"3")
                    self.assertEqual(doc["rules"][0]["identity"],"20")
                    self.assertEqual(doc["rules"][0]["expected"],20)
                    self.assertEqual(doc["rules"][1]["expected"],"Local repeat")
                    self.assertEqual(doc["rules"][2]["expected"],[20,9007199254740993])
                    doc["rules"][0]["field"]="password"
                    bad=json.dumps(doc)
                    raw.fill(bad)
                    with tab.expect_navigation() as rejected:
                        tab.get_by_role("button",name="Save local copy").click()
                    self.assertEqual(rejected.value.status,400)
                    self.assertEqual(raw.input_value(),bad)
                    self.assertIn("No rules were evaluated or saved",tab.get_by_role("alert").first.inner_text())
                    self.assertEqual(list_collections(d),[])
                    doc["rules"][0]["field"]="vlan"
                    raw.fill(json.dumps(doc))
                    tab.get_by_role("button",name="Open structured editor").click()
                    self.assertTrue(tab.locator("#audit-structured").is_visible())
                    self.assertEqual(tab.locator("#audit-rules > details").count(),3)
                    self.assertEqual(capture.read_bytes(),original)
                finally:
                    browser.close()


    def test_multi_rule_rebind_posts_exact_targets_without_modifying_source(self):
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            capture=Path(d)/name
            capture.write_text(json.dumps(fixture()))
            original=capture.read_bytes()
            definition=deepcopy(EXAMPLE)
            definition["rules"]=[{**definition["rules"][0],"name":f"Check {i}"} for i in range(1,5)]
            identity=save_collection(d,definition)
            q={"snapshot":name,"mode":"audit-collections","collection_id":identity}
            with served(Workspace(d)) as address,sync_playwright() as pw:
                browser=audit_browser(pw)
                try:
                    tab=browser.new_page(viewport={"width":1440,"height":900})
                    tab.set_default_timeout(5000)
                    tab.goto(address+"assessment?"+urlencode(q))
                    tab.get_by_text("Reuse in this customer workspace",exact=True).click()
                    form=tab.locator("#audit-rebind-form")
                    self.assertEqual(form.get_attribute("method"),"post")
                    form.locator('[name="rebind_name"]').fill("Mapped review")
                    for i in range(4):
                        form.locator(f'[name="target_persona_{i}"]').select_option("ACCESS_SWITCH")
                        form.locator(f'[name="target_scope_{i}"]').fill("3")
                        form.locator(f'[name="identity_mode_{i}"]').select_option("exact")
                        form.locator(f'[name="target_identity_{i}"]').fill("20")
                    form.locator('[name="rebind_confirmed"]').check()
                    with tab.expect_navigation() as response:
                        form.get_by_role("button",name="Preview rebound collection").click()
                    self.assertEqual(response.value.status,200)
                    self.assertIn("Mapped review",tab.locator("#audit-rule-results").inner_text())
                    guard=lambda:tab.evaluate("()=>{const event=new Event('beforeunload',{cancelable:true});window.dispatchEvent(event);return event.defaultPrevented;}")
                    self.assertTrue(guard())
                    self.assertTrue(tab.get_by_text("Not saved locally",exact=True).is_visible())
                    tab.get_by_text("Edit collection",exact=True).click()
                    tab.locator("#audit-json-tools > summary").click()
                    tab.get_by_role("button",name="Edit JSON",exact=True).click()
                    mapped=json.loads(tab.locator('textarea[name="collection"]').input_value())
                    self.assertEqual(len(mapped["rules"]),4)
                    self.assertTrue(all(rule["scope"]=="3" and rule["identity"]=="20" for rule in mapped["rules"]))
                    self.assertEqual(read_collection(d,identity),definition)
                    self.assertEqual(len(list_collections(d)),1)
                    self.assertEqual(capture.read_bytes(),original)
                finally:
                    browser.close()


    def test_import_confirmation_and_unsaved_draft_guard(self):
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            capture=Path(d)/name
            capture.write_text(json.dumps(fixture()))
            original=capture.read_bytes()
            definition=deepcopy(EXAMPLE)
            definition["rules"][0]["expected"]=9007199254740993
            q={"snapshot":name,"mode":"audit-collections","collection_task":"edit"}
            with served(Workspace(d)) as address,sync_playwright() as pw:
                browser=audit_browser(pw)
                try:
                    tab=browser.new_page(viewport={"width":390,"height":844},accept_downloads=True)
                    tab.set_default_timeout(5000)
                    tab.goto(address+"assessment?"+urlencode(q))
                    guard=lambda:tab.evaluate("()=>{const event=new Event('beforeunload',{cancelable:true});window.dispatchEvent(event);return event.defaultPrevented;}")
                    self.assertFalse(guard())
                    tab.locator("#audit-collection-name").fill("Unsaved work")
                    self.assertTrue(guard())
                    tab.get_by_text("Import or edit JSON",exact=True).click()
                    def import_file():
                        tab.locator("#audit-collection-file").set_input_files({"name":"review.json","mimeType":"application/json","buffer":json.dumps(definition).encode()})
                        tab.locator("#audit-import-confirm").wait_for(state="visible")
                    import_file()
                    self.assertEqual(tab.locator("#audit-collection-name").input_value(),"Unsaved work")
                    tab.get_by_role("button",name="Keep draft").click()
                    self.assertEqual(tab.locator("#audit-collection-name").input_value(),"Unsaved work")
                    self.assertTrue(guard())
                    import_file()
                    tab.get_by_role("button",name="Replace draft").click()
                    raw=tab.locator('textarea[name="collection"]')
                    self.assertEqual(json.loads(raw.input_value()),definition)
                    self.assertTrue(guard())
                    tab.get_by_role("button",name="Open structured editor").click()
                    self.assertTrue(tab.locator("#audit-structured").is_visible())
                    self.assertTrue(guard())
                    self.assertEqual(tab.locator('[data-key="value"]').input_value(),"9007199254740993")
                    with tab.expect_download():
                        tab.get_by_role("button",name="Export Excel").click()
                    self.assertTrue(guard())
                    self.assertEqual(list_collections(d),[])
                    tab.get_by_role("button",name="Evaluate collection").click()
                    tab.locator("#audit-rule-results").wait_for()
                    self.assertTrue(guard())
                    self.assertTrue(tab.get_by_text("Not saved locally",exact=True).is_visible())
                    self.assertEqual(list_collections(d),[])
                    tab.get_by_text("Edit collection",exact=True).click()
                    self.assertEqual(tab.locator('[data-key="value"]').input_value(),"9007199254740993")
                    tab.get_by_role("button",name="Save local copy").click()
                    tab.locator("#audit-rule-results").wait_for()
                    self.assertFalse(guard())
                    self.assertEqual(tab.get_by_text("Not saved locally",exact=True).count(),0)
                    saved=list_collections(d)
                    self.assertEqual(len(saved),1)
                    self.assertEqual(read_collection(d,saved[0]["id"]),definition)
                    self.assertEqual(capture.read_bytes(),original)
                finally:
                    browser.close()

    def test_invalid_audit_history_keeps_current_results_and_allows_correction(self):
        older,current,later,bad=("config-audit-older.json","config-audit-current.json",
                                 "config-audit-later.json","config-audit-unreadable.json")
        with tempfile.TemporaryDirectory() as d:
            raw={}
            for name,date in ((older,"01"),(current,"02"),(later,"03")):
                data=fixture()
                data.update(captured_at=f"2026-01-{date}T00:00:00+00:00",region="https://synthetic.example",
                            inventory=[{"inventory":{"serial":"fixture-audit"}}])
                for scope in data["results"]["ACCESS_SWITCH"]["scopes"]:
                    if scope["kind"]=="device":
                        scope["metadata"]={"serial":scope["id"]}
                raw[name]=json.dumps(data).encode()
            raw[bad]=b"fixture unreadable sentinel, not a valid JSON capture"
            for name,contents in raw.items():
                Path(d,name).write_bytes(contents)
            saved=save_collection(d,deepcopy(EXAMPLE))
            with served(Workspace(d)) as address,sync_playwright() as pw:
                browser=audit_browser(pw)
                tab=browser.new_page(viewport={"width":390,"height":844},accept_downloads=True)
                tab.set_default_timeout(5000)
                blocked=[]
                def local_only(route):
                    req=route.request
                    if req.method=="GET" and urlsplit(req.url).netloc==urlsplit(address).netloc:
                        route.continue_()
                    else:
                        blocked.append(req.method)
                        route.abort()
                tab.route("**/*",local_only)
                try:
                    query={"snapshot":current,"mode":"audit-collections","collection_id":saved}
                    url=address+"assessment?"+urlencode(query)
                    self.assertEqual(tab.goto(url).status,200)
                    current_results=tab.locator("#audit-rule-results")
                    selection=tab.get_by_label("Earlier capture")
                    confirmation=tab.get_by_role("checkbox",name="Same tenant")
                    compare=tab.get_by_role("button",name="Compare audit results")
                    history=tab.locator('[data-filename="private-audit-history.json"]')
                    original=current_results.inner_text()
                    for invalid,reason in ((later,"Choose an earlier, fresh snapshot"),
                                           (bad,"The comparison snapshot could not be opened")):
                        with self.subTest(reference=invalid):
                            self.assertEqual(tab.goto(url).status,200)
                            selection.select_option(invalid)
                            confirmation.check()
                            with tab.expect_navigation() as response:
                                compare.press("Enter")
                            self.assertEqual(response.value.status,400)
                            self.assertEqual(current_results.count(),1,"Current audit was replaced by an error page")
                            self.assertTrue(compare.is_visible())
                            self.assertFalse(confirmation.is_checked())
                            self.assertEqual(selection.input_value(),invalid)
                            self.assertEqual(current_results.inner_text(),original)
                            self.assertIn(reason,tab.get_by_role("alert").inner_text())
                            self.assertNotIn("fixture unreadable sentinel",tab.content())
                            self.assertEqual(history.count(),0)
                    selection.select_option(older)
                    confirmation.check()
                    with tab.expect_navigation() as response:
                        compare.press("Enter")
                    self.assertEqual(response.value.status,200)
                    with tab.expect_download() as downloaded:
                        history.press("Enter")
                    payload=json.loads(Path(downloaded.value.path()).read_text())
                    self.assertEqual((payload["before"],payload["after"]),(older,current))
                    self.assertFalse(payload["safe_to_apply"])
                    self.assertEqual(current_results.inner_text(),original)
                    self.assertFalse(blocked)
                finally:
                    browser.close()
            self.assertEqual({name:Path(d,name).read_bytes() for name in raw},raw)
            self.assertEqual(read_collection(d,saved),EXAMPLE)
