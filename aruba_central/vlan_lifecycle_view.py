"""VLAN lifecycle review across captured device contexts."""
from .vlan_lifecycle import vlan_lifecycle,vlan_target_review
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,metrics,table,tr,pretty,property_table

def vlan_lifecycle_view(workspace,query):
    loaded,empty=load(workspace,query,"Scopes","scopes")
    if empty:return empty
    root,name,bundle,picker=loaded
    personas=sorted(bundle["results"])
    body=intro("VLAN lifecycle review","Review configuration, SVI protection, consumers and monitoring together. No observation establishes safe retirement.",picker)
    if not personas:return page("Scopes",body,workspace.nav(name))
    persona=query.get("persona") or personas[0]
    identity=query.get("identity","")
    cohort=query.get("cohort","")
    expected_name=query.get("expected_name","")
    if persona not in personas:raise ValueError("Unknown function")
    choices=[("","All captured devices")]+[(s["id"],s.get("name") or s["id"]) for s in bundle["results"][persona]["scopes"] if s["kind"] in ("global","collection","site","group","device")]
    body+=f'<section><form method="get" class="filter-bar" action="{e(root+"scopes")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="vlan-lifecycle">'
    body+=select("persona",[(p,p) for p in personas],persona,"Function")+select("cohort",choices,cohort,"Scope cohort")+f'<label>VLAN ID<input name="identity" type="number" min="1" max="4094" value="{e(identity)}" required></label><label>Proposed VLAN name (optional)<input name="expected_name" maxlength="128" value="{e(expected_name)}"></label><button>Investigate VLAN</button></form></section>'
    if identity:
        result=vlan_lifecycle(bundle,workspace.advanced_snapshot(bundle)["references"],persona,identity,cohort=cohort)
        body+=metrics([("Devices",len(result["rows"]),"Captured device contexts"),("Uncertain membership",result["uncertain_membership"],"Excluded from cohort"),("Body variants",result["effective_variants"],"Qualified effective bodies"),("Library",pretty(result["library"]["state"]),"Separate definition evidence")])
        body+='<section><h2>Device lifecycle evidence</h2>'+table(("Scope","Effective definition","Consumers","Monitoring","Review state","Review"),[
            tr(e(r["scope"]),e(pretty(r["definition"]["state"])),str(r["effective_reference_count"]),
               e(pretty(r["operational"]["port_state"])),e(pretty(r["status"])),
               f'<a href="{url(root,"impact",snapshot=name,module="layer2-vlan",identity=identity,persona=persona,scope=r["scope"])}">Trace dependencies</a>') for r in result["rows"]],search=True)+'</section>'
        body+='<section><h2>Review shared definition</h2>'+property_table(result["library"].get("body",{}))+'</section>'
        if expected_name:
            target=vlan_target_review(result,identity,expected_name)
            body+='<section><h2>Proposed VLAN identity review</h2><p>Target name: '+e(expected_name)+'. Count-confirmed absence is captured evidence only; it does not authorize provisioning. Existing references and routing protections remain relevant.</p>'
            body+=metrics([(pretty(k),v,"Known cohort devices") for k,v in sorted(target["counts"].items())]+[("Library",pretty(target["library_state"]),"Separate definition evidence")])
            body+=table(("Scope","Captured VLAN name","Review state"),[tr(e(row["scope"]),e(row["name"] if row["name"] is not None else "Unavailable"),e(pretty(row["state"]))) for row in target["rows"]],search=True)+'</section>'
    return page("Scopes",body,workspace.nav(name),context_title="VLAN lifecycle review")
