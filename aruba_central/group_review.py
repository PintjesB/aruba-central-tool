"""Captured device-group membership and change-impact review, never execution."""
from collections import Counter
from .central_tool import canonical, profile_body
from .consolidation import scope_memberships
from .standard_evidence import conflicting_profiles


def group_inventory(bundle, persona):
    entry = bundle["results"][persona]
    membership = scope_memberships(entry["scopes"])
    counts=Counter(s["id"] for s in entry["scopes"])
    groups = {s["id"]: s for s in entry["scopes"] if s["kind"] == "group" and counts[s["id"]]==1}
    devices = {s["id"]: s if counts[s["id"]]==1 else {"id":s["id"],"kind":"device","name":s["id"]} for s in entry["scopes"] if s["kind"] == "device"}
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


def qualified_capture(view):
    if view.get("pagination_status") not in (None, "complete", "pagination_exhausted"):
        return {**view, "count_confirmed": False}
    return view


def device_profile_evidence(bundle, persona, module, device, records, identities):
    """Preserve saved and effective evidence independently of group comparison."""
    ambiguous=sum(s["id"]==device for s in bundle["results"][persona]["scopes"])!=1
    views = {side: qualified_capture(records[0].get(side + "_view", {})) if len(records) == 1 else {}
             for side in ("local", "effective")}
    conflicts = {side: conflicting_profiles(bundle, persona, module, device, view, identities, side=side)
                 for side, view in views.items()}
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {}).get(device, {}).get(module, {})
    output = {}
    for identity in sorted(identities):
        evidence = {}
        for side, view in views.items():
            raw = view.get("profiles", {}).get(identity) if view.get("status") == "list_parsed" else None
            read = direct.get(identity, {}).get(side, {})
            individual = read.get("profile") if read.get("status") == "identity_observed" else None
            state = ("ambiguous_scope" if ambiguous else "individual_conflict" if identity in conflicts[side] else "ambiguous_collection" if len(records) > 1
                     else "observed" if isinstance(raw, dict) else "individual_only" if isinstance(individual, dict)
                     else "count_confirmed_absent" if identity not in view.get("profiles",{}) and view.get("status") == "list_parsed" and view.get("count_confirmed") is True
                     else "unqualified")
            evidence[side] = {"state": state, "collection_body": profile_body(raw) if isinstance(raw, dict) else None,
                              "annotations": raw.get("@") if isinstance(raw, dict) else None,
                              "individual_body": profile_body(individual) if isinstance(individual, dict) else None}
        output[identity] = evidence
    return output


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
                   for sid in (source, target, device)}
        for view in ("local", "effective"):
            captures = [qualified_capture(records[sid][0].get(view + "_view", {})) if len(records[sid]) == 1 else {}
                        for sid in (source, target)]
            profiles = [v.get("profiles", {}) if v.get("status") == "list_parsed" else {} for v in captures]
            counted = [v.get("status") == "list_parsed" and v.get("count_confirmed") is True
                       and v.get("pagination_status") in (None, "complete", "pagination_exhausted") for v in captures]
            conflicts = [conflicting_profiles(bundle, persona, module, sid, capture, side=view)
                         for sid, capture in zip((source, target), captures)]
            direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {})
            direct_positive = [{identity for identity, sides in direct.get(sid, {}).get(module, {}).items()
                                if sides.get(view, {}).get("status") == "identity_observed"
                                and isinstance(sides[view].get("profile"), dict)}
                               for sid in (source, target)]
            identities = []
            group_identities = profiles[0].keys() | profiles[1].keys() | direct_positive[0] | direct_positive[1]
            context = device_profile_evidence(bundle, persona, module, device, records[device], group_identities)
            for identity in sorted(group_identities):
                left, right = [p.get(identity) for p in profiles]
                evidence_conflicts = [sid for sid, conflict in zip((source, target), conflicts) if identity in conflict]
                if evidence_conflicts:
                    state = "individual_evidence_conflict"
                elif isinstance(left, dict) and isinstance(right, dict):
                    state = "matching" if canonical(profile_body(left)) == canonical(profile_body(right)) else "different"
                elif isinstance(left, dict):
                    state = "source_only" if counted[1] and identity not in direct_positive[1] else "unqualified"
                elif isinstance(right, dict):
                    state = "target_only" if counted[0] and identity not in direct_positive[0] else "unqualified"
                else:
                    state = "unqualified"
                device_context = context[identity]
                # Compare positive current device evidence with each observed group
                # body. Never compute a resulting effective profile or override winner.
                relations = {}
                for side, raw, sid in zip(("source_group", "destination_group"), (left, right), (source, target)):
                    actual = device_context[view]
                    relations[side] = ("matching_body" if canonical(actual["collection_body"]) == canonical(profile_body(raw)) else "different_body") if actual["state"] == "observed" and isinstance(raw, dict) and sid not in evidence_conflicts else "unqualified"
                identities.append({"identity": identity, "state": state,
                                   "device_context": device_context, "device_group_comparison": relations,
                                   "conflicting_scopes": evidence_conflicts,
                                   "individual_only_scopes": [sid for sid, positive, collection in zip(
                                       (source, target), direct_positive, profiles) if identity in positive and identity not in collection]})
            relevant = [row for row in identities if row["state"] != "matching"]
            device_counts = Counter(row["device_context"]["local"]["state"] for row in relevant)
            result["modules"].append({"module": module, "view": view, "device_local_evidence_counts": dict(device_counts), "counts": dict(Counter(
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
