"""Compare explicit service definitions, not complete policy or packet behavior."""
from .central_tool import profile_body
from .policy_service_review import literal_service, protocol_only_service, service_shape, service_components
from .standard_evidence import conflicting_profiles, collection_count_qualified


def port_intersection(left, right):
    result = []
    i = j = 0
    while i < len(left) and j < len(right):
        a, b = left[i]
        c, d = right[j]
        low, high = max(a, c), min(b, d)
        if low <= high:
            result.append([low, high])
        if b <= d:
            i += 1
        if d <= b:
            j += 1
    return result


def service_overlap_review(bundle, persona, scope, *, limit=2000, comparison_limit=100000):
    if persona == "Library":
        if scope != "":
            raise ValueError("Library does not have a scope selector")
        view = (bundle.get("library") or {}).get("modules", {}).get("net-services", {})
    else:
        entry = bundle["results"].get(persona)
        if entry is None or scope not in {s["id"] for s in entry["scopes"]}:
            raise ValueError("Unknown service review context")
        records = [r for r in entry["modules"].get("net-services", {}).get("scope_results", []) if r["scope"] == scope]
        scope_count = sum(s["id"] == scope for s in entry["scopes"])
        view = ({"status":"ambiguous_scope"} if scope_count != 1 else
                {"status":"ambiguous_collection"} if len(records)>1 else
                records[0].get("effective_view", {}) if records else {})
    profiles = view.get("profiles", {}) if view.get("status") == "list_parsed" else {}
    conflicts = conflicting_profiles(bundle, persona, "net-services", scope, view,
                                    side="library" if persona == "Library" else "effective")
    side="library" if persona=="Library" else "effective"
    keyed=(bundle.get("keyed_profile_details") or {}).get("profiles",{}).get(persona,{}).get(scope,{}).get("net-services",{})
    independent={identity:entry[side]["profile"] for identity,entry in keyed.items()
                 if entry.get(side,{}).get("status")=="identity_observed" and isinstance(entry[side].get("profile"),dict)}
    definitions = []
    literal = []
    protocols = []
    for identity in sorted(set(profiles) | set(conflicts) | set(independent)):
        raw = profiles.get(identity)
        body = profile_body(raw) if isinstance(raw, dict) else None
        row = {"identity": identity, "shape": service_shape(body), "components": service_components(body)}
        if identity in conflicts:
            row.update(status="individual_conflict", conflict=conflicts[identity])
        elif identity in independent and body is None:
            row.update(status="individual_only",individual_definition=profile_body(independent[identity]))
        elif body is None:
            row["status"] = "unqualified"
        elif (ports := literal_service(body)) is not None:
            row.update(status="literal_ports", literal=ports)
            literal.append(row)
        elif (protocol := protocol_only_service(body)) is not None:
            row.update(status="protocol_only", protocol=protocol)
            protocols.append(row)
        else:
            row["status"] = "unqualified"
        definitions.append(row)
    pairs = []
    comparisons = 0
    truncated = False
    for i, left in enumerate(literal):
        for right in literal[i+1:]:
            if comparisons >= comparison_limit:
                truncated = True
                break
            comparisons += 1
            if left["literal"]["protocol"] != right["literal"]["protocol"]:
                continue
            a, b = left["literal"]["port_ranges"], right["literal"]["port_ranges"]
            common = port_intersection(a, b)
            if not common:
                continue
            if len(pairs) >= limit:
                truncated = True
                break
            relation = ("equal_explicit_ports" if a == b else "left_contains_right" if common == b
                        else "right_contains_left" if common == a else "partial_overlap")
            pairs.append({"left": left["identity"], "right": right["identity"], "protocol": left["literal"]["protocol"],
                          "left_ports": a, "right_ports": b, "common_ports": common, "relationship": relation})
        if truncated:
            break
    protocol_pairs=[]
    protocol_comparisons=0
    protocol_truncated=False
    for i,left in enumerate(protocols):
        for right in protocols[i+1:]:
            if protocol_comparisons>=comparison_limit:
                protocol_truncated=True
                break
            protocol_comparisons+=1
            if left["protocol"]!=right["protocol"]:
                continue
            if len(protocol_pairs)>=limit:
                protocol_truncated=True
                break
            protocol_pairs.append({"left":left["identity"],"right":right["identity"],
                                   "ip_protocol_number":left["protocol"]["ip_protocol_number"],
                                   "relationship":"equal_explicit_protocol",
                                   "behavior_verified":False})
        if protocol_truncated:
            break
    return {"definitions": definitions, "pairs": pairs, "comparisons": comparisons, "truncated": truncated,
            "protocol_pairs":protocol_pairs,"protocol_comparisons":protocol_comparisons,"protocol_truncated":protocol_truncated,
            "collection_status": view.get("status", "not_collected"),
            "count_confirmed": collection_count_qualified(view),
            "complete": False, "safe_to_apply": False}
