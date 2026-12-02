"""Review hypothetical exact role ACL destination criteria."""
from .role_acl_flow import role_acl_flow
from .policy_flow_view import policy_context_choices,captured_input,policy_context_fields,policy_form_error,POLICY_FORM_CSS,POLICY_FORM_SCRIPT
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,metrics,table,tr,pretty
from .history_view import private_export

def role_acl_flow_view(workspace,query):
    loaded,empty=load(workspace,query,"Engineering review","advanced")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Role ACL destination analyzer","Inspect captured explicit source-role, VRF and IPv4/IPv6 destination address or network predicates. No resultant permission or reachability inference.",picker)
    persona=query.get("persona","Library");scope=query.get("scope","")
    if persona=="Library" and query.get("operation")=="context":scope=""
    if persona not in ("Library",*bundle["results"]) or persona=="Library" and scope:raise ValueError("Unknown context")
    choices=policy_context_choices(bundle,persona,scope,"role-acls")
    body+=f'<section><form class="policy-query" method="get" action="{e(root+"advanced")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="workflow" value="acl-flow">'
    body+=policy_context_fields(bundle,persona,scope,choices)
    body+='<fieldset><legend>Destination criteria</legend><div class="filter-bar policy-criteria-fields">'
    for key,label in (("identity","Role ACL identity"),("source_role","Source role"),("vrf","VRF")):
        body+=captured_input(key,label,query.get(key,""),choices[key])
    body+=f'<label>Destination IP or CIDR<input name="destination" value="{e(query.get("destination",""))}" maxlength="256" required></label>'
    body+='</div></fieldset><button type="submit" class="primary policy-review-action" name="operation" value="review" data-policy-review>Review destination</button></form></section>'+POLICY_FORM_SCRIPT
    def invalid(message):
        policy_form_error(workspace,name,body,"Role ACL destination analyzer",message)
    if query.get("operation")!="context" and (query.get("operation")=="review" or all(query.get(k) for k in ("identity","source_role","vrf","destination"))):
        if not all(query.get(k) for k in ("identity","source_role","vrf","destination")):
            invalid("Enter the ACL identity, source role, VRF and destination.")
        if persona!="Library" and not scope:invalid("Choose the exact captured scope and refresh its context.")
        from ipaddress import ip_address,ip_network
        destination=query["destination"]
        try:
            if "%" in destination:raise ValueError("Scoped address")
            if "/" in destination:ip_network(destination,strict=True)
            else:ip_address(destination)
        except ValueError:
            invalid("Enter a literal IPv4/IPv6 address or an exact CIDR network without host bits.")
        report=role_acl_flow(bundle,persona,scope,query["identity"],source_role=query["source_role"],vrf=query["vrf"],destination=destination)
        body+=metrics([("Definition",pretty(report["definition_state"]),"Captured evidence"),("Order","Observed" if report["order_verified"] else "Unqualified","Literal rule positions"),("Resultant permission","Unverified","No enforcement simulation")])
        coverage=report["literal_coverage"]
        if coverage:
            body+='<section><h2>Literal destination coverage</h2><p>Counts describe addresses covered by observed predicates for this role and VRF. Actions may overlap. No resultant permission is inferred.</p>'+metrics([("Permit predicates",coverage["PERMIT"]["addresses"],"Addresses"),("Deny predicates",coverage["DENY"]["addresses"],"Addresses"),("Both actions",coverage["overlap_addresses"],"Overlapping addresses"),("Query size",coverage["query_addresses"],"Addresses")])+'</section>'
        if report["query_family_matches"] is False:body+='<p class="note">Query address family differs from the captured ACL family.</p>'
        if coverage:
            body+='<section><h2>Literal coverage partition</h2><p>Uncovered addresses may be affected by unsupported predicates or other policy. They are not implicitly allowed or denied.</p>'+table(("Observed predicate coverage","Addresses"),[tr(e(pretty(k)),str(v)) for k,v in coverage["partition"].items()])+'<p>'+str(report["counts"].get("predicate_unqualified",0))+' unqualified rule occurrences.</p></section>'
        if coverage:
            body+='<section><h2>Qualified destination prefixes</h2><p>Collapsed literal coverage for the exact query. Prefixes are not a resultant policy.</p>'+table(("Action","Observed covered prefix"),[tr(e(action),e(prefix)) for action in ("PERMIT","DENY") for prefix in coverage[action]["prefixes"]])+'</section>'
        body+='<section><h2>Captured rule occurrences</h2><p>Network input must be an exact CIDR. Partial overlap is not a match for every address, and no resulting action is inferred.</p>'+table(("Position / index","Predicate","Destination prefix","Captured action","Criterion evidence"),[
            tr(e(str(r["position"])+" / "+str(r["index"])),e(pretty(r["status"])),e(r["network"] or "Unavailable"),e(r["action"]),
               "<small>"+"<br>".join(e(pretty(k)+": "+pretty(v)) for k,v in r["criteria"].items())+"</small>" if r["criteria"] else e(pretty(r["reason"]))) for r in report["rows"]],search=True)+private_export("private-role-acl-destination",{"snapshot":name,"persona":persona,"scope":scope,"identity":query["identity"],"source_role":query["source_role"],"vrf":query["vrf"],"report":report})+'</section>'
    return page("Engineering review",body,workspace.nav(name),extra_css=POLICY_FORM_CSS,context_title="Role ACL destination analyzer")
