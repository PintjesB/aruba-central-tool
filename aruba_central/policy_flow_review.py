"""Literal hypothetical flow matching against one captured policy body."""
from collections import Counter
from .destination_review import DestinationEvidence
from .policy_rule_review import policy_schema_state,simple_match
from .policy_predicate_review import explicit_predicate

def flow_review(bundle,persona,scope,identity,*,source_role,destination_role,protocol,source_port,destination_port,established=None):
    if protocol not in ("IP_TCP","IP_UDP") or not source_role or not destination_role:
        raise ValueError("Choose explicit source/destination roles and protocol")
    if any(type(p) is not int or not 0<=p<=65535 for p in (source_port,destination_port)):
        raise ValueError("Ports must be between 0 and 65535")
    if protocol=="IP_TCP" and type(established) is not bool:raise ValueError("TCP established setting required")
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
    for index,rule in ordered:
        pred=explicit_predicate(rule)
        simple=simple_match(rule)
        state="predicate_unqualified"
        if pred is not None:
            state=("literal_candidate_match" if role(pred["source"],source_role) and role(pred["destination"],destination_role)
                   and pred["protocol"]==protocol and pred["established"]==established
                   and pred["source_ports"][0]<=source_port<=pred["source_ports"][1]
                   and pred["destination_ports"][0]<=destination_port<=pred["destination_ports"][1] else "literal_criteria_differ")
        elif simple:
            state="literal_candidate_match" if role(simple[0],source_role) and role(simple[1],destination_role) else "literal_criteria_differ"
        result["rows"].append({"index":index,"position":positions[index],"status":state,
                               "action":rule.get("action") if isinstance(rule,dict) else None})
    result["counts"]=dict(Counter(r["status"] for r in result["rows"]))
    return result
