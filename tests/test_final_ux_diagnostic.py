"""Read-only diagnostic audit, not a usability pass/fail test.

Run via existing browser CI. Only generated synthetic captures are used.
Known defects are reported as observations rather than asserted away.
"""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs

from aruba_central.config_app import Workspace
from aruba_central.workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
from test_toolbox_visual_audit import synthetic_bundle, task_surface_metrics
from test_management_workbench_browser import served, sync_playwright

SIZES = ((320, 800, "light"), (320, 800, "dark"), (390, 844, "dark"),
         (768, 700, "light"), (1366, 650, "light"), (1920, 1080, "light"))

# DOM diagnostics are deliberately limited to visible controls and computed
# styles. Accessible-name heuristics are not a screen reader or axe result.
DOM = """() => {
 const main=document.querySelector('main');
 const visible=e=>!!e.getClientRects().length && getComputedStyle(e).visibility!=='hidden' &&
   !e.closest('[hidden],template') && ![...parents(e)].some(p=>p.tagName==='DETAILS'&&!p.open&&!p.querySelector(':scope > summary')?.contains(e));
 function* parents(e){for(let p=e.parentElement;p;p=p.parentElement)yield p;}
 const label=e=>(e.getAttribute('aria-label')|| (e.getAttribute('aria-labelledby')||'').split(/\\s+/).map(id=>document.getElementById(id)?.textContent||'').join(' ').trim() ||
  [...(e.labels||[])].map(l=>l.innerText).join(' ').trim() || (e.matches('button,a,summary')?e.innerText:'') || e.getAttribute('title')||'').trim();
 const desc=e=>({tag:e.tagName,id:e.id||null,name:e.getAttribute('name'),text:(label(e)||e.innerText||'').trim().slice(0,100)});
 const controls=[...main.querySelectorAll('button,a[href],input:not([type=hidden]),select,textarea,summary')].filter(visible);
 const fields=controls.filter(e=>e.matches('input,select,textarea'));
 const names=controls.filter(e=>!label(e));
 const out=[...main.querySelectorAll('*')].filter(e=>visible(e)&&!e.closest('.table-scroll,template,pre')&&e.getBoundingClientRect().right>innerWidth+2);
 const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);
 const dups=[...new Set(ids.filter((id,i)=>ids.indexOf(id)!==i))];
 const headings=[...main.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(visible).map(e=>({level:+e.tagName.slice(1),text:e.innerText.slice(0,100)}));
 const small=controls.filter(e=>{const b=e.getBoundingClientRect();return b.width<24||b.height<24;});
 return {document_width:document.documentElement.scrollWidth,viewport:innerWidth,heading:main.querySelector('h1')?.innerText,
   controls:controls.length,unnamed_heuristic:names.map(desc).slice(0,20),
   small_target_candidates:small.map(desc).slice(0,20),small_target_count:small.length,
   visible_field_count:fields.length,duplicate_ids:dups,heading_sequence:headings,
   overflow_candidates:out.slice(0,10).map(desc),
   form_count:[...main.querySelectorAll('form')].filter(visible).length,
   primary_actions:controls.filter(e=>e.matches('button[type=submit],button:not([type]),.primary')&&!e.disabled).map(desc).slice(0,15),
   max_textarea_width:Math.max(0,...fields.filter(e=>e.tagName==='TEXTAREA').map(e=>e.getBoundingClientRect().width)),
   small_text_candidates:[...main.querySelectorAll('label,small,td,th,p')].filter(e=>visible(e)&&e.innerText.trim()&&parseFloat(getComputedStyle(e).fontSize)<12).length,
   body_font:getComputedStyle(document.body).fontFamily,
   main_width:Math.round(main.getBoundingClientRect().width)};
}"""

def populated(bundle):
    for scope in bundle["results"]["ACCESS_SWITCH"]["scopes"]:
        if scope["kind"] == "device":
            scope["metadata"] = {**(scope.get("metadata") or {}), "serial": "SYNTHETIC-"+scope["id"]}
    records = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
    for sid, label in (("3", "Reference example"), ("4", "Comparison example")):
        next(row for row in records if row["scope"] == sid)["effective_view"]["profiles"]["777"] = {"vlan":777,"name":label}
    for sid, mtu in (("3", 1500), ("4", 9000)):
        row = next(row for row in bundle["results"]["ACCESS_SWITCH"]["modules"]["ethernet-interfaces"]["scope_results"] if row["scope"] == sid)
        row["effective_view"] = {"status":"list_parsed","profiles":{"1/1/1":{"name":"1/1/1","mtu":mtu,"poe":{"enable":True}}}}
    return [
        ("consolidation","advisor",{"finding":"remove_override"}),
        ("assessment","assessment",{}),
        ("comparison","compare",{"persona":"ACCESS_SWITCH","left":"3","right":"4","module":"layer2-vlan"}),
        ("vlan-lifecycle","scopes",{"persona":"ACCESS_SWITCH","mode":"vlan-lifecycle","identity":"1"}),
        ("library-visibility","library",{"module":"layer2-vlan"}),
        ("assignment-matrix","library",{"mode":"assignment-matrix","persona":"ACCESS_SWITCH","module":"layer2-vlan"}),
        ("assignment-preview","assignments",{"mode":"plan","persona":"ACCESS_SWITCH","module":"roles","identity":"employee","scope_ids":"3"}),
        ("device-review","scopes",{"mode":"device","persona":"ACCESS_SWITCH","device":"3"}),
        ("device-investigation","scopes",{"mode":"practical","persona":"ACCESS_SWITCH","scope":"3","module":"layer2-vlan"}),
        ("wireless-profile","scopes",{"mode":"wireless","persona":"CAMPUS_AP","fleet_identity":"Office"}),
        ("coverage-search","coverage",{"coverage_table":"library","coverage_q":"layer2-vlan"}),
        ("nac-policies","nac",{}),
        ("port-profile-review","advanced",{"workflow":"port-designer","persona":"ACCESS_SWITCH","ports":"3:1/1/1\n4:1/1/1","fields":"poe,mtu"}),
        ("port-template-review","advanced",{"workflow":"port-designer","persona":"ACCESS_SWITCH","ports":"3:1/1/1\n4:1/1/1","fields":"mtu","template":json.dumps({"mtu":1500})}),
        ("vlan-identity-review","scopes",{"persona":"ACCESS_SWITCH","mode":"vlan-lifecycle","identity":"20","expected_name":"Office"}),
    ]


@unittest.skipUnless(sync_playwright, "Browser test dependency unavailable")
class FinalUXDiagnostic(unittest.TestCase):
    def test_synthetic_diagnostics(self):
        preview = os.environ.get("CENTRAL_UI_PREVIEW_DIR")
        if not preview:
            self.skipTest("Diagnostic artifact directory not set")
        output = Path(preview)/"final-ux-audit"
        output.mkdir(parents=True,exist_ok=True)
        result = {"viewports": [], "snapshot_switch": [], "interaction": {}, "errors": [], "external_requests":[]}
        name, other = "config-audit-example.json", "config-audit-second.json"
        with tempfile.TemporaryDirectory() as directory:
            default_bundle = synthetic_bundle()
            entries = [(label, "report" if route=="find" else route, params)
                       for _,group in NAVIGATION for route,label,_,_,_,params in group]
            entries += [(label,route,params) for route,label,_,_,_,params in (*WORKBENCHES,*QUICK_WORKBENCHES)]
            populated_bundle = synthetic_bundle()
            scenarios = populated(populated_bundle)
            capture = Path(directory)/name
            capture.write_text(json.dumps(default_bundle))
            (Path(directory)/other).write_text(json.dumps(default_bundle))
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                tab = browser.new_page(viewport={"width":1440,"height":900})
                tab.set_default_timeout(2500)
                host = urlsplit(address).netloc
                def guard(route):
                    if urlsplit(route.request.url).netloc != host:
                        result["external_requests"].append(urlsplit(route.request.url).netloc)
                        route.abort()
                    else:
                        route.continue_()
                tab.route("**/*",guard)
                tab.on("pageerror",lambda e:result["errors"].append(str(e)))
                def go(route, params):
                    return tab.goto(address+route+"?"+urlencode({"snapshot":name,**params}),wait_until="domcontentloaded")
                def attempt(key,fn):
                    try:
                        result["interaction"][key] = fn()
                    except Exception as exc:
                        result["interaction"][key] = {"probe_error":type(exc).__name__,"detail":str(exc)[:300]}
                def inspect_viewports(group, rows):
                    for label,route,params in rows:
                        rec={"group":group,"label":label,"route":route,"params":params,"viewports":[]}
                        result["viewports"].append(rec)
                        try:
                            tab.set_viewport_size({"width":1440,"height":900})
                            rec["status"]=go(route,params).status
                            if rec["status"]!=200:continue
                            if label=="nac-policies":
                                tab.get_by_role("navigation",name="NAC worklists").get_by_role("link",name="Authorization policies").click()
                            for width,height,theme in SIZES:
                                tab.set_viewport_size({"width":width,"height":height})
                                tab.evaluate("(t)=>{document.documentElement.dataset.theme=t;window.scrollTo(0,0)}",theme)
                                rec["viewports"].append({"width":width,"height":height,"theme":theme,
                                    "dom":tab.evaluate(DOM),"surface":task_surface_metrics(tab)})
                                if label in ("Overview","Consolidation","Policy flow analyzer","Configuration topology","assessment","assignment-matrix","port-profile-review") and (width,theme) in ((320,"dark"),(1920,"light")):
                                    slug="".join(c.lower() if c.isalnum() else "-" for c in label)
                                    tab.screenshot(path=str(output/f"{group}-{slug}-{width}-{theme}.png"),animations="disabled")
                        except Exception as exc:
                            rec["probe_error"]=str(exc)[:300]
                try:
                    inspect_viewports("default",entries)
                    for label,route,params in entries:
                        if not any(k in params for k in ("mode","workflow")):continue
                        rec={"label":label,"expected":{k:v for k,v in params.items() if k in ("mode","workflow")}}
                        result["snapshot_switch"].append(rec)
                        try:
                            go(route,params)
                            picker=tab.locator(".snapshot-picker select[name=snapshot]").first
                            if not picker.count():
                                rec["outcome"]="no picker";continue
                            rec["before"]=tab.locator("main h1").inner_text()
                            with tab.expect_navigation(wait_until="domcontentloaded",timeout=3000):
                                picker.select_option(other)
                            qs=parse_qs(urlsplit(tab.url).query)
                            rec["after"]=tab.locator("main h1").inner_text()
                            rec["actual"]={k:qs.get(k,[None])[0] for k in rec["expected"]}
                            rec["retained"]=rec["expected"]==rec["actual"]
                        except Exception as exc:
                            rec["probe_error"]=str(exc)[:200]
                    def palette():
                        go("",{})
                        tab.keyboard.press("Control+k")
                        tab.locator("#command-query").fill("routing")
                        tab.keyboard.press("ArrowDown")
                        state=tab.evaluate("""() => ({focus:document.activeElement?.id,
                            visual_selection:document.querySelector('.command-result.selected')?.innerText,
                            active_descendant:document.activeElement?.getAttribute('aria-activedescendant'),
                            announced_selected:document.querySelector('.command-result.selected')?.getAttribute('aria-selected'),
                            results_live:document.querySelector('#command-results')?.getAttribute('aria-live')})""")
                        tab.keyboard.press("Escape")
                        state["closed"]=not tab.locator("#workspace-palette").is_visible()
                        return state
                    attempt("quick_navigation_keyboard",palette)
                    def no_results():
                        go("report",{"mode":"entities","q":"zzzz-absent-synthetic-object"})
                        return {"heading":tab.locator("main h1").inner_text(),"text":tab.locator("main").inner_text()[:900]}
                    attempt("no_results",no_results)
                    def invalid_flow():
                        response=go("advanced",{"workflow":"flow","persona":"Library","identity":"employee","source_role":"employee","destination_role":"other","source_port":"bad","destination_port":"443","operation":"review"})
                        return {"status":response.status,"text":tab.locator("body").inner_text()[:900],"has_form":tab.locator("main form").count()>0}
                    attempt("invalid_flow_input",invalid_flow)
                    def corrupt():
                        bad=Path(directory)/"config-audit-invalid.json"
                        bad.write_text("{invalid")
                        try:
                            response=tab.goto(address+"?"+urlencode({"snapshot":bad.name}),wait_until="domcontentloaded")
                            return {"status":response.status,"text":tab.locator("body").inner_text()[:900]}
                        finally:
                            bad.unlink()
                    attempt("corrupt_snapshot",corrupt)
                    # Replace only the synthetic file, and instantiate fresh workspace to avoid cache reuse.
                    capture.write_text(json.dumps(populated_bundle))
                finally:
                    browser.close()
                    (output/"diagnostics.json").write_text(json.dumps(result,indent=2))
            with served(Workspace(directory)) as address,sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),args=["--no-sandbox"])
                tab=browser.new_page(viewport={"width":1440,"height":900})
                tab.set_default_timeout(2500)
                host=urlsplit(address).netloc
                tab.route("**/*",guard)
                tab.on("pageerror",lambda e:result["errors"].append(str(e)))
                try:
                    inspect_viewports("populated",scenarios)
                    def inspector_failure():
                        go("advisor",{"finding":"remove_override"})
                        btn=tab.locator("main [data-inspect-url]").first
                        if not btn.count():
                            return {"outcome":"no lazy inspector in fixture"}
                        path=btn.get_attribute("data-inspect-url")
                        from urllib.parse import urljoin
                        endpoint=urljoin(tab.url,path)
                        tab.route(endpoint,lambda route:route.fulfill(status=503,body="synthetic failure"))
                        btn.click()
                        alert=tab.locator("#workspace-inspector [role=alert]")
                        alert.wait_for(state="visible",timeout=2500)
                        message=alert.inner_text()
                        tab.keyboard.press("Escape")
                        return {"message":message,"closed":not tab.locator("#workspace-inspector").is_visible(),
                                "focus_restored":btn.evaluate("(e)=>document.activeElement===e")}
                    attempt("inspector_failure",inspector_failure)
                finally:
                    browser.close()
                    (output/"diagnostics.json").write_text(json.dumps(result,indent=2))
            self.assertEqual(len(result["viewports"]),73)
