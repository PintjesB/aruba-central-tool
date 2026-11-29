"""Compare explicit service definitions, not complete policy or packet behavior."""
from .central_tool import profile_body
from .policy_service_review import literal_service, protocol_only_service, service_shape, service_components
from .standard_evidence import conflicting_profiles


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
        view = records[0].get("effective_view", {}) if len(records) == 1 else {}
    profiles = view.get("profiles", {}) if view.get("status") == "list_parsed" else {}
    conflicts = conflicting_profiles(bundle, persona, "net-services", scope, view,
                                    side="library" if persona == "Library" else "effective")
    definitions = []
    literal = []
    for identity in sorted(set(profiles) | set(conflicts)):
        raw = profiles.get(identity)
        body = profile_body(raw) if isinstance(raw, dict) else None
        row = {"identity": identity, "shape": service_shape(body), "components": service_components(body)}
        if identity in conflicts:
            row.update(status="individual_conflict", conflict=conflicts[identity])
        elif body is None:
            row["status"] = "unqualified"
        elif (ports := literal_service(body)) is not None:
            row.update(status="literal_ports", literal=ports)
            literal.append(row)
        elif (protocol := protocol_only_service(body)) is not None:
            row.update(status="protocol_only", protocol=protocol)
        else:
            row["status"] = "unqualified"
        definitions.append(row)
    pairs = []
    comparisons = 0
    truncated = False
    for i, left in enumerate(literal):
        for right in literal[i+1:]:
            if left["literal"]["protocol"] != right["literal"]["protocol"]:
                continue
            if comparisons >= comparison_limit:
                truncated = True
                break
            comparisons += 1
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
    return {"definitions": definitions, "pairs": pairs, "comparisons": comparisons, "truncated": truncated,
            "collection_status": view.get("status", "not_collected"),
            "count_confirmed": view.get("status") == "list_parsed" and view.get("count_confirmed") is True
                               and view.get("pagination_status") in (None, "complete", "pagination_exhausted"),
            "complete": False, "safe_to_apply": False}
