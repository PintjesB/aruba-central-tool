"""VLAN lifecycle review across captured device contexts."""
from .vlan_lifecycle import vlan_lifecycle,vlan_target_review
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,metrics,table,tr,pretty,property_table,badge,persona_label

def vlan_lifecycle_view(workspace,query):
    loaded,empty=load(workspace,query,"Scopes","scopes")
    if empty:return empty
    root,name,bundle,picker=loaded
    personas=sorted(bundle["results"])
    body=intro("VLAN lifecycle review","Check VLAN usage, protection and dependencies.",picker)
    if not personas:return page("Scopes",body,workspace.nav(name))
    persona=query.get("persona") or personas[0]
    identity=query.get("identity","")
    cohort=query.get("cohort","")
    expected_name=query.get("expected_name","")
    if persona not in personas:raise ValueError("Unknown function")
    scopes = bundle["results"][persona]["scopes"]
    names = {s["id"]: s.get("name") or s["id"] for s in scopes}
    choices=[("","All captured devices")]+sorted([(s["id"],s.get("name") or s["id"]) for s in scopes if s["kind"] in ("global","collection","site","group","device")], key=lambda pair: (pair[1].casefold(), pair[0]))
    body+=f'<section><form method="get" class="filter-bar" action="{e(root+"scopes")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="vlan-lifecycle">'
    body+=select("persona",[(p,persona_label(p)) for p in personas],persona,"Device function")+select("cohort",choices,cohort,"Scope cohort")+f'<label>VLAN ID<input name="identity" type="number" min="1" max="4094" value="{e(identity)}" required></label><label>Proposed VLAN name (optional)<input name="expected_name" maxlength="128" value="{e(expected_name)}"></label><button>Investigate VLAN</button></form></section>'
    if identity:
        result=vlan_lifecycle(bundle,workspace.advanced_snapshot(bundle)["references"],persona,identity,cohort=cohort)
        counts = result["counts"]
        protected = counts.get("protected_default_vlan", 0) + counts.get("protected_svi", 0)
        usage = counts.get("references_observed", 0) + counts.get("port_membership_observed", 0)
        body+=metrics([("Protected",protected,"Default VLAN or SVI"),("Observed use",usage,"References or port membership"),("Needs review",len(result["rows"])-protected-usage,"Empty or unverified usage"),("Devices reviewed",len(result["rows"]),"Captured contexts")])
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
        body+='<section id="vlan-lifecycle-worklist"><h2>Device lifecycle evidence</h2>'+table(("Device","Review state","Consumers","Effective definition","Monitoring","Review"),[
            tr(f'<strong>{e(names.get(r["scope"],r["scope"]))}</strong><small>Scope {e(r["scope"])}</small>',review_state(r),str(r["effective_reference_count"]),
               e(pretty(r["definition"]["state"])),e(pretty(r["operational"]["port_state"])),
               f'<a href="{url(root,"impact",snapshot=name,module="layer2-vlan",identity=identity,persona=persona,scope=r["scope"])}">Trace dependencies</a>') for r in ordered],search=True)+'</section>'
        body+='<details><summary>Review shared definition</summary>'+property_table(result["library"].get("body",{}))+'</details>'
        if expected_name:
            target=vlan_target_review(result,identity,expected_name)
            body+='<section><h2>Proposed VLAN identity review</h2><p>Target name: '+e(expected_name)+'. Count-confirmed absence is captured evidence only; it does not authorize provisioning. Existing references and routing protections remain relevant.</p>'
            body+=metrics([(pretty(k),v,"Known cohort devices") for k,v in sorted(target["counts"].items())]+[("Library",pretty(target["library_state"]),"Separate definition evidence")])
            body+=table(("Device","Captured VLAN name","Review state"),[tr(e(names.get(row["scope"],row["scope"])),e(row["name"] if row["name"] is not None else "Unavailable"),e(pretty(row["state"]))) for row in target["rows"]],search=True)+'</section>'
    return page("Scopes",body,workspace.nav(name),context_title="VLAN lifecycle review")
