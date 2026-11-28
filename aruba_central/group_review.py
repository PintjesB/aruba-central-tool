"""Captured device-group membership and change-impact review, never execution."""
from collections import Counter
from .central_tool import canonical, profile_body
from .consolidation import scope_memberships


def group_inventory(bundle, persona):
    entry = bundle["results"][persona]
    membership = scope_memberships(entry["scopes"])
    groups = {s["id"]: s for s in entry["scopes"] if s["kind"] == "group"}
    devices = {s["id"]: s for s in entry["scopes"] if s["kind"] == "device"}
    unknown = sorted(d for d, m in membership.items() if m["group"] is None)
    return {"groups": groups, "devices": devices, "membership": membership,
            "unknown": unknown,
            "members": {g: sorted(d for d, m in membership.items() if m["group"] == g) for g in groups},
            "complete": False, "safe_to_apply": False}


def rename_review(bundle, persona, group, proposed):
    inventory = group_inventory(bundle, persona)
    current = inventory["groups"][group]
    if not isinstance(proposed, str) or not proposed.strip() or len(proposed) > 128 or any(
            ord(c) < 32 or ord(c) == 127 for c in proposed):
        raise ValueError("Enter a nonempty proposed name (maximum 128 characters)")
    names, conflicts = set(), set()
    for entry in bundle["results"].values():
        for scope in entry["scopes"]:
            if scope["kind"] != "group" or not isinstance(scope.get("name"), str):
                continue
            if scope["id"] == group:
                names.add(scope["name"])
            elif scope["name"].casefold() == proposed.casefold():
                conflicts.add((scope["id"], scope["name"]))
    return {"current": current.get("name"), "proposed": proposed,
            "observed_names": sorted(names), "conflicts": sorted(conflicts),
            "observed_name_unchanged": proposed == current.get("name"),
            "name_availability_verified": False, "safe_to_apply": False}


def group_move_review(bundle, persona, device, target):
    inventory = group_inventory(bundle, persona)
    if device not in inventory["devices"] or target not in inventory["groups"]:
        raise ValueError("Select a captured device and destination group in the same function")
    source = inventory["membership"][device]["group"]
    result = {"device": device, "source": source, "target": target,
              "known_target_members": inventory["members"][target],
              "unknown_membership": inventory["unknown"],
              "modules": [], "assignments": [], "assignment_completeness": False,
              "effective_behavior_verified": False, "safe_to_apply": False}
    if source is None or source == target:
        result["status"] = "source_unresolved" if source is None else "same_group"
        return result
    result["status"] = "captured_group_comparison"
    entry = bundle["results"][persona]
    for module, data in sorted(entry["modules"].items()):
        if data.get("device_scope_only"):
            continue
        records = {sid: [row for row in data["scope_results"] if row["scope"] == sid]
                   for sid in (source, target)}
        for view in ("local", "effective"):
            captures = [records[sid][0].get(view + "_view", {}) if len(records[sid]) == 1 else {}
                        for sid in (source, target)]
            profiles = [v.get("profiles", {}) if v.get("status") == "list_parsed" else {} for v in captures]
            counted = [v.get("status") == "list_parsed" and v.get("count_confirmed") is True
                       and v.get("pagination_status") in (None, "complete", "pagination_exhausted") for v in captures]
            identities = []
            for identity in sorted(profiles[0].keys() | profiles[1].keys()):
                left, right = [p.get(identity) for p in profiles]
                if isinstance(left, dict) and isinstance(right, dict):
                    state = "matching" if canonical(profile_body(left)) == canonical(profile_body(right)) else "different"
                elif isinstance(left, dict):
                    state = "source_only" if counted[1] else "unqualified"
                elif isinstance(right, dict):
                    state = "target_only" if counted[0] else "unqualified"
                else:
                    state = "unqualified"
                identities.append({"identity": identity, "state": state})
            result["modules"].append({"module": module, "view": view, "counts": dict(Counter(
                row["state"] for row in identities)), "identities": identities,
                "count_confirmed": all(counted), "source_status": captures[0].get("status", "not_collected"),
                "target_status": captures[1].get("status", "not_collected")})
    assignments = (bundle.get("library") or {}).get("assignments") or {}
    groups = {source: set(), target: set()}
    for row in assignments.get("rows", []):
        if not isinstance(row, dict) or row.get("device-function") != persona:
            continue
        scope = str(row.get("scope-id", ""))
        module, identity = row.get("profile-type"), row.get("profile-instance")
        if scope in groups and isinstance(module, str) and type(identity) in (str, int):
            groups[scope].add((module, str(identity)))
    for module, identity in sorted(groups[source] | groups[target]):
        state = ("both_observed" if (module, identity) in groups[source] and (module, identity) in groups[target]
                 else "source_observed_only" if (module, identity) in groups[source] else "target_observed_only")
        result["assignments"].append({"module": module, "identity": identity, "state": state})
    return result
