"""Exact observed effective profile consistency by captured scope."""
from .family_consistency import family_consistency,compare_variants
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,metrics,table,tr,pretty,diff_table,persona_label,module_label
from .history_view import private_export

def consistency_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Configuration consistency","Compare identical profile identities across captured device contexts without assuming they should match.",picker)
    personas=sorted(bundle["results"])
    if not personas:return page("Configuration assessment",body,workspace.nav(name))
    persona=query.get("persona") or personas[0]
    if persona not in personas:raise ValueError("Unknown function")
    entry=bundle["results"][persona]
    modules=sorted(entry["modules"])
    if not modules:return page("Configuration assessment",body,workspace.nav(name))
    module=query.get("module") or modules[0]
    cohort=query.get("cohort","");keyword=query.get("keyword","")
    report=family_consistency(bundle,persona,module,cohort=cohort,keyword=keyword,offset=int(query.get("offset","0")))
    choices=[("","All captured devices")]+[(s["id"],s.get("name") or s["id"]) for s in entry["scopes"] if s["kind"] in ("global","collection","site","group","device")]
    body+=f'<section><form method="get" class="filter-bar" action="{e(root+"assessment")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="consistency">'
    body+=select("persona",[(p,persona_label(p)) for p in personas],persona,"Function")+select("module",[(m,module_label(m)) for m in modules],module,"Family")+select("cohort",choices,cohort,"Cohort")
    body+=f'<label>Profile identity contains<input name="keyword" maxlength="256" value="{e(keyword)}"></label><button type="submit">Compare</button></form></section>'
    body+=f'<p class="compact-review-summary"><strong>{report["total"]}</strong> profiles compared across <strong>{report["devices"]}</strong> devices. <strong>{report["uncertain_membership"]}</strong> devices left out because their site or group is unknown.</p>'
    body+='<section><h2>Results by profile</h2><p class="muted">Different versions can be intentional. A device without a usable read is listed separately, not counted as different.</p>'
    names={s["id"]:s.get("name") or s["id"] for s in entry["scopes"]}
    def details(row):
        content='<details><summary>Observed variants</summary>'+''.join('<p>Variant '+str(i+1)+': '+', '.join(f'<a href="{url(root,"report",snapshot=name,persona=persona,module=module,scope=sid,identity=row["identity"],view="all")}">{e(names.get(sid,sid))}</a>' for sid in group["devices"])+'</p>' for i,group in enumerate(row["variants"]))
        if len(row["variants"])>1:
            first=row["variants"][0]["devices"][0]
            for group in row["variants"][1:]:
                other=group["devices"][0]
                content+=f'<p><a href="{url(root,"assessment",snapshot=name,mode="consistency",persona=persona,module=module,cohort=cohort,keyword=keyword,offset=report["offset"],identity=row["identity"],left=first,right=other)}">Compare {e(names.get(first,first))} and {e(names.get(other,other))}</a></p>'
        for i,group in enumerate(row["variants"],1):
            source=group["devices"][0]
            content+=f'<p><a href="{url(root,"assessment",snapshot=name,mode="profile-template",source_persona=persona,source_scope=source,target_persona=persona,module=module,identity=row["identity"],cohort=cohort)}">Build field review from variant {i}</a></p>'
        if row["other_observations"]:
            content+='<h4>Other device observations</h4>'+table(("Scope","Definition","Collection"),[tr(f'<a href="{url(root,"report",snapshot=name,persona=persona,module=module,scope=obs["device"],identity=row["identity"],view="all")}">{e(names.get(obs["device"],obs["device"]))}</a>',e(pretty(obs["state"])),e(pretty(obs["collection_status"]))) for obs in row["other_observations"]])
        return content+'</details>'
    body+=table(("Profile","Versions","Devices with a usable read","Other devices","Review"),[tr(e(row["identity"]),str(len(row["variants"])),str(row["states"].get("definition_observed",0)),e(", ".join(pretty(k)+": "+str(v) for k,v in row["states"].items() if k!="definition_observed")),details(row)) for row in report["rows"]],search=True,mobile_records=True)
    for label,offset in (("Previous",report["offset"]-report["limit"]),("Next",report["offset"]+report["limit"])):
        if 0<=offset<report["total"]:
            body+=f'<a class="button" href="{url(root,"assessment",snapshot=name,mode="consistency",persona=persona,module=module,cohort=cohort,keyword=keyword,offset=offset)}">{label}</a> '
    if query.get("identity"):
        comparison=compare_variants(bundle,persona,module,report,query["identity"],query.get("left",""),query.get("right",""))
        body+='<h3>Exact variant field comparison: '+e(comparison["identity"])+'</h3><p>Selected observations only; neither device is an approved standard.</p>'+diff_table(comparison["fields"],comparison["left"],comparison["right"])
    body+=f'<p><a class="button" href="{url(root,"consistency-xlsx",snapshot=name,persona=persona,module=module,cohort=cohort,keyword=keyword,offset=report["offset"])}">Export current consistency window to Excel</a></p>'
    body+=private_export("private-family-consistency",{"snapshot":name,"persona":persona,"module":module,"cohort":cohort,"report":report})+'</section>'
    return page("Configuration assessment",body,workspace.nav(name),context_title="Configuration consistency")
