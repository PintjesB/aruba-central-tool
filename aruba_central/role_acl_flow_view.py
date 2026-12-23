"""Review hypothetical exact role ACL destination criteria."""
from .role_acl_flow import role_acl_flow
from .policy_flow_view import policy_context_choices,policy_values,policy_by_hand,policy_context_fields,policy_form_error,policy_result_header,POLICY_FORM_CSS,POLICY_FORM_SCRIPT
from .tool_start import choice_field
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,metrics,table,tr,pretty
from .history_view import private_export

def role_acl_flow_view(workspace,query):
    loaded,empty=load(workspace,query,"Engineering review","advanced",presets=False)
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Destination rule check","Inspect captured explicit source-role, VRF and IPv4/IPv6 destination address or network predicates. No resultant permission or reachability inference.",picker)
    persona=query.get("persona","Library");scope=query.get("scope","")
    if persona=="Library" and query.get("operation")=="context":scope=""
    if persona not in ("Library",*bundle["results"]) or persona=="Library" and scope:raise ValueError("Unknown context")
    choices=policy_context_choices(bundle,persona,scope,"role-acls")
    body+=f'<section><form class="policy-query" data-refresh-on="persona scope" method="get" action="{e(root+"advanced")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="workflow" value="acl-flow">'
    by_hand=query.get("by_hand")=="1"
    if by_hand:body+='<input type="hidden" name="by_hand" value="1">'
    body+=policy_context_fields(bundle,persona,scope,choices)
    body+='<fieldset><legend>Address to check</legend><div class="filter-bar policy-criteria-fields">'
    values=policy_values(query,choices,("identity","source_role","vrf"))
    for key,label,noun in (("identity","Role ACL","a role ACL"),("source_role","Source role","a role"),("vrf","VRF","a VRF")):
        body+=choice_field(key,label,values[key],choices[key],placeholder="Choose "+noun,by_hand=by_hand)
    body+=f'<label>Destination IP or subnet<input name="destination" placeholder="192.0.2.10 or 192.0.2.0/24" value="{e(query.get("destination",""))}" maxlength="256" required></label>'
    body+='</div></fieldset><button type="submit" class="primary policy-review-action" name="operation" value="review" data-policy-review>Check address</button>'+policy_by_hand(root,name,"acl-flow",persona,scope,by_hand)+'</form></section>'+POLICY_FORM_SCRIPT
    def invalid(message):
        policy_form_error(workspace,name,body,"Destination rule check",message)
    if query.get("edit")!="1" and query.get("operation")!="context" and (query.get("operation")=="review" or all(query.get(k) for k in ("identity","source_role","vrf","destination"))):
        if not all(query.get(k) for k in ("identity","source_role","vrf","destination")):
            invalid("Enter the ACL identity, source role, VRF and destination.")
        if persona!="Library" and not scope:invalid("Choose a device or scope.")
        from ipaddress import ip_address,ip_network
        destination=query["destination"]
        try:
            if "%" in destination:raise ValueError("Scoped address")
            if "/" in destination:ip_network(destination,strict=True)
            else:ip_address(destination)
        except ValueError:
            invalid("Enter a literal IPv4/IPv6 address or an exact CIDR network without host bits.")
        report=role_acl_flow(bundle,persona,scope,query["identity"],source_role=query["source_role"],vrf=query["vrf"],destination=destination)
        body=policy_result_header(root,name,picker,query,"Destination rule check","acl-flow",
                                  [persona,scope,query["identity"],query["source_role"],query["vrf"],destination])
        body+='<p class="compact-review-summary">Definition: '+e(pretty(report["definition_state"]))+' · Rule order: '+("Observed" if report["order_verified"] else "Unqualified")+'</p>'
        coverage=report["literal_coverage"]
        if coverage:
            body+='<p class="compact-review-summary">Observed predicates: '+str(coverage["PERMIT"]["addresses"])+' permit · '+str(coverage["DENY"]["addresses"])+' deny · '+str(coverage["overlap_addresses"])+' overlap · '+str(coverage["query_addresses"])+' queried addresses</p>'
        if report["query_family_matches"] is False:body+='<p class="note">Query address family differs from the captured ACL family.</p>'
        if coverage:
            body+='<section id="acl-coverage-results"><h2>Literal coverage partition</h2>'+table(("Observed predicate coverage","Addresses"),[tr(e(pretty(k)),str(v)) for k,v in coverage["partition"].items()])+'<p class="filter-hint">'+str(report["counts"].get("predicate_unqualified",0))+' unqualified rule occurrences. Uncovered addresses are not implicitly allowed or denied.</p></section>'
        if coverage:
            body+='<details><summary>Qualified destination prefixes</summary><p class="filter-hint">Collapsed literal coverage for the exact query. Prefixes are not a resultant policy.</p>'+table(("Action","Observed covered prefix"),[tr(e(action),e(prefix)) for action in ("PERMIT","DENY") for prefix in coverage[action]["prefixes"]])+'</details>'
        body+='<section id="acl-rule-results"><h2>Captured rule occurrences</h2>'+table(("Position / index","Predicate","Destination prefix","Captured action","Criterion evidence"),[
            tr(e(str(r["position"])+" / "+str(r["index"])),e(pretty(r["status"])),e(r["network"] or "Unavailable"),e(r["action"]),
               "<small>"+"<br>".join(e(pretty(k)+": "+pretty(v)) for k,v in r["criteria"].items())+"</small>" if r["criteria"] else e(pretty(r["reason"]))) for r in report["rows"]],search=True,mobile_records=True)+'<p class="filter-hint">Partial overlap is not a match for every address.</p>'+private_export("private-role-acl-destination",{"snapshot":name,"persona":persona,"scope":scope,"identity":query["identity"],"source_role":query["source_role"],"vrf":query["vrf"],"report":report})+'</section>'
    return page("Engineering review",body,workspace.nav(name),extra_css=POLICY_FORM_CSS,context_title="Destination rule check")
