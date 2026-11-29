"""Evidence for named service definitions, not qualified packet predicates.

HPE documents named IP protocol identities, explicit port lists and port-range
operators: https://developer.arubanetworks.com/new-central-config/reference/createnetservicesnetservicebyid
ALG and proxy options affect interpretation and are not flattened.
"""
from .central_tool import profile_body, canonical
from .standard_evidence import conflicting_profiles

SERVICE_STATES=("literal_service_observed","protocol_only_observed","service_schema_unqualified","service_reference_shape_unqualified",
                "service_view_unqualified","service_not_observed","service_collection_incomplete",
                "service_individual_conflict")


def literal_service(body):
    if set(body)-{"name","description","protocol","ports","port-range","http-proxy","https-proxy"}:
        return None
    if any(key in body and body[key] is not False for key in ("http-proxy","https-proxy")):
        return None
    protocol=body.get("protocol")
    if type(protocol) not in (str,int):
        return None
    if protocol in ("IP_TCP",6):
        kind="tcp"
    elif protocol in ("IP_UDP",17):
        kind="udp"
    else:
        return None
    def valid(port):
        return type(port) is int and 0<=port<=65535
    if "ports" in body and "port-range" not in body:
        ports=body["ports"]
        if not isinstance(ports,list) or not ports or not all(valid(p) for p in ports):
            return None
        ranges=[(p,p) for p in sorted(set(ports))]
    elif "port-range" in body and "ports" not in body:
        spec=body["port-range"]
        if not isinstance(spec,dict) or not valid(spec.get("min")):
            return None
        if set(spec) in ({"operator","min"},{"operator","min","max"}) and spec["operator"]=="COMPARISON_EQ" and ("max" not in spec or valid(spec["max"])):
            # HPE explicitly documents that only min is used for EQ.
            # Retain the complete original definition in private evidence.
            ranges=[(spec["min"],spec["min"])]
        elif set(spec)=={"operator","min","max"} and spec["operator"]=="COMPARISON_RANGE" and valid(spec["max"]) and spec["min"]<=spec["max"]:
            ranges=[(spec["min"],spec["max"])]
        else:
            return None
    else:
        return None
    merged=[]
    for low,high in ranges:
        if merged and low<=merged[-1][1]+1:
            merged[-1][1]=max(merged[-1][1],high)
        else:
            merged.append([low,high])
    return {"protocol":kind,"port_ranges":merged}


def protocol_only_service(body):
    """Explicit numeric IP protocol definition, not a full rule predicate."""
    if not isinstance(body,dict) or set(body)-{"name","description","protocol","http-proxy","https-proxy"}:
        return None
    if any(k in body and body[k] is not False for k in ("http-proxy","https-proxy")):
        return None
    protocol=body.get("protocol")
    if type(protocol) is int and 0<=protocol<=255 and protocol not in (6,17):
        return {"ip_protocol_number":protocol}
    return None


def conditional_service_port(body):
    """A separate hypothetical EQ interpretation of the exact min-only shape."""
    from .policy_transport_review import conditional_single_port
    if not isinstance(body,dict) or set(body)-{"name","description","protocol","port-range","http-proxy","https-proxy"}:
        return None
    if any(k in body and body[k] is not False for k in ("http-proxy","https-proxy")):
        return None
    protocol=body.get("protocol")
    if type(protocol) not in (str,int) or protocol not in ("IP_TCP",6,"IP_UDP",17):
        return None
    preview=conditional_single_port(body.get("port-range"))
    return {"protocol":"tcp" if protocol in ("IP_TCP",6) else "udp",**preview} if preview else None


def service_shape(body):
    """Fixed public schema categories; never emit service values or names."""
    if not isinstance(body,dict):
        return "invalid_body"
    if "alg-service" in body or "alg-config" in body:
        return "alg_configuration"
    if any(k in body and body[k] is not False for k in ("http-proxy","https-proxy")):
        return "proxy_configuration"
    if set(body)-{"name","description","protocol","ports","port-range","http-proxy","https-proxy"}:
        return "additional_fields"
    protocol=body.get("protocol")
    if type(protocol) not in (str,int) or protocol not in ("IP_TCP","IP_UDP",6,17):
        return "non_tcp_udp_or_missing_protocol"
    if "ports" in body and "port-range" in body:
        return "conflicting_port_forms"
    if "ports" not in body and "port-range" not in body:
        return "no_port_clause"
    if "ports" in body:
        return "port_list"
    spec=body["port-range"]
    if not isinstance(spec,dict):
        return "invalid_port_range"
    if set(spec)-{"operator","min","max"}:
        return "additional_range_fields"
    if "operator" not in spec:
        return "missing_operator"
    if spec.get("operator")=="COMPARISON_EQ":
        return "eq_with_max" if "max" in spec else "eq_without_max"
    if spec.get("operator")=="COMPARISON_RANGE":
        return "range"
    return "other_operator"


SERVICE_SHAPES=("invalid_body","alg_configuration","proxy_configuration","additional_fields",
                "non_tcp_udp_or_missing_protocol","conflicting_port_forms","no_port_clause","port_list",
                "invalid_port_range","additional_range_fields","missing_operator","eq_with_max","eq_without_max","range","other_operator")


ALG_TYPES=("DHCP","DNS","FACETIME","FTP","H323","ICMP","JABBER","MSRPC","NOE","RTSP","SCCP","SIP","SIPS","SUNRPC","SVP","TFTP","VOCERA")


def service_components(body):
    """Present explicit components even when full service interpretation fails.

    Documented ALG names and numeric protocol identifiers are independent
    evidence, not a complete service match. Do not infer omitted protocols
    (including ICMP ALG) or omitted comparison operators.
    """
    if not isinstance(body,dict):
        return {}
    result={}
    protocol=body.get("protocol")
    if type(protocol) is int and 0<=protocol<=255:
        result["ip_protocol_number"]=protocol
    elif protocol in ("IP_TCP","IP_UDP"):
        result["ip_protocol_number"]=6 if protocol=="IP_TCP" else 17
    if isinstance(body.get("alg-service"),str) and body["alg-service"] in ALG_TYPES:
        result["documented_alg"]=body["alg-service"]
    if "alg-config" in body:
        result["alg_configuration_present"]=True
    for key in ("http-proxy","https-proxy"):
        if type(body.get(key)) is bool:
            result[key]=body[key]
    from .policy_transport_review import captured_port_fields
    if "port-range" in body:
        result["captured_port_fields"]=captured_port_fields(body["port-range"])
    return result


def grouped_service_evidence(evidence):
    """Losslessly group exact rule evidence lists across captured locations."""
    groups={}
    for entry in evidence:
        key=canonical(entry["references"])
        group=groups.setdefault(key,{"locations":[],"references":entry["references"]})
        group["locations"].append(entry["location"])
    return list(groups.values())


def service_references(body):
    sec=body.get("security-policy")
    if not isinstance(sec,dict) or not isinstance(sec.get("policy-rule"),list):
        return []
    refs=[]
    for index,rule in enumerate(sec["policy-rule"]):
        if not isinstance(rule,dict) or not isinstance(rule.get("condition"),dict):
            continue
        condition=rule["condition"]
        if "services" not in condition:
            continue
        services=condition["services"]
        name=services.get("net-service") if isinstance(services,dict) else None
        refs.append({"rule_index":index,"position":rule.get("position"),
                     "service":name if isinstance(name,str) and name.strip() else None})
    return refs


def service_evidence(bundle,persona,scope,body,view):
    refs=service_references(body)
    if not refs:
        return []
    library=persona=="Library"
    from .standard_evidence import collection_count_qualified
    conflicts=conflicting_profiles(bundle,persona,"net-services",scope,view,side="library" if library else "effective")
    for row in refs:
        name=row["service"]
        if name is None:
            state="service_reference_shape_unqualified"
        elif name in conflicts:
            state="service_individual_conflict"
            row["individual_conflict"]=conflicts[name]
        elif view.get("status")!="list_parsed":
            state="service_view_unqualified"
        elif name not in view.get("profiles",{}):
            state="service_not_observed" if collection_count_qualified(view) else "service_collection_incomplete"
        else:
            raw=view["profiles"][name]
            literal=literal_service(profile_body(raw)) if isinstance(raw,dict) else None
            protocol_only=protocol_only_service(profile_body(raw) if isinstance(raw,dict) else None)
            state="literal_service_observed" if literal is not None else "protocol_only_observed" if protocol_only is not None else "service_schema_unqualified"
            row["definition"]=raw
            row["definition_shape"]=service_shape(profile_body(raw) if isinstance(raw,dict) else None)
            row["captured_components"]=service_components(profile_body(raw) if isinstance(raw,dict) else None)
            if literal is not None:
                row["literal_service"]=literal
            if protocol_only is not None:
                row["protocol_only"]=protocol_only
            preview=conditional_service_port(profile_body(raw) if isinstance(raw,dict) else None)
            if preview is not None:
                row["conditional_single_port"]=preview
        row["status"]=state
        row["context"]="library_definition" if library else "same_effective_scope"
        row["safe_to_apply"]=False
    return refs


def service_component_relationships(references, *, limit=1000, comparison_limit=50000):
    """Compare qualified named service components, not entire rule predicates.

    Compare references from one captured policy/location only. Positions are
    labels, and captured rule indices remain distinct even if order is unknown.
    Unknown operators, proxies, ALG, contradictory bodies and protocol-only
    services never participate in port-set comparison.
    """
    from .service_overlap_review import port_intersection
    qualified = [r for r in references if r.get("status")=="literal_service_observed"
                 and r.get("literal_service") is not None]
    pairs=[]
    comparisons=0
    truncated=False
    for i,left in enumerate(qualified):
        a=left["literal_service"]
        for right in qualified[i+1:]:
            if comparisons>=comparison_limit:
                truncated=True
                break
            comparisons+=1
            b=right["literal_service"]
            if a["protocol"]!=b["protocol"]:
                continue
            common=port_intersection(a["port_ranges"],b["port_ranges"])
            if not common:
                continue
            if len(pairs)>=limit:
                truncated=True
                break
            relation=("equal_ports" if a["port_ranges"]==b["port_ranges"] else
                      "left_contains_right" if common==b["port_ranges"] else
                      "right_contains_left" if common==a["port_ranges"] else "partial_overlap")
            pairs.append({"left_index":left["rule_index"],"left_position":left["position"],
                          "left_service":left["service"],"right_index":right["rule_index"],
                          "right_position":right["position"],"right_service":right["service"],
                          "protocol":a["protocol"],"left_ports":a["port_ranges"],
                          "right_ports":b["port_ranges"],"intersection":common,
                          "relationship":relation,"complete_rule_match_verified":False})
        if truncated:
            break
    return {"pairs":pairs,"qualified_references":len(qualified),"comparisons":comparisons,
            "truncated":truncated,"safe_to_apply":False}


def protocol_reference_relationships(references,*,limit=1000,comparison_limit=50000):
    """Compare only explicit protocol-only references within a captured policy context."""
    qualified=[r for r in references if r.get("status")=="protocol_only_observed" and
               isinstance(r.get("protocol_only"),dict) and
               type(r["protocol_only"].get("ip_protocol_number")) is int]
    pairs=[]
    comparisons=0
    def result(truncated):
        return {"pairs":pairs,"qualified_references":len(qualified),"comparisons":comparisons,
                "truncated":truncated,"safe_to_apply":False}
    for i,left in enumerate(qualified):
        for right in qualified[i+1:]:
            if comparisons>=comparison_limit:
                return result(True)
            comparisons+=1
            if left["protocol_only"]!=right["protocol_only"]:
                continue
            if len(pairs)>=limit:
                return result(True)
            pairs.append({"left_index":left["rule_index"],"right_index":right["rule_index"],
                          "left_position":left["position"],"right_position":right["position"],
                          "left_service":left["service"],"right_service":right["service"],
                          "ip_protocol_number":left["protocol_only"]["ip_protocol_number"],
                          "relationship":"equal_explicit_protocol","complete_rule_match_verified":False})
    return result(False)
