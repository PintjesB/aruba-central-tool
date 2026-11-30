"""Hypothetical role and transport flow investigation."""
from .policy_flow_review import flow_review
from .workspace_views import load,url,scope_filter_form,select
from .workspace_ui import e,page,intro,metrics,table,tr,pretty,property_table

def policy_flow_view(workspace,query):
    loaded,empty=load(workspace,query,"Engineering review","advanced")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Policy flow analyzer","Inspect literal criteria for a hypothetical role-to-role TCP/UDP flow. This is not an enforcement or reachability simulation.",picker)
    body+=f'<p><a class="button" href="{url(root,"advanced",snapshot=name,workflow="acl-flow")}">Review role ACL destination prefixes</a></p>'
    persona=query.get("persona","Library")
    scope=query.get("scope","")
    identity=query.get("identity","")
    if persona not in ("Library",*bundle["results"]) or persona=="Library" and scope:raise ValueError("Unknown policy context")
    protocol=query.get("protocol","IP_TCP")
    body+=f'<section><form class="filter-bar" method="get" action="{e(root+"advanced")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="workflow" value="flow">'
    body+=select("persona",[("Library","Library")]+[(p,p) for p in sorted(bundle["results"])],persona,"Function")
    for key,label,default in (("scope","Exact scope ID",""),("identity","Policy name",""),("source_role","Source role",""),("destination_role","Destination role",""),("source_port","Source port","49152"),("destination_port","Destination port","443"),("source_ip","Source IP (optional)",""),("destination_ip","Destination IP (optional)","")):
        body+=f'<label>{e(label)}<input name="{key}" value="{e(query.get(key,default))}" maxlength="256" {"required" if key not in ("scope","source_ip","destination_ip") else ""}></label>'
    body+=select("protocol",[("IP_TCP","TCP"),("IP_UDP","UDP")],protocol,"Protocol")+select("established",[("false","False"),("true","True")],query.get("established","false"),"TCP established")+'<button>Review flow</button></form></section>'
    if identity and query.get("source_role") and query.get("destination_role"):
        from .destination_review import DestinationEvidence
        if persona!="Library" and not scope:raise ValueError("Choose exact captured scope")
        established=query.get("established","false")
        if established not in ("true","false"):raise ValueError("Invalid TCP setting")
        report=flow_review(bundle,persona,scope,identity,source_role=query["source_role"],destination_role=query["destination_role"],
                           protocol=protocol,source_port=int(query.get("source_port","49152")),destination_port=int(query.get("destination_port","443")),
                           established=established=="true" if protocol=="IP_TCP" else None,source_ip=query.get("source_ip") or None,destination_ip=query.get("destination_ip") or None)
        body+=metrics([("Definition",pretty(report["definition_state"]),pretty(report["schema"])),("Rule order","Observed" if report["order_verified"] else "Unqualified","Literal positions"),("Resultant action","Unverified","No first-match or role membership inference")])
        body+='<section><h2>Rule-by-rule flow evidence</h2>'+table(("Position / index","Literal predicate","Captured action"),[
            tr(e(str(r["position"])+" / "+str(r["index"])),e(pretty(r["status"])),property_table(r["action"])) for r in report["rows"]],search=True)+'</section>'
        if report["schema"]=="qualified":
            body+=metrics([("Literal rule candidates",report["counts"].get("literal_candidate_match",0),"Not a selected rule"),
                           ("Unqualified predicates",report["counts"].get("predicate_unqualified",0),"Cannot infer absence of a match"),
                           ("Captured inbound SVI references",len(report["configured_attachments"]["rows"]),"Not runtime enforcement")])
            roles=report["role_evidence"]
            body+='<section><h2>Selected context evidence</h2>'+table(("Role identity","Definition evidence"),[tr(e(role),e(pretty(state))) for role,state in roles.items()])
            attachments=report["configured_attachments"]
            body+='<h3>Captured inbound policy references</h3><p class="muted">SVI collection count: '+("Confirmed" if attachments["collection_count_confirmed"] else "Unverified")+'. Missing references are not proof of no runtime attachment.</p>'
            if attachments["rows"]:
                body+=table(("Interface identity","Direction","Field"),[tr(e(row["identity"]),e(row["direction"]),e(row["field"])) for row in attachments["rows"]])
            body+='</section>'
        references=[(row,ref) for row in report["rows"] for ref in row.get("references",[])]
        if references:
            body+='<section><h2>Referenced definitions in selected context</h2><p>Service port membership and group visibility are separate evidence, not complete rule matches.</p>'+table(("Rule","Definition","Identity","Evidence","Literal component evidence"),[
                tr(e(str(row["position"])+" / "+str(row["index"])),e(ref["module"]),e(ref["identity"] or "Unresolved"),e(pretty(ref["state"])),
                   e(pretty(ref["destination_port_membership"])) if "destination_port_membership" in ref else
                   e(pretty(ref.get("address_axis",""))+": "+pretty(ref["membership"])) if "membership" in ref else "Not evaluated")
                for row,ref in references],search=True)+'</section>'
    return page("Engineering review",body,workspace.nav(name),context_title="Policy flow analyzer")
