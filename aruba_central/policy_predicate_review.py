"""Compare strictly explicit transport predicates, never resultant enforcement.

HPE Central policy configuration describes role, protocol and port criteria:
https://arubanetworking.hpe.com/techdocs/VSG/docs/002-central/central-040-policy-configuration/
Only captured role/any addresses and both explicit port ranges are modeled.
Missing defaults, additional fields and differing TCP established settings are
not interpreted. This is a separate analytical subset, not a safe-delete test.
"""
from .central_tool import canonical
from .policy_transport_review import port_clause


def explicit_predicate(rule):
    from .policy_rule_review import address
    if not isinstance(rule, dict) or set(rule) - {"position", "description", "condition", "action"}:
        return None
    action = rule.get("action")
    if not isinstance(action, dict) or not isinstance(action.get("type"), str) or not action["type"]:
        return None
    condition = rule.get("condition")
    if not isinstance(condition, dict) or set(condition) != {
            "type", "rule-type", "source", "destination", "ip-header", "transport-fields"}:
        return None
    if condition["type"] != "CONDITION_DEFAULT":
        return None
    kind = condition["rule-type"]
    protocol = "IP_TCP" if kind == "RULE_TCP" else "IP_UDP" if kind == "RULE_UDP" else None
    if protocol is None or condition["ip-header"] != {"protocol": protocol}:
        return None
    source, destination = address(condition["source"]), address(condition["destination"])
    if source is None or destination is None:
        return None
    transport = condition["transport-fields"]
    keys = {"source-port", "destination-port"}
    if protocol == "IP_TCP":
        keys.add("established")
    if not isinstance(transport, dict) or set(transport) != keys:
        return None
    established = transport.get("established")
    if protocol == "IP_TCP" and type(established) is not bool:
        return None
    a, b = port_clause(transport["source-port"]), port_clause(transport["destination-port"])
    if a is None or b is None:
        return None
    def interval(clause):
        return (clause["min"], clause.get("max", clause["min"]))
    return {"protocol":protocol, "established":established,
            "source":source, "destination":destination,
            "source_ports":interval(a), "destination_ports":interval(b)}


def predicate_relationship(a, b):
    if a["protocol"] != b["protocol"] or a["established"] != b["established"]:
        return None
    # Distinct role names do not establish overlap or disjointness.
    # A relationship is reported only for compatible explicit role/any axes.
    for axis in ("source", "destination"):
        x,y = a[axis],b[axis]
        if x != y and x != ("any",) and y != ("any",):
            return None
    intersections = {}
    for axis in ("source_ports", "destination_ports"):
        x,y = a[axis],b[axis]
        low,high=max(x[0],y[0]),min(x[1],y[1])
        if low > high:
            return None
        intersections[axis]=[low,high]
    def contains(left,right):
        return (all(left[k] == ("any",) or left[k] == right[k] for k in ("source","destination"))
                and all(left[k][0] <= right[k][0] <= right[k][1] <= left[k][1]
                        for k in ("source_ports","destination_ports")))
    ab,ba=contains(a,b),contains(b,a)
    relation=("equal_explicit_predicates" if ab and ba else
              "earlier_contains_later" if ab else "later_contains_earlier" if ba else "partial_overlap")
    return {"relationship":relation,"intersections":intersections}


def explicit_predicate_review(rules, *, limit=1000, comparison_limit=50000):
    result={"pairs":[],"qualified_rules":0,"unqualified_rules":len(rules),
            "comparisons":0,"order_verified":False,"truncated":False,
            "complete_policy_verified":False,"safe_to_apply":False}
    positions=[r.get("position") if isinstance(r,dict) else None for r in rules]
    if any(type(p) is not int or p<0 for p in positions) or len(set(positions))!=len(positions):
        return result
    result["order_verified"]=True
    candidates=[]
    for rule in sorted(rules,key=lambda r:r["position"]):
        predicate=explicit_predicate(rule)
        if predicate is not None:
            candidates.append((rule,predicate))
    result["qualified_rules"]=len(candidates)
    result["unqualified_rules"]=len(rules)-len(candidates)
    result["combined_port_coverage"]=combined_port_coverage(candidates, limit=limit, work_limit=comparison_limit)
    for i,(later,b) in enumerate(candidates):
        for earlier,a in candidates[:i]:
            if result["comparisons"]>=comparison_limit:
                result["truncated"]=True
                return result
            result["comparisons"]+=1
            relation=predicate_relationship(a,b)
            if relation is None:
                continue
            if len(result["pairs"])>=limit:
                result["truncated"]=True
                return result
            result["pairs"].append({**relation,"earlier_position":earlier["position"],
                "later_position":later["position"],"earlier_predicate":a,"later_predicate":b,
                "same_action_body":canonical(earlier["action"])==canonical(later["action"]),
                "earlier_action":earlier["action"],"later_action":later["action"],
                "resultant_behavior_verified":False})
    return result


def combined_port_coverage(candidates, *, limit=1000, work_limit=50000, eligible=None):
    """Find exact combined coverage of later explicit two-axis port rectangles.

    Only earlier predicates that cover both later role axes and have the
    same protocol and explicit established setting may participate. This is
    arithmetic on captured predicates, not a first-match/enforcement model.
    Work is bounded independently of pairwise review.
    """
    result={"findings":[],"work":0,"truncated":False,"safe_to_apply":False,
            "resultant_behavior_verified":False}
    def spend():
        if result["work"]>=work_limit:
            result["truncated"]=True
            return False
        result["work"]+=1
        return True
    for i,(later,b) in enumerate(candidates):
        rectangles=[]
        individually_contained=False
        x0,x1=b["source_ports"]
        y0,y1=b["destination_ports"]
        for earlier,a in candidates[:i]:
            if not spend():
                return result
            if eligible is not None and not eligible(earlier,later):
                continue
            if a["protocol"]!=b["protocol"] or a["established"]!=b["established"]:
                continue
            if not all(a[k]==("any",) or a[k]==b[k] for k in ("source","destination")):
                continue
            u0,u1=max(x0,a["source_ports"][0]),min(x1,a["source_ports"][1])
            v0,v1=max(y0,a["destination_ports"][0]),min(y1,a["destination_ports"][1])
            if u0>u1 or v0>v1:
                continue
            if (u0,u1,v0,v1)==(x0,x1,y0,y1):
                individually_contained=True
                break
            rectangles.append((u0,u1,v0,v1,earlier))
        if individually_contained or len(rectangles)<2:
            continue
        boundaries=sorted({x0,x1+1}|{v for u0,u1,_,_,_ in rectangles for v in (u0,u1+1)})
        covered=True
        witnesses={}
        for lo,hi in zip(boundaries,boundaries[1:]):
            intervals=[]
            for u0,u1,v0,v1,earlier in rectangles:
                if not spend():
                    return result
                if u0<=lo and hi-1<=u1:
                    intervals.append((v0,v1,earlier["position"],earlier))
            cursor=y0
            for v0,v1,pos,earlier in sorted(intervals,key=lambda r:(r[0],-r[1],r[2])):
                if v0>cursor:
                    break
                if v1>=cursor:
                    witnesses[pos]=earlier
                    cursor=v1+1
                if cursor>y1:
                    break
            if cursor<=y1:
                covered=False
                break
        if not covered:
            continue
        if len(result["findings"])>=limit:
            result["truncated"]=True
            return result
        result["findings"].append({"later_position":later["position"],"earlier_positions":sorted(witnesses),
            "protocol":b["protocol"],"later_predicate":b,
            "all_witness_actions_match_later":all(canonical(r["action"])==canonical(later["action"]) for r in witnesses.values()),
            "later_action":later["action"],"earlier_actions":[{"position":p,"action":witnesses[p]["action"]} for p in sorted(witnesses)],
            "relationship":"combined_explicit_port_coverage","resultant_behavior_verified":False})
    return result
