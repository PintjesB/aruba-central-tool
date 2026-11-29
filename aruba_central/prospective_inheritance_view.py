"""Conditional existing-ancestor source preview, without simulating a write."""
from .prospective_inheritance import prospective_inheritance
from .inheritance_review import ADDITIVE
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,table,tr,pretty,property_table,diff_table

def prospective_view(workspace,query):
    loaded,empty=load(workspace,query,"Scopes","scopes")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Prospective inheritance review","Compare a captured device's inherited profile with an explicitly selected existing ancestor definition. Unknown higher precedence blocks the candidate. This does not simulate assignment or scope writes.",picker)
    personas=sorted(bundle["results"])
    if not personas:return page("Scopes",body,workspace.nav(name))
    persona=query.get("persona") or personas[0]
    if persona not in personas:raise ValueError("Unknown function")
    device=query.get("device","");destination=query.get("destination","");identity=query.get("identity","");module=query.get("module","layer2-vlan")
    body+=f'<section><form method="get" class="filter-bar" action="{e(root+"scopes")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="prospective">'
    body+=select("persona",[(p,p) for p in personas],persona,"Function")+select("module",[(m,m) for m in sorted(ADDITIVE)],module,"Profile family")
    for key,label,value in (("device","Device scope ID",device),("destination","Ancestor scope ID",destination),("identity","Profile identity",identity)):
        body+=f'<label>{e(label)}<input name="{key}" value="{e(value)}" maxlength="256" required></label>'
    body+='<button>Review candidate source</button></form></section>'
    if device and destination and identity:
        result=prospective_inheritance(bundle,persona,device,module,identity,destination)
        body+='<section><h2>'+e(pretty(result["status"]))+'</h2>'+table(("Precedence","Scope","Evidence"),[tr(e(pretty(r["kind"])),e(r["scope"] or "Unavailable"),e(pretty(r["state"]))) for r in result["chain"]])
        if result["candidate"] is not None:
            body+='<h3>Observed effective versus candidate source</h3>'+diff_table(result["differences"],"Effective","Candidate")
        body+='<h3>Current observed settings</h3>'+property_table(result["current"].get("body",{}))+'</section>'
    return page("Scopes",body,workspace.nav(name),context_title="Prospective inheritance review")
