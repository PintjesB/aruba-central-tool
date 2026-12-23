"""Conditional existing-ancestor source preview, without simulating a write."""
from .prospective_inheritance import prospective_inheritance,prospective_cohort,prospective_alternatives
from .prospective_inheritance import REVIEW_FAMILIES
from .workspace_views import load,url,select
from .tool_start import choice_field,refresh_button
from .workspace_ui import e,page,intro,table,tr,pretty,property_table,diff_table,module_label,persona_label

def prospective_choices(entry,module):
    """Offer exact captured identities and unique scope IDs, not inferred matches."""
    from collections import Counter
    counts=Counter(str(s["id"]) for s in entry["scopes"])
    scopes=[s for s in entry["scopes"] if counts[str(s["id"])]==1]
    devices=sorted((str(s["id"]),s.get("name") or str(s["id"])) for s in scopes if s["kind"]=="device")
    ancestors=sorted((str(s["id"]),s["kind"]+" / "+(s.get("name") or str(s["id"]))) for s in scopes if s["kind"] in ("global","collection","site","group"))
    identities=set()
    for row in entry["modules"].get(module,{}).get("scope_results",[]):
        view=row.get("effective_view",{})
        if view.get("status")=="list_parsed":identities.update(view.get("profiles",{}))
    return {"device":devices,"destination":ancestors,"identity":[(i,i) for i in sorted(identities)[:500]],"truncated":len(identities)>500}

def prospective_view(workspace,query):
    loaded,empty=load(workspace,query,"Scopes","scopes")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Inheritance preview","Compare a captured device's inherited profile with an explicitly selected existing ancestor definition. Unknown higher precedence blocks the candidate. This does not simulate assignment or scope writes.",picker)
    personas=sorted(bundle["results"])
    if not personas:return page("Scopes",body,workspace.nav(name))
    persona=query.get("persona") or personas[0]
    if persona not in personas:raise ValueError("Unknown function")
    device=query.get("device","");destination=query.get("destination","");identity=query.get("identity","");module=query.get("module","layer2-vlan")
    body+=f'<section><form method="get" class="filter-bar" data-refresh-on="persona module" action="{e(root+"scopes")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="prospective">'
    body+=select("persona",[(p,persona_label(p)) for p in personas],persona,"Device function")+select("module",[(m,module_label(m)) for m in sorted(REVIEW_FAMILIES,key=module_label)],module,"Profile type")
    choices=prospective_choices(bundle["results"][persona],module)
    if query.get("operation")=="context":
        device,destination,identity=(value if value in dict(choices[key]) else "" for key,value in (("device",device),("destination",destination),("identity",identity)))
    names=dict(choices["device"])
    body+=choice_field("identity","Profile",identity,choices["identity"],placeholder="Choose a profile")
    body+=choice_field("device","Device",device,choices["device"],placeholder="All devices below the scope",required=False)
    body+=choice_field("destination","Compare with",destination,choices["destination"],placeholder="Every higher scope",required=False)
    body+=refresh_button()+'<button>Compare</button></form>'
    if choices["truncated"]:body+='<p class="muted">Only the first 500 profile names are listed.</p>'
    body+='<p class="filter-hint">Choose a device, a higher scope, or both. Nothing is changed in Central.</p></section>'
    if query.get("operation")=="context":
        return page("Scopes",body,workspace.nav(name),context_title="Inheritance preview")
    if not device and destination and identity:
        report=prospective_cohort(bundle,persona,module,identity,destination,offset=int(query.get("offset","0")))
        from .workspace_ui import metrics
        names=dict(choices["device"])
        body+=metrics([("Known recipients",report["total"],"Captured membership"),("Uncertain membership",report["uncertain_membership"],"Excluded from preview"),("Matching candidates",report["counts"].get("matching_literal_candidate",0),"Current page only"),("Different candidates",report["counts"].get("different_literal_candidate",0),"Current page only")])
        body+='<section><h2>Ancestor recipient review</h2><p>Results describe conditional literal candidates only. Showing '+str(len(report["rows"]))+' devices at offset '+str(report["offset"])+'.</p>'
        body+=table(("Device","Review state","Inspect"),[tr(e(names.get(row["device"],row["device"]))+"<small>"+e(row["device"])+"</small>",e(pretty(row["status"])),f'<a href="{url(root,"scopes",snapshot=name,mode="prospective",persona=persona,module=module,identity=identity,destination=destination,device=row["device"])}">Inspect source chain</a>') for row in report["rows"]])
        for label,offset in (("Previous",report["offset"]-report["limit"]),("Next",report["offset"]+report["limit"])):
            if 0<=offset<report["total"]:body+=f'<a class="button" href="{url(root,"scopes",snapshot=name,mode="prospective",persona=persona,module=module,identity=identity,destination=destination,offset=offset)}">{label}</a> '
        body+='</section>'
    if device and identity:
        alternatives=prospective_alternatives(bundle,persona,device,module,identity)
        body+='<section><h2>Compare existing ancestor alternatives</h2><p>All four precedence levels are shown, including unknown membership. These are conditional source comparisons, not a global optimum or a proposed scope write.</p>'+table(
            ("Precedence","Scope","Evidence","Specific reason","Candidate identity","Field differences","Inspect"),[
            tr(e(pretty(r["kind"])),e(r["scope"] or "Unavailable"),e(pretty(r["status"])),e(pretty(r["blocker_reason"])),
               e(r["candidate_identity"] or "Unavailable"),e(r["field_difference_count"] if r["field_difference_count"] is not None else "Unavailable"),
               f'<a href="{url(root,"scopes",snapshot=name,mode="prospective",persona=persona,module=module,identity=identity,destination=r["scope"],device=device)}">Review</a>' if r["scope"] and r["status"]!="scope_kind_unqualified" else "") for r in alternatives["rows"]])+'</section>'
    if device and destination and identity:
        result=prospective_inheritance(bundle,persona,device,module,identity,destination)
        body+='<section><h2>'+e(pretty(result["status"]))+'</h2>'+table(("Precedence","Scope","Evidence"),[tr(e(pretty(r["kind"])),e(r["scope"] or "Unavailable"),e(pretty(r["state"]))) for r in result["chain"]])
        if result["candidate"] is not None:
            body+='<h3>Observed effective versus candidate source</h3>'+diff_table(result["differences"],"Effective","Candidate")
            if result["review_mode"]=="atomic_singleton":
                body+='<h3>Singleton identity comparison</h3><p>'+e(result["current_identity"])+' → '+e(result["candidate_identity"])+'</p><p class="note">A different singleton identity requires reference and assignment review, even when settings match. Topology-sensitive families remain excluded.</p>'+diff_table(result["setting_differences"],"Current settings","Candidate settings")
        body+='<h3>Current observed settings</h3>'+property_table(result["current"].get("body",{}))+'</section>'
    return page("Scopes",body,workspace.nav(name),context_title="Inheritance preview")
