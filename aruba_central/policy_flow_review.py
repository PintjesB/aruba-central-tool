"""Literal hypothetical flow matching against one captured policy body."""
from collections import Counter
from .destination_review import DestinationEvidence
from .policy_rule_review import policy_schema_state,simple_match,unsupported_security_reason
from .policy_predicate_review import explicit_predicate
from .policy_service_review import literal_service
from .advanced_review import explicit_references

def service_membership(body,protocol,port):
    parsed=literal_service(body) if isinstance(body,dict) else None
    if parsed is None:
        return "unqualified_service_shape"
    contains=any(lo<=port<=hi for lo,hi in parsed["port_ranges"])
    return "literal_service_port_match" if parsed["protocol"]==protocol.removeprefix("IP_").lower() and contains else "literal_service_criteria_differ"

def group_membership(index,persona,scope,name,address):
    """Evaluate literal IP components with explicit settings only."""
    from ipaddress import ip_address
    from .policy_network_group_review import literal_ip_components,explicit_exclusion_review
    if not address:return "address_not_selected"
    ip=ip_address(address)
    evidence=index.target(persona,scope,"net-groups",name)
    if evidence["state"]!="definition_observed":return "group_unqualified"
    body=evidence["body"]
    if (set(body)-{"name","description","netdestination-type","items","invert","preemptive-failover","exclude"}
            or body.get("invert") is not False or body.get("preemptive-failover") is not False):
        return "group_settings_unqualified"
    parsed=literal_ip_components(body)
    if parsed["unqualified"] or parsed["truncated"] or parsed.get("item_list_unqualified") or not parsed["items"]:
        return "group_components_unqualified"
    if "exclude" in body:
        target=body["exclude"]
        if not isinstance(target,str) or target==name:return "exclusion_unqualified"
        other=index.target(persona,scope,"net-groups",target)
        if other["state"]!="definition_observed":return "exclusion_unqualified"
        reviewed=explicit_exclusion_review([{"chain":[{"identity":name,"definition":body},{"identity":target,"definition":other["body"]}]}])
        matches=[r for r in reviewed["rows"] if r["group"]==name and r["version"]==ip.version]
        if len(matches)!=1:return "exclusion_unqualified"
        included=any(int(ip_address(lo))<=int(ip)<=int(ip_address(hi)) for lo,hi in matches[0]["remaining_ranges"])
    else:
        included=any(item["version"]==ip.version and item["low"]<=int(ip)<=item["high"] for item in parsed["items"])
    return "literal_group_member" if included else "literal_group_nonmember"


def inbound_attachments(index,persona,scope,identity):
    """Documented SVI inbound policy reference, not runtime attachment."""
    from .standard_evidence import collection_count_qualified
    view=index.view(persona,scope,"vlan-interfaces")
    rows=[]
    if persona!="Library" and view.get("status")=="list_parsed":
        for sid in sorted(view.get("profiles",{})):
            item=index.target(persona,scope,"vlan-interfaces",sid)
            if item["state"]=="definition_observed" and item["body"].get("ip-access-group-in")==identity:
                rows.append({"module":"vlan-interfaces","identity":sid,"direction":"inbound","field":"ip-access-group-in"})
    return {"rows":rows,"collection_count_confirmed":collection_count_qualified(view),
            "operational_attachment_verified":False,"complete":False}

def action_evidence(rule):
    """Separate the literal action type from additional unevaluated side effects."""
    action = rule.get("action") if isinstance(rule, dict) else None
    if not isinstance(action, dict) or not isinstance(action.get("type"), str) or not action["type"]:
        return {"state": "action_unqualified", "type": None, "additional_fields": [],
                "side_effects_verified": False}
    fields = sorted(set(action) - {"type"})
    return {"state": "additional_action_fields" if fields else "literal_action_type_observed",
            "type": action["type"], "additional_fields": fields, "side_effects_verified": False}


def flow_review(bundle,persona,scope,identity,*,source_role,destination_role,protocol,source_port,destination_port,established=None,source_ip=None,destination_ip=None):
    if protocol not in ("IP_TCP","IP_UDP") or not source_role or not destination_role:
        raise ValueError("Choose explicit source/destination roles and protocol")
    if any(type(p) is not int or not 0<=p<=65535 for p in (source_port,destination_port)):
        raise ValueError("Ports must be between 0 and 65535")
    if protocol=="IP_TCP" and type(established) is not bool:raise ValueError("TCP established setting required")
    if protocol=="IP_UDP" and established is not None:raise ValueError("TCP established setting is not applicable to UDP")
    from ipaddress import ip_address
    for address in (source_ip,destination_ip):
        if address is not None and (not isinstance(address,str) or "%" in address):raise ValueError("Select literal IP addresses")
        if address is not None:ip_address(address)
    index=DestinationEvidence(bundle)
    evidence=index.target(persona,scope,"policies",identity)
    body=evidence.get("body",{})
    schema=policy_schema_state("policies",body) if evidence["state"]=="definition_observed" else "unqualified"
    result={"definition_state":evidence["state"],"schema":schema,"rows":[],"order_verified":False,
            "resultant_action_verified":False,"complete":False,"safe_to_apply":False}
    if schema!="qualified":return result
    rules=body["security-policy"]["policy-rule"]
    positions=[r.get("position") if isinstance(r,dict) else None for r in rules]
    result["order_verified"]=all(type(p) is int and p>=0 for p in positions) and len(set(positions))==len(positions)
    ordered=sorted(enumerate(rules),key=lambda x:x[1]["position"]) if result["order_verified"] else enumerate(rules)
    def role(axis,name):
        return axis==("any",) or axis==("role",name)
    def lookup(module,name,path):
        e=index.target(persona,scope,module,name)
        row={"module":module,"identity":name,"state":e["state"]}
        if e["state"]=="definition_observed":
            if module=="net-services":
                if tuple(path[3:])==("condition","services","net-service"):
                    row["destination_port_membership"]=service_membership(e["body"],protocol,destination_port)
                else:row["destination_port_membership"]="not_evaluated"
            if module=="net-groups":
                exclusion=e["body"].get("exclude")
                if isinstance(exclusion,str) and exclusion:
                    row["excluded_group"]={"identity":exclusion,"state":index.target(persona,scope,module,exclusion)["state"]}
                relative=tuple(path[3:])
                if relative in (("condition","source","role-options","net-group"),("condition","destination","role-options","net-group")):
                    row["address_axis"]=relative[1]
                    row["membership"]=group_membership(index,persona,scope,name,source_ip if relative[1]=="source" else destination_ip)
                else:row["membership"]="not_evaluated"
        return row
    references={}
    for module,name,path in explicit_references(body,module="policies"):
        if len(path)>=4 and path[:2]==("security-policy","policy-rule") and type(path[2]) is int and module in ("net-services","net-groups","roles"):
            ref=lookup(module,name,path) if isinstance(name,str) else {"module":module,"identity":None,"state":"reference_unqualified"}
            references.setdefault(path[2],[]).append({**ref,"path":list(path)})
    for rule_index,rule in ordered:
        pred=explicit_predicate(rule)
        simple=simple_match(rule) if unsupported_security_reason(rule) is None else None
        state="predicate_unqualified"
        criteria={}
        if pred is not None:
            criteria={"source_role":role(pred["source"],source_role),
                      "destination_role":role(pred["destination"],destination_role),
                      "protocol":pred["protocol"]==protocol,
                      "source_port":pred["source_ports"][0]<=source_port<=pred["source_ports"][1],
                      "destination_port":pred["destination_ports"][0]<=destination_port<=pred["destination_ports"][1]}
            if pred["protocol"]=="IP_TCP":
                criteria["tcp_established"]=pred["established"]==established
        elif simple:
            criteria={"source_role":role(simple[0],source_role),"destination_role":role(simple[1],destination_role)}
        if criteria:
            state="literal_candidate_match" if all(criteria.values()) else "literal_criteria_differ"
        result["rows"].append({"index":rule_index,"position":positions[rule_index],"status":state,
                               "criteria":{k:"matches" if v else "differs" for k,v in criteria.items()},
                               "references":references.get(rule_index,[]),
                               "action_evidence":action_evidence(rule),
                               "action":rule.get("action") if isinstance(rule,dict) else None})
    result["counts"]=dict(Counter(r["status"] for r in result["rows"]))
    # These are observed literal candidates, not an inferred first-match rule.
    result["literal_candidate_positions"]=[r["position"] for r in result["rows"] if r["status"]=="literal_candidate_match"]
    result["unqualified_predicate_positions"]=[r["position"] for r in result["rows"] if r["status"]=="predicate_unqualified"]
    result["action_evidence_counts"]=dict(Counter(r["action_evidence"]["state"] for r in result["rows"]))
    result["component_counts"]=dict(Counter(ref[k] for r in result["rows"] for ref in r["references"]
        for k in ("destination_port_membership","membership") if k in ref))
    result["role_evidence"]={role:index.target(persona,scope,"roles",role)["state"] for role in (source_role,destination_role)}
    result["configured_attachments"]=inbound_attachments(index,persona,scope,identity)
    result["attachment_verified"]=False
    return result
