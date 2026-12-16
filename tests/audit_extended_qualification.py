"""Extended baseline audit, run by the draft-only audit workflow.
Reports diagnostic outcomes, including failures; does not change application behavior.
Synthetic data, loopback only. No raw session URLs, credentials, or tenant data in artifacts.
"""
import json
import os
import statistics
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from playwright.sync_api import sync_playwright
from aruba_central.config_app import Workspace
from aruba_central.workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
from test_toolbox_visual_audit import synthetic_bundle, task_surface_metrics
from test_management_workbench_browser import served
from test_final_ux_diagnostic import populated, DOM

ENGINE = os.environ.get("AUDIT_ENGINE", "chromium")
OUTPUT = Path(os.environ["AUDIT_OUTPUT"])
AXE = Path(os.environ["AUDIT_AXE"]).read_text(encoding="utf-8")
OUTPUT.mkdir(parents=True, exist_ok=True)
NAME = "config-audit-example.json"
OTHER = "config-audit-second.json"
R = {"engine":ENGINE, "routes":[], "journeys":{}, "conditions":{}, "performance":{},
     "errors":[], "external_requests":0}

def redact(exc):
    import re
    return re.sub(r"https?://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/", "[local]/", str(exc))[:500]

def attempt(key, fn, section="journeys"):
    try:
        R[section][key] = fn()
    except Exception as exc:
        R[section][key] = {"probe_error":type(exc).__name__,"detail":redact(exc)}

def make_entries():
    return [(label,"report" if route=="find" else route,params)
            for _,group in NAVIGATION for route,label,_,_,_,params in group] + [
            (label,route,params) for route,label,_,_,_,params in (*WORKBENCHES,*QUICK_WORKBENCHES)]

def run():
    bundle = synthetic_bundle()
    enhanced = synthetic_bundle()
    scenarios = populated(enhanced)
    with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
        directory=Path(d)
        (directory/NAME).write_text(json.dumps(bundle))
        (directory/OTHER).write_text(json.dumps(bundle))
        (directory/"config-audit-populated.json").write_text(json.dumps(enhanced))
        large = synthetic_bundle()
        entry=large["results"]["ACCESS_SWITCH"]
        for i in range(100,166):
            entry["scopes"].append({"id":str(i),"kind":"device",
                "name":"Repeated name" if i in (100,101) else f"Synthetic switch {i} - long descriptive identifier for network engineering review",
                "metadata":{"deviceGroupId":60}})
        large["library"]["modules"]["roles"]["profiles"].update(
            {f"synthetic-role-{i:02d}":{"name":f"synthetic-role-{i:02d}"} for i in range(48)})
        large_name="config-audit-large.json"
        (directory/large_name).write_text(json.dumps(large))
        with served(Workspace(d)) as address:
            browser=getattr(pw,ENGINE).launch()
            ctx=browser.new_context(viewport={"width":1440,"height":900},accept_downloads=True)
            host=urlsplit(address).netloc
            def guard(route):
                if urlsplit(route.request.url).netloc!=host:
                    R["external_requests"]+=1
                    route.abort()
                else:route.continue_()
            ctx.route("**/*",guard)
            tab=ctx.new_page()
            tab.set_default_timeout(3000)
            tab.on("pageerror",lambda e:R["errors"].append(redact(e)))
            def go(route="",params=None,snapshot=NAME):
                q={"snapshot":snapshot,**(params or {})}
                return tab.goto(address+route+"?"+urlencode(q),wait_until="domcontentloaded")
            def axe():
                # evaluate() rather than external script tag: do not weaken CSP.
                tab.evaluate(AXE)
                a=tab.evaluate("""async () => {
                  const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}});
                  return {violations:r.violations.map(v=>({id:v.id,impact:v.impact,count:v.nodes.length,
                    targets:v.nodes.slice(0,6).map(n=>n.target)})),
                    incomplete:r.incomplete.map(v=>({id:v.id,count:v.nodes.length})),
                    pass_rules:r.passes.length};
                }""")
                return a
            def audit_routes(group, rows, snap):
                for label,route,params in rows:
                    rec={"group":group,"label":label,"views":[]}
                    R["routes"].append(rec)
                    try:
                        tab.set_viewport_size({"width":1440,"height":900})
                        rec["status"]=go(route,params,snap).status
                        if rec["status"]!=200:continue
                        if label=="nac-policies":
                            tab.get_by_role("navigation",name="NAC worklists").get_by_role("link",name="Authorization policies").click()
                        for w,h,theme in ((1440,900,"light"),(390,844,"dark")):
                            tab.set_viewport_size({"width":w,"height":h})
                            tab.evaluate("(t)=>{document.documentElement.dataset.theme=t;window.scrollTo(0,0)}",theme)
                            v={"width":w,"theme":theme,"dom":tab.evaluate(DOM),"surface":task_surface_metrics(tab)}
                            rec["views"].append(v)
                            if ENGINE=="chromium":
                                v["axe"]=axe()
                            if label in ("Overview","Consolidation","Policy flow analyzer","assignment-matrix","assessment") and w==390:
                                slug="".join(c.lower() if c.isalnum() else "-" for c in label)
                                tab.screenshot(path=str(OUTPUT/f"{group}-{slug}-{w}-{theme}.png"),animations="disabled")
                    except Exception as exc:rec["probe_error"]=redact(exc)
            audit_routes("default",make_entries(),NAME)
            audit_routes("populated",scenarios,"config-audit-populated.json")
            tab.set_viewport_size({"width":1440,"height":900})
            def keyboard():
                go()
                tab.keyboard.press("Control+k")
                tab.keyboard.type("routing")
                tab.keyboard.press("ArrowDown")
                state=tab.evaluate("""() => ({focus:document.activeElement?.id,
                  active_descendant:document.activeElement?.getAttribute('aria-activedescendant'),
                  selected:document.querySelector('.command-result.selected')?.innerText,
                  selected_aria:document.querySelector('.command-result.selected')?.getAttribute('aria-selected')})""")
                tab.keyboard.press("Escape")
                state["closed"]=not tab.locator("#workspace-palette").is_visible()
                state["focus_restored"]=tab.locator("#workspace-command").evaluate("(e)=>e===document.activeElement")
                # Actual tab sequence, no programmatic focus changes.
                go("scopes",{"persona":"ACCESS_SWITCH","kind":"device"})
                steps=[]
                for _ in range(70):
                    tab.keyboard.press("Tab")
                    s=tab.evaluate("""() => {const e=document.activeElement,r=e.getBoundingClientRect();
                      const h=document.querySelector('.topbar')?.getBoundingClientRect().bottom||0;
                      return {tag:e.tagName,id:e.id||null,name:e.getAttribute('aria-label')||e.innerText?.trim().slice(0,90)||e.getAttribute('name'),
                        in_main:!!e.closest('main'),covered_by_header:!!e.closest('main')&&r.top<h&&r.bottom>0,
                        offscreen:r.bottom<=0||r.top>=innerHeight,outline:getComputedStyle(e).outlineStyle};}""")
                    steps.append(s)
                state["tab_sequence"]=steps
                return state
            attempt("keyboard_palette_and_inventory",keyboard)
            def drawer():
                tab.set_viewport_size({"width":390,"height":844})
                go()
                menu=tab.locator("#workspace-menu")
                menu.click()
                state={"opened":tab.locator("#workspace-sidebar").is_visible(),"inert":tab.locator(".app-body").evaluate("(e)=>e.inert")}
                tab.keyboard.press("Escape")
                state["closed"]=not tab.locator("#workspace-sidebar").is_visible()
                state["focus_restored"]=menu.evaluate("(e)=>e===document.activeElement")
                tab.set_viewport_size({"width":1440,"height":900})
                return state
            attempt("mobile_navigation",drawer)
            def inventory():
                go("scopes",{"persona":"ACCESS_SWITCH","kind":"device"},large_name)
                grid=tab.locator("[data-paginated]").first
                before=grid.locator("tbody tr").count()
                search=grid.locator("[data-table-search]")
                t=time.perf_counter();search.fill("Synthetic switch 165")
                matching=grid.locator("tbody tr:visible").count()
                ms=(time.perf_counter()-t)*1000
                grid.get_by_role("button",name="Clear table search").click()
                visible=grid.locator("tbody tr:visible").count()
                # Filter, export and return are actual browser operations.
                search.fill("Synthetic switch 165")
                export=grid.locator("[data-export-csv]")
                result={"total":before,"matches":matching,"clear_visible":visible,"filter_ms":round(ms,2)}
                if export.count() and export.is_enabled():
                    with tab.expect_download() as info:export.click()
                    download=info.value
                    result["csv_filename"]=download.suggested_filename
                    result["csv_rows"]=len(Path(download.path()).read_text(encoding="utf-8-sig").splitlines())-1
                tab.reload(wait_until="domcontentloaded")
                result["search_after_reload"]=tab.locator("[data-paginated]").first.locator("[data-table-search]").input_value()
                return result
            attempt("large_inventory_filter_export_reload",inventory)
            def assignment():
                go("assignments",{"mode":"batch","persona":"ACCESS_SWITCH"},large_name)
                profiles=tab.get_by_role("group",name="Library profiles",exact=True)
                targets=tab.get_by_role("group",name="Common destinations",exact=True)
                profiles.locator("[data-choice-search]").fill("synthetic-role")
                for i in range(12):
                    profiles.get_by_role("checkbox",name=f"roles / synthetic-role-{i:02d}",exact=True).check()
                result={"limit":tab.locator("#batch-selection-count").inner_text(),
                    "thirteenth_disabled":profiles.get_by_role("checkbox",name="roles / synthetic-role-12",exact=True).is_disabled()}
                targets.locator("[data-choice-search]").fill("Repeated name")
                result["duplicate_matches"]=targets.locator("[data-choice-row]:visible").count()
                targets.get_by_role("checkbox",name="Select Repeated name (100)",exact=True).check()
                targets.locator("[data-choice-search]").fill("165")
                targets.locator('[data-batch-target="165"]').check()
                result["selected_destinations"]=sorted(tab.locator("#batch-targets").input_value().split(","))
                btn=tab.get_by_role("button",name="Review selected profiles and scopes",exact=True)
                result["review_enabled"]=btn.is_enabled()
                with tab.expect_navigation(wait_until="domcontentloaded"):btn.click()
                result["submitted_result"]=tab.locator("[data-placement-results]").count()>0
                return result
            attempt("assignment_selection_review",assignment)
            def report():
                go("assessment",{"mode":"customer-report"})
                r={"heading":tab.locator("main h1").inner_text()}
                tab.emulate_media(media="print")
                r["print_width"]=tab.evaluate("document.documentElement.scrollWidth")
                if ENGINE=="chromium":
                    pdf=tab.pdf(format="A4",print_background=True)
                    r["pdf_bytes"]=len(pdf)
                    r["pdf_header"]=pdf.startswith(b"%PDF")
                    (OUTPUT/"synthetic-customer-report.pdf").write_bytes(pdf)
                tab.emulate_media(media="screen")
                return r
            attempt("customer_print",report)
            def invalid_flow():
                response=go("advanced",{"workflow":"flow","persona":"Library","identity":"employee","source_role":"employee","destination_role":"other","source_port":"bad","destination_port":"443","operation":"review"})
                return {"http":response.status,"form_preserved":tab.locator("main form").count()>0,"message":tab.locator("body").inner_text()[-400:]}
            attempt("invalid_flow_recovery",invalid_flow)
            def failure():
                go("advisor",{"finding":"remove_override"},"config-audit-populated.json")
                btn=tab.locator("main [data-inspect-url]").first
                if not btn.count():return {"not_applicable":"fixture has no lazy inspector"}
                from urllib.parse import urljoin
                endpoint=urljoin(tab.url,btn.get_attribute("data-inspect-url"))
                tab.route(endpoint,lambda route:route.fulfill(status=503,body="synthetic failure"))
                try:
                    btn.click()
                    alert=tab.locator("#workspace-inspector [role=alert]")
                    alert.wait_for(state="visible")
                    result={"alert":alert.inner_text()}
                    if ENGINE=="chromium":result["axe"]=axe()
                    tab.keyboard.press("Escape")
                    result["focus_restored"]=btn.evaluate("(e)=>e===document.activeElement")
                    return result
                finally:tab.unroute(endpoint)
            attempt("failed_inspector",failure)
            def state_check(name,kwargs):
                go("scopes",{"persona":"ACCESS_SWITCH","kind":"device"},large_name)
                tab.emulate_media(**kwargs)
                try:
                    return {"width":tab.evaluate("document.documentElement.scrollWidth"),
                            "forced_colors":tab.evaluate("matchMedia('(forced-colors: active)').matches"),
                            "reduced_motion":tab.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches"),
                            "surface":task_surface_metrics(tab),"axe":axe() if ENGINE=="chromium" else None}
                finally:tab.emulate_media(forced_colors="none",reduced_motion="no-preference")
            attempt("forced_colors",lambda:state_check("forced_colors",{"forced_colors":"active"}),"conditions")
            attempt("reduced_motion",lambda:state_check("reduced_motion",{"reduced_motion":"reduce"}),"conditions")
            def zoom():
                # CSS pixel viewport equivalence to 200% zoom, not actual browser zoom.
                tab.set_viewport_size({"width":720,"height":450})
                go("scopes",{"persona":"ACCESS_SWITCH","kind":"device"},large_name)
                result=task_surface_metrics(tab)
                tab.set_viewport_size({"width":1440,"height":900})
                return result
            attempt("200_percent_equivalent_reflow",zoom,"conditions")
            # Repeat identical fixture/route navigation, wait for load and 2 rAF.
            for label,route,params,snap in [
                ("overview","",{},NAME),("inventory","scopes",{"persona":"ACCESS_SWITCH","kind":"device"},large_name),
                ("consolidation","advisor",{},NAME),("coverage","coverage",{},NAME),
                ("assessment","assessment",{},NAME),("comparison","compare",{"persona":"ACCESS_SWITCH","left":"3","right":"4","module":"layer2-vlan"},"config-audit-populated.json")]:
                try:
                    samples=[]
                    for _ in range(4):
                        t=time.perf_counter()
                        response=go(route,params,snap)
                        tab.wait_for_load_state("load")
                        tab.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                        samples.append({"ms":round((time.perf_counter()-t)*1000,2),"http":response.status,
                            "nodes":tab.evaluate("document.getElementsByTagName('*').length"),
                            "html_bytes":len(response.body())})
                    R["performance"][label]={"samples":samples,"warm_median_ms":round(statistics.median(x["ms"] for x in samples[1:]),2)}
                except Exception as exc:R["performance"][label]={"probe_error":redact(exc)}
            ctx.close()
            browser.close()
        # First-run state with no captures: no live calls; only inspect initial form.
        with tempfile.TemporaryDirectory() as empty,served(Workspace(empty)) as address:
            browser=getattr(pw,ENGINE).launch()
            tab=browser.new_page(viewport={"width":1440,"height":900})
            host=urlsplit(address).netloc
            tab.route("**/*",guard)
            try:
                response=tab.goto(address,wait_until="domcontentloaded")
                R["conditions"]["first_run"]={"http":response.status,"heading":tab.locator("main h1").inner_text(),"form_count":tab.locator("main form").count(),
                    "credential_inputs":tab.locator("input[type=password]").count(),"main_text":tab.locator("main").inner_text()[:2000],
                    "axe":axe() if ENGINE=="chromium" else None}
                tab.screenshot(path=str(OUTPUT/"first-run.png"))
            finally:browser.close()

try:
    run()
finally:
    (OUTPUT/"audit.json").write_text(json.dumps(R,indent=2),encoding="utf-8")
