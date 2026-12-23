"""Bounded, navigable Library assignment/visibility matrix."""
from .assignment_matrix import assignment_matrix
from .workspace_views import load,url,scope_filter_form
from .workspace_ui import e,page,intro,metrics,table,tr,pretty,module_label

CSS="""
@media screen and (max-width:760px){
 .assignment-matrix .matrix-cell{min-width:0;overflow-wrap:anywhere}
 main .data-grid[data-mobile-records] > .table-scroll > .assignment-matrix > tbody > tr > td:first-child{position:static;background:transparent}
}
.matrix-window-actions{margin-top:12px}

.assignment-matrix td{min-width:110px;vertical-align:top}
.assignment-matrix td:first-child{position:sticky;left:0;background:var(--surface);z-index:1}
.matrix-cell{display:block;border-radius:var(--radius-control);padding:6px;background:var(--bg);color:var(--text)}
.matrix-cell[data-state=matching_body]{background:var(--green-bg);color:var(--green)}
.matrix-cell[data-state=different_body],.matrix-cell[data-state=individual_evidence_conflict]{background:var(--warn-bg);color:var(--warn)}
.matrix-cell small{display:block;color:inherit}
"""
def assignment_matrix_view(workspace,query):
    loaded,empty=load(workspace,query,"Library","library",presets=False)
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Library profiles by device","Compare exact Library bodies with captured device visibility. Assignment observations and matching bodies are independent evidence.",picker)
    personas=sorted(bundle["results"])
    modules=sorted((bundle.get("library") or {}).get("modules",{}))
    if not personas or not modules:return page("Library",body+"<section>No captured Library profiles or device functions.</section>",workspace.nav(name))
    persona=query.get("persona") or personas[0]
    module=query.get("module") or ("layer2-vlan" if "layer2-vlan" in modules else modules[0])
    if persona not in personas or module not in modules:raise ValueError("Unknown matrix selection")
    cohort=query.get("cohort","")
    def cohorts(entry):
        return [("","All captured devices")]+[(s["id"],s.get("name") or s["id"]) for s in entry["scopes"] if s["kind"] in ("global","collection","site","group","device")]
    profile_filter=query.get("profile_filter","")
    device_filter=query.get("device_filter","")
    if len(profile_filter)>256 or len(device_filter)>256:raise ValueError("Matrix filter too long")
    controls=scope_filter_form(root,"library",name,bundle,persona,
        (("cohort","Scope cohort",cohort,cohorts),), submit="Compare",
        extra_fields=(("module","Profile family",module,[(m,module_label(m)) for m in modules]),
                      ("mode","Mode","assignment-matrix",[("assignment-matrix","Assignment matrix")])))
    controls=controls.replace('<button type="submit">Compare</button>',
        '<details class="secondary-review-filters"><summary>Narrow matrix'
        + (f' ({sum((bool(profile_filter),bool(device_filter)))} active)' if profile_filter or device_filter else "")
        + '</summary><div class="filter-bar">'
        + f'<label>Profile contains<input name="profile_filter" value="{e(profile_filter)}" maxlength="256"></label>'
        + f'<label>Device name or ID contains<input name="device_filter" value="{e(device_filter)}" maxlength="256"></label>'
        + '</div></details><button type="submit">Compare</button>')
    body+='<section>'+controls+'</section>'
    offset=int(query.get("offset","0"));device_offset=int(query.get("device_offset","0"))
    report=assignment_matrix(bundle,persona,module,offset=offset,device_offset=device_offset,profile_filter=profile_filter,device_filter=device_filter,cohort=cohort)
    def link(a,b,label):
        return f'<a class="button" href="{url(root,"library",snapshot=name,mode="assignment-matrix",persona=persona,module=module,offset=a,device_offset=b,profile_filter=profile_filter,device_filter=device_filter,cohort=cohort)}">{e(label)}</a>'
    body+='<p class="compact-review-summary"><strong>'+str(report["profile_total"])+'/'+str(report["all_profiles"])+'</strong> Library definitions · <strong>'+str(report["device_total"])+'/'+str(report["all_devices"])+'</strong> devices · <strong>'+str(report["uncertain_membership"])+'</strong> uncertain members excluded</p>'
    body+='<section id="assignment-matrix-worklist"><h2>Profile × device evidence</h2>'
    paging='<div class="workspace-actions matrix-window-actions">'
    for a,b,label,condition in ((max(0,offset-20),device_offset,"Previous profiles",offset>0),(offset+20,device_offset,"Next profiles",offset+20<report["profile_total"]),
         (offset,max(0,device_offset-20),"Previous devices",device_offset>0),(offset,device_offset+20,"Next devices",device_offset+20<report["device_total"])):
        if condition:paging+=link(a,b,label)
    paging+=f'<a class="button" href="{url(root,"assignment-matrix-xlsx",snapshot=name,persona=persona,module=module,offset=offset,device_offset=device_offset,profile_filter=profile_filter,device_filter=device_filter,cohort=cohort)}">Export current window to Excel</a></div>'
    def cell(identity,c):
        return f'<a class="matrix-cell" data-state="{e(c["state"])}" href="{url(root,"report",snapshot=name,persona=persona,module=module,scope=c["scope"],identity=identity,view="all")}">{e(pretty(c["state"]))}<small>{len(c["assignments"])} assignment observations</small></a>'
    body+=table(("Library profile",*[d["name"] for d in report["devices"]]),[
        tr(f'<a href="{url(root,"library",snapshot=name,module=module,profile=r["identity"])}">{e(r["identity"])}</a>',*[cell(r["identity"],c) for c in r["cells"]]) for r in report["rows"]],style="assignment-matrix",mobile_records=True)+paging+'<p class="filter-hint">Matching body does not establish inherited source, assignment effectiveness or deployment.</p></section>'
    body+='<details><summary>Current window summary</summary><p>Counts refer only to the displayed profile and device window. Assignment records remain separate from definition visibility.</p>'+table(("Profile","Matching","Different","Other evidence","Devices with assignment observations"),[tr(e(row["identity"]),str(row["states"].get("matching_body",0)),str(row["states"].get("different_body",0)),e(", ".join(pretty(k)+": "+str(v) for k,v in sorted(row["states"].items()) if k not in ("matching_body","different_body")) or "None observed"),str(row["devices_with_assignment_observations"])) for row in report["rows"]])+'</details>'
    return page("Library",body,workspace.nav(name),CSS,context_title="Library profiles by device")
