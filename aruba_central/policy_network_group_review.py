"""Review documented netdestination fields without interpreting packet match sets.

https://developer.arubanetworks.com/new-central-config/reference/updatenetgroupsnetgroupbyid
https://developer.arubanetworks.com/new-central-config/reference/readnetgroups
"""
from .advanced_review import explicit_references, target_reference_evidence
from .central_tool import canonical, profile_body
from .standard_evidence import conflicting_profiles

NETWORK_GROUP_STATES = ("chain_observed", "exclusion_cycle", "reference_unqualified",
                        "target_not_observed", "target_unqualified", "individual_evidence_conflict",
                        "exclusion_unqualified", "chain_limit")


def group_components(body):
    family = body.get("netdestination-type")
    items = body.get("items")
    return {"family": family if family in ("IPV4_ONLY", "IPV6_ONLY", "IPV4_IPV6_MIXED") else "unqualified",
            "invert": body["invert"] if type(body.get("invert")) is bool else None,
            "invert_returned": "invert" in body,
            "item_count": len(items) if isinstance(items, list) else None,
            "items_are_objects": isinstance(items, list) and all(isinstance(item, dict) for item in items),
            "preemptive_failover": body["preemptive-failover"] if type(body.get("preemptive-failover")) is bool else None,
            "additional_fields": sorted(set(body) - {"name", "description", "netdestination-type",
                                                     "invert", "exclude", "items", "preemptive-failover"})}


def network_group_evidence(bundle, persona, scope, body, view, *, limit=100):
    """Trace literal exclude identities only, in one collection context."""
    if view.get("pagination_status") not in (None, "complete", "pagination_exhausted"):
        view = {**view, "count_confirmed": False}
    profiles = view.get("profiles", {}) if view.get("status") == "list_parsed" else {}
    side = "library" if persona == "Library" else "effective"
    conflicts = conflicting_profiles(bundle, persona, "net-groups", scope, view, side=side)
    refs = []
    for module, identity, path in explicit_references(body, module="policies"):
        if module != "net-groups":
            continue
        row = {"path": list(path), "group": identity, "chain": [], "safe_to_apply": False}
        current = identity
        seen = set()
        state = "chain_limit"
        for _ in range(limit):
            if current is None:
                state = "reference_unqualified"
                break
            if current in seen:
                state = "exclusion_cycle"
                row["cycle_at"] = current
                break
            if current in conflicts:
                state = "individual_evidence_conflict"
                row["conflicting_identity"] = current
                break
            status, reason = target_reference_evidence(view, current, definition=persona == "Library")
            profile = profiles.get(current)
            if not isinstance(profile, dict):
                state = "target_not_observed" if status == "not_observed" else "target_unqualified"
                row["unresolved_identity"] = current
                row["target_evidence"] = reason
                break
            seen.add(current)
            group = profile_body(profile)
            row["chain"].append({"identity": current, "components": group_components(group), "definition": group})
            if "exclude" not in group:
                state = "chain_observed"
                break
            if not isinstance(group["exclude"], str) or not group["exclude"].strip():
                state = "exclusion_unqualified"
                break
            current = group["exclude"]
        row.update(status=state, context="library_definition" if persona == "Library" else "same_effective_scope",
                   match_set_verified=False)
        refs.append(row)
    return refs


def grouped_network_group_evidence(evidence):
    """Deduplicate exact evidence, retain all location associations."""
    groups = {}
    for row in evidence:
        key = canonical(row["references"])
        group = groups.setdefault(key, {"references": row["references"], "locations": []})
        group["locations"].append(row["location"])
    return sorted(groups.values(), key=lambda group: -len(group["locations"]))
