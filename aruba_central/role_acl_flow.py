"""Hypothetical source-role/VRF/destination prefix review for captured role ACLs."""
from ipaddress import ip_address,ip_network,collapse_addresses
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
            "literal_coverage":{},"query_family_matches":address.version==family if family is not None else None,"resultant_action_verified":False,"complete":False,"safe_to_apply":False}
    if evidence["state"]!="definition_observed" or not isinstance(rules,list) or family is None:return result
    positions=[r.get("position") if isinstance(r,dict) else None for r in rules]
    result["order_verified"]=all(type(p) is int and 0<=p<=4294967295 for p in positions) and len(set(positions))==len(positions)
    ordered=sorted(enumerate(rules),key=lambda pair:pair[1]["position"]) if result["order_verified"] else enumerate(rules)
    for i,rule in ordered:
        predicate,reason=acl_qualification(rule,family)
        state="predicate_unqualified"
        network=None
        criteria={}
        if predicate:
            role,context,prefix=predicate
            network=str(prefix)
            state="literal_criteria_differ"
            relation="family_differs"
            if address.version==family:
                if network_query:
                    relation="contained" if address.subnet_of(prefix) else "partial_overlap" if address.overlaps(prefix) else "disjoint"
                else:
                    relation="contained" if address in prefix else "disjoint"
            criteria={"source_role":"matches" if role==source_role else "differs",
                      "vrf":"matches" if context==vrf else "differs",
                      "destination":relation}
            if criteria["source_role"]==criteria["vrf"]=="matches":
                if relation=="contained":state="literal_candidate_match"
                elif relation=="partial_overlap":state="literal_partial_destination_overlap"
        result["rows"].append({"index":i,"position":positions[i],"status":state,"reason":reason,"network":network,"criteria":criteria,
                               "action":rule.get("action") if isinstance(rule,dict) else None})
    result["counts"]=dict(Counter(r["status"] for r in result["rows"]))
    query=address if network_query else ip_network(f"{address}/{address.max_prefixlen}")
    covered={"PERMIT":[],"DENY":[]}
    for row in result["rows"]:
        if row["status"] not in ("literal_candidate_match","literal_partial_destination_overlap"):continue
        prefix=ip_network(row["network"])
        covered[row["action"]].append(query if query.subnet_of(prefix) else prefix)
    collapsed={action:list(collapse_addresses(prefixes)) for action,prefixes in covered.items()}
    result["literal_coverage"]={action:{"addresses":sum(p.num_addresses for p in prefixes),"prefixes":[str(p) for p in prefixes]} for action,prefixes in collapsed.items()}
    a,b=collapsed["PERMIT"],collapsed["DENY"]
    i=j=overlap=0
    while i<len(a) and j<len(b):
        left,right=a[i],b[j]
        if left.overlaps(right):overlap+=min(left.num_addresses,right.num_addresses)
        if left.broadcast_address<=right.broadcast_address:i+=1
        else:j+=1
    result["literal_coverage"]["overlap_addresses"]=overlap
    result["literal_coverage"]["query_addresses"]=query.num_addresses
    permit=result["literal_coverage"]["PERMIT"]["addresses"]
    deny=result["literal_coverage"]["DENY"]["addresses"]
    result["literal_coverage"]["partition"]={"permit_only":permit-overlap,"deny_only":deny-overlap,"both":overlap,"no_qualified_predicate_observed":query.num_addresses-permit-deny+overlap}
    return result
