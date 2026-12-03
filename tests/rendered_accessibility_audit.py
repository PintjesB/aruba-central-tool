"""Rendered WCAG A/AA rule audit. Synthetic fixtures only; no tenant access."""
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from aruba_central.config_app import Workspace
from aruba_central.workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
from test_toolbox_visual_audit import audit_browser, populated_states, task_surface_metrics, historical_states
from test_management_workbench_browser import served, sync_playwright


def textarea_contrast_evidence(locator):
    """Measure native editor text independently; never override axe violations.

    Require opaque solid colors, an unobscured sampled editor interior, and
    no ancestor compositing effects. Keep unsupported cases inconclusive.
    """
    return locator.evaluate("""el=>{
        const result={method:'native-textarea-computed-contrast',status:'unresolved'};
        if(el.tagName!=='TEXTAREA')return result;
        const s=getComputedStyle(el), r=el.getBoundingClientRect();
        const rgb=value=>{
            const m=value.match(/^rgb\\(\\s*(\\d+(?:\\.\\d+)?)\\s*,\\s*(\\d+(?:\\.\\d+)?)\\s*,\\s*(\\d+(?:\\.\\d+)?)\\s*\\)$/);
            return m?m.slice(1).map(Number):null;
        };
        const fg=rgb(s.color), bg=rgb(s.backgroundColor);
        result.foreground=s.color;result.background=s.backgroundColor;
        if(!fg||!bg||s.backgroundImage!=='none'||s.visibility!=='visible'||
           (s.webkitTextFillColor&&s.webkitTextFillColor!==s.color)){
            result.reason='Unsupported editor paint';return result;
        }
        for(let p=el;p;p=p.parentElement){
            const c=getComputedStyle(p);
            if(Number(c.opacity)!==1||c.filter!=='none'||c.mixBlendMode!=='normal'||
               (c.backdropFilter&&c.backdropFilter!=='none')){
                result.reason='Composited editor';return result;
            }
        }
        if(r.width<12||r.height<12||r.left<0||r.top<0||
           r.right>innerWidth||r.bottom>innerHeight){
            result.reason='Editor not fully in viewport';return result;
        }
        for(const x of [.15,.5,.85])for(const y of [.15,.5,.85]){
            if(document.elementFromPoint(r.left+r.width*x,r.top+r.height*y)!==el){
                result.reason='Editor interior obscured';return result;
            }
        }
        const luminance=channels=>channels.map(n=>{
            const v=n/255;
            return v<=.04045?v/12.92:Math.pow((v+.055)/1.055,2.4);
        }).reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
        const ratio=(a,b)=>{
            const x=luminance(a),y=luminance(b);
            return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);
        };
        result.text_ratio=ratio(fg,bg);
        result.threshold=4.5;
        let minimum=result.text_ratio;
        if(el.placeholder){
            const p=getComputedStyle(el,'::placeholder'), color=rgb(p.color);
            if(!color||Number(p.opacity)!==1||
               (p.webkitTextFillColor&&p.webkitTextFillColor!==p.color)){
                result.reason='Unsupported placeholder paint';return result;
            }
            result.placeholder_ratio=ratio(color,bg);
            minimum=Math.min(minimum,result.placeholder_ratio);
        }
        result.status=minimum>=result.threshold?'passed':'violation';
        return result;
    }""")


def review_incomplete_contrast(tab, report):
    """Retry exact inconclusive contrast targets in view, without changing styles.

    Keep the original result. A missing, ambiguous or still-incomplete target
    is not a pass. A newly exposed violation remains a regression.
    """
    reviews=[]
    for rule in report["incomplete"]:
        if rule["id"]!="color-contrast":
            continue
        for node in rule["nodes"]:
            target=node["target"]
            review={"target":target,"status":"unresolved","violations":[]}
            reviews.append(review)
            if len(target)!=1 or not isinstance(target[0],str):
                review["reason"]="Unsupported compound target"
                continue
            locator=tab.locator(target[0])
            if locator.count()!=1:
                review["reason"]="Target not unique"
                continue
            # Preserve the initial page and nested-picker scroll positions.
            positions=locator.evaluate("""el=>{
                const ancestors=[];
                for(let p=el.parentElement;p;p=p.parentElement)
                    ancestors.push([p.scrollLeft,p.scrollTop]);
                return {ancestors,window:[window.scrollX,window.scrollY]};
            }""")
            try:
                locator.evaluate("el=>el.scrollIntoView({block:'center',inline:'center',behavior:'instant'})")
                tab.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                retry=tab.evaluate("""async()=>await axe.run(document,{
                    runOnly:{type:'rule',values:['color-contrast']},
                    resultTypes:['violations','incomplete','passes','inapplicable']
                })""")
                review["violations"]=[{"target":n["target"],"failure":n.get("failureSummary","")}
                                      for v in retry["violations"] for n in v["nodes"]]
                for category,status in (("violations","violation"),("incomplete","unresolved"),("passes","passed")):
                    matches=[n for v in retry[category] for n in v["nodes"] if n["target"]==target]
                    if matches:
                        review["status"]=status
                        review["reason"]=matches[0].get("failureSummary","")
                        break
                else:
                    review["reason"]="Exact target not reported after scrolling"
                if review["status"]=="unresolved":
                    evidence=textarea_contrast_evidence(locator)
                    if locator.evaluate("el=>el.tagName==='TEXTAREA'"):
                        review["independent_contrast"]=evidence
                        if evidence["status"]=="violation":
                            review["violations"].append({"target":target,"failure":"Native editor contrast below 4.5:1"})
                            review["status"]="violation"
                        # Keep axe's unresolved status; report independent passes separately.
            finally:
                locator.evaluate("""(el,positions)=>{
                    let i=0;
                    for(let p=el.parentElement;p;p=p.parentElement){
                        const pos=positions.ancestors[i++];
                        if(pos){p.scrollLeft=pos[0];p.scrollTop=pos[1];}
                    }
                    window.scrollTo(...positions.window);
                }""",positions)
                tab.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
    return reviews


def main():
    axe=Path(os.environ["CENTRAL_AXE_SCRIPT"]).resolve(strict=True)
    output=Path(os.environ["CENTRAL_AXE_REPORT"])
    output.parent.mkdir(parents=True,exist_ok=True)
    bundle,scenarios=populated_states()
    entries=[("default",label,"report" if route=="find" else route,params,"") for route,label,_,_,_,params in
             [entry for _,group in NAVIGATION for entry in group]+list(WORKBENCHES)+list(QUICK_WORKBENCHES)]
    entries.extend(("populated",slug,route,params,selector) for slug,route,params,selector in scenarios)
    viewports=((1440,900,"light"),(1440,900,"dark"),(390,844,"light"),(390,844,"dark"))
    results=[]
    errors=[]
    with tempfile.TemporaryDirectory() as directory:
        name="config-audit-example.json"
        capture=Path(directory)/name
        capture.write_text(json.dumps(bundle))
        original=capture.read_bytes()
        history_dir=Path(directory)/"historical"
        history_name,history_scenarios=historical_states(history_dir)
        history_captures={path:path.read_bytes() for path in history_dir.glob("config-audit-*.json")}
        entries.extend(("historical",slug,route,params,selector) for slug,route,params,selector in history_scenarios)
        with served(Workspace(directory)) as address,served(Workspace(history_dir)) as history_address,sync_playwright() as pw:
            browser=audit_browser(pw)
            try:
                tab=browser.new_page(viewport={"width":1440,"height":900})
                for group,label,route,params,selector in entries:
                    try:
                        target_address,target_name=(history_address,history_name) if group=="historical" else (address,name)
                        response=tab.goto(target_address+route+"?"+urlencode({"snapshot":target_name,**params}))
                        if response.status!=200:raise RuntimeError("HTTP "+str(response.status))
                        if label=="nac-policies":
                            tab.get_by_role("navigation",name="NAC worklists").get_by_role("link",name="Authorization policies").click()
                        if selector:tab.locator(selector).first.wait_for(state="visible")
                        tab.add_script_tag(path=str(axe))
                        for width,height,theme in viewports:
                            tab.set_viewport_size({"width":width,"height":height})
                            tab.evaluate("(theme)=>document.documentElement.dataset.theme=theme",theme)
                            tab.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                            report=tab.evaluate("""async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']},resultTypes:['violations','incomplete','passes','inapplicable']})""")
                            if not report["passes"]:raise RuntimeError("No rules executed")
                            if group=="historical" or label in ("device-investigation-result","group-members","group-change-review","project-create","project-import","prior-opportunity","saved-standards","policy-flow-result","role-acl-result","port-selected"):
                                screenshots=output.parent/"screenshots"
                                screenshots.mkdir(exist_ok=True)
                                tab.screenshot(path=str(screenshots/f"{label}-{width}-{theme}.png"),animations="disabled")
                            if tab.evaluate("document.documentElement.scrollWidth")>width+2:
                                raise RuntimeError("Page overflow at "+str(width)+" px")
                            if width==390 and (group=="historical" or label in ("device-investigation-result","group-members","group-change-review","project-create","project-import","prior-opportunity","saved-standards","policy-flow-result","role-acl-result","port-selected")):
                                surface=task_surface_metrics(tab)
                                defects=set(surface["review_flags"]) & {"horizontal_scroll_required","sticky_action_clips_columns","first_result_below_fold"}
                                if defects:raise RuntimeError("Mobile layout defects: "+json.dumps({"flags":sorted(defects),"worklists":surface["worklists"]}))
                            def compact(items):
                                return [{"id":v["id"],"impact":v["impact"],"description":v["description"],"nodes":[{"target":n["target"],"failure":n.get("failureSummary",""),"html":n["html"][:600]} for n in v["nodes"]]} for v in items]
                            contrast_reviews=review_incomplete_contrast(tab,report)
                            results.append({"group":group,"state":label,"width":width,"theme":theme,
                                            "contrast_reviews":contrast_reviews,
                                            "passed_rules":len(report["passes"]),"violations":compact(report["violations"]),
                                            "incomplete":compact(report["incomplete"])})
                    except Exception as exc:
                        errors.append({"group":group,"state":label,"error":str(exc)[:1000]})
            finally:
                browser.close()
        if capture.read_bytes()!=original:raise RuntimeError("Synthetic capture changed")
        if any(path.read_bytes()!=original for path,original in history_captures.items()):
            raise RuntimeError("Historical synthetic capture changed")
    expected=len(entries)*len(viewports)
    summary={"expected_checks":expected,"completed_checks":len(results),
             "violating_checks":sum(bool(r["violations"]) for r in results),
             "rules_with_violations":sorted({v["id"] for r in results for v in r["violations"]}),
             "incomplete_checks":sum(bool(r["incomplete"]) for r in results),
             "incomplete_rules":sorted({v["id"] for r in results for v in r["incomplete"]}),
             "contrast_targets_rechecked":sum(len(r["contrast_reviews"]) for r in results),
             "contrast_targets_passed_on_recheck":sum(v["status"]=="passed" for r in results for v in r["contrast_reviews"]),
             "contrast_targets_unresolved_on_recheck":sum(v["status"]=="unresolved" for r in results for v in r["contrast_reviews"]),
             "native_textarea_targets_passed":sum(v.get("independent_contrast",{}).get("status")=="passed" for r in results for v in r["contrast_reviews"]),
             "contrast_targets_without_pass_evidence":sum(v["status"]=="unresolved" and v.get("independent_contrast",{}).get("status")!="passed" for r in results for v in r["contrast_reviews"]),
             "contrast_recheck_violating_checks":sum(any(v["violations"] for v in r["contrast_reviews"]) for r in results),
             "errors":errors,"results":results}
    output.write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in summary.items() if k!="results"},indent=2))
    if errors or len(results)!=expected or summary["violating_checks"] or summary["contrast_recheck_violating_checks"]:raise SystemExit(1)


if __name__=="__main__":
    main()
