"""Review explicit transport clauses without supplying omitted policy semantics.

HPE's published network ACL example documents the TCP rule type, explicit
IP protocol header, source-port EQ clause and established flag:
https://community.networking.hpe.com/discussion/new-central-and-source-ports-in-acls
A missing port is not normalized to ANY. Other condition fields can constrain
the actual packet predicate. This is field evidence only, never a rule finding.
"""
TRANSPORT_STATES=("literal_clauses_observed","transport_shape_unqualified",
                  "protocol_header_unqualified","protocol_header_conflict",
                  "port_clause_unqualified","additional_transport_fields",
                  "transport_without_port_clauses")


def port_clause(value):
    if not isinstance(value,dict):
        return None
    def valid(port):
        return type(port) is int and 0<=port<=65535
    if set(value)=={"operator","min"} and value["operator"]=="COMPARISON_EQ" and valid(value["min"]):
        return {"operator":"COMPARISON_EQ","min":value["min"]}
    # Preserve an explicitly bounded range as a captured clause; do not
    # interpret omitted bounds or unsupported comparison operators.
    if set(value)=={"operator","min","max"} and value["operator"]=="COMPARISON_RANGE" and valid(value["min"]) and valid(value["max"]) and value["min"]<=value["max"]:
        return {"operator":"COMPARISON_RANGE","min":value["min"],"max":value["max"]}
    return None


PORT_CLAUSE_SHAPES=("not_object","additional_fields","missing_operator","eq_with_max",
                    "eq_without_max","range","other_operator")


def port_clause_shape(value):
    if not isinstance(value,dict):
        return "not_object"
    if set(value)-{"operator","min","max"}:
        return "additional_fields"
    if "operator" not in value:
        return "missing_operator"
    if value["operator"]=="COMPARISON_EQ":
        return "eq_with_max" if "max" in value else "eq_without_max"
    if value["operator"]=="COMPARISON_RANGE":
        return "range"
    return "other_operator"


def conditional_single_port(value):
    """Hypothetical equality only, with an explicit unresolved assumption."""
    if isinstance(value,dict) and set(value)=={"min"} and type(value["min"]) is int and 0<=value["min"]<=65535:
        return {"assumption":"omitted_operator_means_eq","port_ranges":[[value["min"],value["min"]]],
                "qualified":False,"safe_to_apply":False}
    return None


def captured_port_fields(value):
    """Retain valid observed bounds and explicit operator, without defaults."""
    if not isinstance(value,dict):
        return {}
    result={}
    for key in ("min","max"):
        number=value.get(key)
        if type(number) is int and 0<=number<=65535:
            result[key]=number
    if isinstance(value.get("operator"),str):
        result["operator"]=value["operator"]
    result["operator_present"]="operator" in value
    return result


def transport_review(body):
    security=body.get("security-policy")
    if not isinstance(security,dict) or not isinstance(security.get("policy-rule"),list):
        return []
    result=[]
    for index,rule in enumerate(security["policy-rule"]):
        condition=rule.get("condition") if isinstance(rule,dict) else None
        if not isinstance(condition,dict) or "transport-fields" not in condition:
            continue
        transport=condition["transport-fields"]
        row={"rule_index":index,"position":rule.get("position"),"safe_to_apply":False,
             "condition_type_observed":"type" in condition,
             "outer_policy_type_observed":"type" in body,
             "transport":transport,"ip_header":condition.get("ip-header"),
             "source_port":{"state":"not_specified"},"destination_port":{"state":"not_specified"}}
        header=condition.get("ip-header")
        kind=condition.get("rule-type")
        expected="IP_TCP" if kind=="RULE_TCP" else "IP_UDP" if kind=="RULE_UDP" else None
        if not isinstance(transport,dict) or expected is None:
            state="transport_shape_unqualified"
        elif not isinstance(header,dict) or "protocol" not in header:
            state="protocol_header_unqualified"
        elif header["protocol"]!=expected:
            state="protocol_header_conflict"
        else:
            row["protocol"]=expected
            state="literal_clauses_observed"
            for key,field in (("source-port","source_port"),("destination-port","destination_port")):
                if key not in transport:
                    continue
                clause=port_clause(transport[key])
                row[field]={"state":"literal_observed",**clause} if clause is not None else {"state":"unqualified","shape":port_clause_shape(transport[key]),"captured_fields":captured_port_fields(transport[key])}
                if clause is None:
                    preview=conditional_single_port(transport[key])
                    if preview is not None:
                        row[field]["conditional_single_port"]=preview
                    state="port_clause_unqualified"
            if "established" in transport:
                if kind=="RULE_TCP" and type(transport["established"]) is bool:
                    row["established"]=transport["established"]
                else:
                    state="additional_transport_fields"
            if set(transport)-{"source-port","destination-port","established"} or set(header)-{"protocol"}:
                state="additional_transport_fields"
            if state=="literal_clauses_observed" and all(row[k]["state"]=="not_specified" for k in ("source_port","destination_port")):
                state="transport_without_port_clauses"
        row["status"]=state
        result.append(row)
    return result


def transport_clause_relationships(rows, *, limit=1000, comparison_limit=50000):
    """Compare explicit transport components only, within one policy.

    Never substitute omitted ports, mix source/destination axes, infer
    ordering from positions, or claim a complete packet predicate.
    """
    qualified = [row for row in rows if row.get("status") == "literal_clauses_observed"]
    pairs = []
    comparisons = 0
    for index, left in enumerate(qualified):
        for right in qualified[index+1:]:
            if comparisons >= comparison_limit:
                return {"pairs": pairs, "truncated": True, "safe_to_apply": False}
            comparisons += 1
            if left["protocol"] != right["protocol"]:
                continue
            for axis in ("source_port", "destination_port"):
                a, b = left[axis], right[axis]
                if a["state"] != "literal_observed" or b["state"] != "literal_observed":
                    continue
                x = (a["min"], a.get("max", a["min"]))
                y = (b["min"], b.get("max", b["min"]))
                low, high = max(x[0], y[0]), min(x[1], y[1])
                if low > high:
                    continue
                if len(pairs) >= limit:
                    return {"pairs": pairs, "truncated": True, "safe_to_apply": False}
                relationship = ("equal_ports" if x == y else
                    "left_contains_right" if (low, high) == y else
                    "right_contains_left" if (low, high) == x else "partial_overlap")
                pairs.append({"left_index": left["rule_index"], "left_position": left["position"],
                              "right_index": right["rule_index"], "right_position": right["position"],
                              "axis": axis, "protocol": left["protocol"], "left_ports": list(x),
                              "right_ports": list(y), "intersection": [low, high],
                              "relationship": relationship, "complete_rule_match_verified": False})
    return {"pairs": pairs, "truncated": False, "safe_to_apply": False}
