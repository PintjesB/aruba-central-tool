"""VLAN lifecycle review across captured device contexts."""
from .vlan_lifecycle import vlan_lifecycle,vlan_target_review
from .workspace_views import load,url,scope_filter_form
from .workspace_ui import e,page,intro,table,tr,pretty,property_table,badge,persona_label

def vlan_lifecycle_view(workspace,query):
    loaded,empty=load(workspace,query,"Scopes","scopes",presets=False)
    if empty:return empty
    root,name,bundle,picker=loaded
    personas=sorted(bundle["results"])
    body=intro("VLAN usage","Check VLAN usage, protection and dependencies.",picker)
    if not personas:return page("Scopes",body,workspace.nav(name))
    persona=query.get("persona") or personas[0]
    identity=query.get("identity","")
    cohort=query.get("cohort","")
    expected_name=query.get("expected_name","")
    if persona not in personas:raise ValueError("Unknown function")
    scopes = bundle["results"][persona]["scopes"]
    names = {s["id"]: s.get("name") or s["id"] for s in scopes}
    def cohorts(entry):
        return [("","All captured devices")]+sorted([(s["id"],s.get("name") or s["id"]) for s in entry["scopes"] if s["kind"] in ("global","collection","site","group","device")], key=lambda pair: (pair[1].casefold(), pair[0]))
    controls = scope_filter_form(root,"scopes",name,bundle,persona,(("cohort","Devices",cohort,cohorts),),submit="Show usage",extra_fields=(("mode","Mode","vlan-lifecycle",[("vlan-lifecycle","VLAN lifecycle")]),))
    controls = controls.replace('<button type="submit">Show usage</button>', f'<label>VLAN ID<input name="identity" type="number" min="1" max="4094" value="{e(identity)}" placeholder="1 to 4094" required></label><button type="submit">Show usage</button>')
    body += '<section>' + controls + '</section>'
    if not identity:
        from .tool_start import vlan_start
        body += vlan_start(root,name,persona,bundle["results"][persona],cohort)
    if identity:
        result=vlan_lifecycle(bundle,workspace.advanced_snapshot(bundle)["references"],persona,identity,cohort=cohort)
        counts = result["counts"]
        protected = counts.get("protected_default_vlan", 0) + counts.get("protected_svi", 0)
        usage = counts.get("references_observed", 0) + counts.get("port_membership_observed", 0)
        summary = [(len(result["rows"]),"devices reviewed"),(protected,"protected"),(usage,"observed use"),(len(result["rows"])-protected-usage,"needs review")]
        body += '<div class="assignment-summary">' + " · ".join(f'<strong>{value}</strong> {label}' for index,(value,label) in enumerate(summary) if index==0 or value) + '</div>'
        body+=f'<p class="note">{result["effective_variants"]} captured definition variants · Uncertain membership: {result["uncertain_membership"]} devices excluded · Library: {e(pretty(result["library"]["state"]))}. No result authorizes retirement.</p>'
        rank = {"protected_default_vlan":0,"protected_svi":0,"references_observed":1,"port_membership_observed":1,"empty_port_lists_review":2,"unqualified_usage":3}
        ordered = sorted(result["rows"], key=lambda r:(rank.get(r["status"],4), -r["effective_reference_count"], names.get(r["scope"],r["scope"]).casefold(), r["scope"]))
        states = {
            "protected_default_vlan": ("Protected default VLAN", "warn"),
            "protected_svi": ("Protected SVI", "warn"),
            "references_observed": ("References observed", "neutral"),
            "port_membership_observed": ("Port membership observed", "neutral"),
            "empty_port_lists_review": ("Empty port lists: review", "neutral"),
            "unqualified_usage": ("Usage unverified", "warn"),
        }
        def review_state(row):
            label, tone = states.get(row["status"], (pretty(row["status"]), "neutral"))
            return badge(label, tone)
        body+='<section id="vlan-lifecycle-worklist"><h2>'+e(f"VLAN {identity} by device")+'</h2>'+table(("Device","Result","Used by","Definition on device","Port status","Scope ID","Review"),[
            tr(f'<strong>{e(names.get(r["scope"],r["scope"]))}</strong>',review_state(r),str(r["effective_reference_count"]),
               e(pretty(r["definition"]["state"])),e(pretty(r["operational"]["port_state"])),e(r["scope"]),
               f'<a href="{url(root,"impact",snapshot=name,module="layer2-vlan",identity=identity,persona=persona,scope=r["scope"])}">Trace dependencies</a>') for r in ordered],search=True,default_hidden=("Scope ID",))+'</section>'
        body+='<details><summary>Review shared definition</summary>'+property_table(result["library"].get("body",{}))+'</details>'
        if expected_name:
            target=vlan_target_review(result,identity,expected_name)
            body = intro("VLAN identity review",f"VLAN {identity}: {expected_name}",picker)
            body += f'<p><a class="button" href="{url(root,"scopes",snapshot=name,mode="vlan-lifecycle",persona=persona,identity=identity,cohort=cohort)}">Back to VLAN usage</a></p>'
            body += f'<p class="note">Uncertain membership: {result["uncertain_membership"]} devices excluded from the selected cohort.</p>' if result["uncertain_membership"] else ''
            body+='<section><h2>Proposed VLAN identity review</h2><p>Review captured definitions. Absence does not authorize provisioning; existing references and routing protections still apply.</p>'
            body+='<div class="assignment-summary">'+" · ".join(f'<strong>{v}</strong> {e(pretty(k).lower())}' for k,v in sorted(target["counts"].items()) if v) + ' · Library: <strong>'+e(pretty(target["library_state"]))+'</strong></div>'
            body+=table(("Device","Captured VLAN name","Review state"),[tr(e(names.get(row["scope"],row["scope"])),e(row["name"] if row["name"] is not None else "Unavailable"),e(pretty(row["state"]))) for row in target["rows"]],search=True,view_options=False,mobile_records=True)+'</section>'
        else:
            body += f'<details><summary>Review a proposed VLAN name</summary><form method="get" class="filter-bar" action="{e(root+"scopes")}">' + "".join(f'<input type="hidden" name="{key}" value="{e(value)}">' for key,value in (("snapshot",name),("mode","vlan-lifecycle"),("persona",persona),("identity",identity),("cohort",cohort))) + '<label>Proposed VLAN name<input name="expected_name" maxlength="128" required></label><button>Review name</button></form></details>'
    return page("Scopes",body,workspace.nav(name),context_title="VLAN usage")
