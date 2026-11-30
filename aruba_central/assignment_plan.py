"""Review a proposed set of Library assignment targets using private capture evidence."""
from collections import defaultdict
from .central_tool import canonical, profile_body
from .consolidation import placement_index
from .inheritance_review import ATOMIC
from .scope_evidence import assignment_identity


def destination_definition_review(bundle, persona, module, identity, expected, sid, records):
    """Check committed destination definitions, independently of effective recipients.

    A matching local body does not prove an assignment can coexist with it.
    Existing alternate atomic identities are retained for engineering review.
    """
    from .standard_evidence import conflicting_profiles
    view = records[0].get("local_view", {}) if len(records) == 1 else {}
    if view.get("pagination_status") not in (None, "complete", "pagination_exhausted"):
        view = {**view, "count_confirmed": False}
    profiles = view.get("profiles", {}) if view.get("status") == "list_parsed" else {}
    counted = view.get("status") == "list_parsed" and view.get("count_confirmed") is True
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {}).get(sid, {}).get(module, {})
    positives = {name for name, sides in direct.items()
                 if sides.get("local", {}).get("status") == "identity_observed"
                 and isinstance(sides["local"].get("profile"), dict)}
    relevant = {identity}
    if module in ATOMIC:
        relevant.update(profiles)
        relevant.update(positives)
    conflicts = conflicting_profiles(bundle, persona, module, sid, view, relevant, side="local")
    observations = []
    for name in sorted(relevant):
        raw = profiles.get(name)
        body = profile_body(raw) if isinstance(raw, dict) else None
        individual = direct.get(name, {}).get("local", {})
        direct_body = profile_body(individual["profile"]) if name in positives else None
        if name in conflicts:
            state = "individual_evidence_conflict"
        elif len(records) > 1:
            state = "ambiguous_collection"
        elif body is not None:
            if name != identity:
                state = "other_atomic_identity_observed"
            else:
                state = "matching_local_body" if canonical(body) == canonical(expected) else "different_local_body"
        elif name in positives:
            state = "individual_only"
        elif name in profiles:
            state = "unqualified"
        else:
            state = "count_confirmed_absent" if counted else "unqualified"
        observations.append({"identity": name, "state": state, "collection_body": body,
                             "individual_body": direct_body, "conflict": conflicts.get(name)})
    return {"collection_status": view.get("status", "not_collected"), "count_confirmed": counted,
            "collection_records": len(records), "observations": observations,
            "atomic_cardinality_unverified": module in ATOMIC and not counted,
            "coexistence_verified": False, "safe_to_apply": False}


def assignment_plan_preview(bundle, persona, module, identity, targets):
    if persona not in bundle["results"]:
        raise ValueError("Unknown device function")
    if not isinstance(targets, (list, tuple)) or not 1 <= len(targets) <= 100 or len(set(targets)) != len(targets):
        raise ValueError("Select one to 100 distinct destination scopes")
    entry = bundle["results"][persona]
    memberships, scopes, names, recipient_sets = placement_index(entry["scopes"])
    if any(sid not in scopes or scopes[sid]["kind"] not in ("global", "collection", "site", "group", "device")
           for sid in targets):
        raise ValueError("Unknown or unsupported destination scope")
    library = bundle.get("library") or {}
    collection = library.get("modules", {}).get(module, {})
    profile = collection.get("profiles", {}).get(identity) if collection.get("status") == "list_parsed" else None
    if not isinstance(profile, dict):
        raise ValueError("Select an observed structured Library profile")
    expected = profile_body(profile)
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {})
    lib_direct = direct.get("Library", {}).get("", {}).get(module, {}).get(identity, {}).get("library", {})
    library_conflict = (lib_direct.get("status") == "identity_observed" and
                        isinstance(lib_direct.get("profile"), dict) and
                        canonical(expected) != canonical(profile_body(lib_direct["profile"])))
    exact_scopes = set()
    existing_devices, existing_unknown = set(), set()
    existing_placements = defaultdict(list)
    unresolved = []
    invalid_records = 0
    seen = set()
    variants = defaultdict(set)
    for row in (library.get("assignments") or {}).get("rows", []):
        selector = assignment_identity(row)
        if selector is None:
            invalid_records += 1
            continue
        sid, function, resource, name = selector
        if function != persona or resource != module or (name != identity and module not in ATOMIC):
            continue
        variants[selector].add(canonical(row))
        if selector in seen:
            continue
        seen.add(selector)
        if name == identity:
            exact_scopes.add(sid)
        if sid not in recipient_sets or scopes[sid]["kind"] not in ("global", "collection", "site", "group", "device"):
            unresolved.append({"scope": sid, "identity": name})
            continue
        known, unknown = recipient_sets[sid]
        if name == identity:
            existing_devices.update(known)
            existing_unknown.update(unknown)
        for device in known:
            existing_placements[device].append({"scope": sid, "identity": name})
    conflicting_assignments = [list(selector) for selector,bodies in sorted(variants.items()) if len(bodies)>1]
    target_rows = []
    recipient_targets = defaultdict(list)
    unknown_members = set()
    for sid in sorted(targets):
        known, unknown = recipient_sets[sid]
        unknown_members.update(unknown)
        for device in known:
            recipient_targets[device].append(sid)
        target_rows.append({"scope": sid, "name": names[sid], "kind": scopes[sid]["kind"],
                            "assignment_observed": sid in exact_scopes, "known_members": len(known),
                            "unknown_members": len(unknown)})
    module_data = entry["modules"].get(module, {})
    scope_rows = defaultdict(list)
    for row in module_data.get("scope_results", []):
        scope_rows[row["scope"]].append(row)
    for target in target_rows:
        target["local_definition_review"] = destination_definition_review(
            bundle, persona, module, identity, expected, target["scope"], scope_rows[target["scope"]])
    recipients = []
    signature = canonical(expected)
    for device, proposed in sorted(recipient_targets.items()):
        rows = scope_rows.get(device, [])
        view = rows[0].get("effective_view", {}) if len(rows) == 1 else {}
        actual = view.get("profiles", {}).get(identity) if view.get("status") == "list_parsed" else None
        counted = (view.get("status") == "list_parsed" and view.get("count_confirmed") is True
                   and view.get("pagination_status") in (None, "complete", "pagination_exhausted"))
        read = direct.get(persona, {}).get(device, {}).get(module, {}).get(identity, {}).get("effective", {})
        individual = read.get("profile") if read.get("status") == "identity_observed" else None
        conflict = isinstance(individual, dict) and (
            isinstance(actual, dict) and canonical(profile_body(actual)) != canonical(profile_body(individual))
            or actual is None and counted)
        if library_conflict or conflict:
            state = "individual_evidence_conflict"
        elif isinstance(actual, dict):
            state = "matching_body" if canonical(profile_body(actual)) == signature else "different_body"
        elif len(rows) > 1:
            state = "ambiguous_collection"
        elif isinstance(individual, dict):
            state = "individual_only"
        elif counted:
            state = "count_confirmed_absent"
        else:
            state = "unqualified"
        placements = existing_placements[device]
        recipients.append({"device": device, "name": names[device], "targets": proposed, "status": state,
                           "existing_placements": placements, "existing_same_profile_recipient": device in existing_devices,
                           "multiple_proposed_targets": len(proposed) > 1,
                           "other_atomic_profile_observed": any(p["identity"] != identity for p in placements),
                           "local_definition_review": destination_definition_review(
                               bundle, persona, module, identity, expected, device, rows)})
    from .assignment_dependencies import assignment_dependency_review
    dependencies = assignment_dependency_review(bundle, persona, module, identity, recipients)
    return {"persona": persona, "module": module, "identity": identity, "targets": target_rows,
            "dependencies": dependencies,
            "recipients": recipients, "unknown_members": sorted(unknown_members),
            "existing_same_profile_unknown": sorted(existing_unknown),
            "additional_observed_recipients": sorted(set(recipient_targets) - existing_devices),
            "unresolved_existing_placements": unresolved, "invalid_assignment_records": invalid_records,
            "conflicting_assignment_identities": conflicting_assignments,
            "library_individual_conflict": library_conflict,
            "module_scope_support_verified": False, "assignment_completeness": False,
            "effective_behavior_verified": False, "safe_to_apply": False}
