"""Hypothetical source-role/VRF/destination prefix review for captured role ACLs."""
from ipaddress import ip_address,ip_network
from collections import Counter
from .role_acl_review import acl_qualification
from .destination_review import DestinationEvidence

def role_acl_flow(bundle,persona,scope,identity,*,source_role,vrf,destination):
    if not isinstance(destination,str) or "%" in destination or not source_role or not vrf:raise ValueError("Invalid flow selection")
    network_query="/" in destination
    address=ip_network(destination,strict=True) if network_query else ip_address(destination)
    evidence=DestinationEvidence(bundle).target(persona,scope,"role-acls",identity)
    body=evidence.get("body",{})
    rules=body.get("rules")
    family={"ACL_IPV4":4,"ACL_IPV6":6}.get(body.get("acl-type")) if isinstance(body.get("acl-type"),str) else None
    result={"definition_state":evidence["state"],"family":family,"destination":str(address),"destination_kind":"network" if network_query else "address","rows":[],"counts":{},"order_verified":False,
            "resultant_action_verified":False,"complete":False,"safe_to_apply":False}
    if evidence["state"]!="definition_observed" or not isinstance(rules,list) or family is None:return result
    positions=[r.get("position") if isinstance(r,dict) else None for r in rules]
    result["order_verified"]=all(type(p) is int and 0<=p<=4294967295 for p in positions) and len(set(positions))==len(positions)
    ordered=sorted(enumerate(rules),key=lambda pair:pair[1]["position"]) if result["order_verified"] else enumerate(rules)
    for i,rule in ordered:
        predicate,reason=acl_qualification(rule,family)
        state="predicate_unqualified"
        network=None
        if predicate:
            role,context,prefix=predicate
            network=str(prefix)
            state="literal_criteria_differ"
            if address.version==family and role==source_role and context==vrf:
                if network_query:
                    if address.subnet_of(prefix):state="literal_candidate_match"
                    elif address.overlaps(prefix):state="literal_partial_destination_overlap"
                elif address in prefix:state="literal_candidate_match"
        result["rows"].append({"index":i,"position":positions[i],"status":state,"reason":reason,"network":network,
                               "action":rule.get("action") if isinstance(rule,dict) else None})
    result["counts"]=dict(Counter(r["status"] for r in result["rows"]))
    return result
