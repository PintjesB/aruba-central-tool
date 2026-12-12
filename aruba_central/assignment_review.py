"""Review captured Library assignment recipients and conflicting scope definitions."""
from collections import Counter, defaultdict
from .central_tool import canonical, profile_body, field_differences, NETWORK_PERSONAS
from .consolidation import scope_memberships
from .inheritance_review import ATOMIC
from .scope_evidence import assignment_identity


def assignment_review(bundle, module_filter="", persona_filter="", identity_filter="", *,
                      profile_window=None, device_window=None):
    """Review assignments with optional profile and recipient windows for the matrix."""
    library = bundle.get("library") or {}
    collections = library.get("modules", {})
    assignment_view = library.get("assignments") or {}
    entries = bundle["results"]
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {})
    inventory = bundle.get("inventory")
    inventory_functions = {record["identity"].get("persona") for record in inventory
                           if isinstance(record, dict) and isinstance(record.get("identity"), dict)
                           and isinstance(record["identity"].get("persona"), str)} if isinstance(inventory, list) else set()
    unqualified = set(bundle.get("unqualified_personas") or [])
    def function_context(persona):
        if persona in entries:
            return "function_collected"
        if persona in unqualified:
            return "function_adapter_unqualified"
        if persona == "HYBRID_NAC":
            return "hybrid_nac_not_network_scope"
        if persona not in NETWORK_PERSONAS:
            return "function_outside_network_adapter"
        if persona in inventory_functions:
            return "function_in_inventory_not_collected"
        if not isinstance(inventory, list):
            return "function_inventory_unavailable"
        return "function_not_observed_in_inventory"
    keyed = defaultdict(list)
    for record in (bundle.get("keyed_assignment_details") or {}).get("records", []):
        if isinstance(record, dict):
            selector = assignment_identity(record.get("selector"))
            if selector is not None:
                keyed[selector].append(record)
    def count_confirmed(view):
        return (view.get("status") == "list_parsed" and view.get("count_confirmed") is True
                and view.get("pagination_status") in (None, "complete", "pagination_exhausted"))
    def contradiction(view, body, persona, sid, module, identity, kind):
        if view.get("status") != "list_parsed":
            return None
        read = direct.get(persona, {}).get(str(sid), {}).get(module, {}).get(identity, {}).get(kind, {})
        if read.get("status") != "identity_observed" or not isinstance(read.get("profile"), dict):
            return None
        individual = profile_body(read["profile"])
        if body is not None and canonical(body) != canonical(individual):
            return {"collection_state": "present", "collection_body": body, "individual_body": individual,
                    "differences": field_differences(body, individual)}
        if body is None and count_confirmed(view):
            return {"collection_state": "count_confirmed_absent", "individual_body": individual}
        return None
    scopes, memberships, views = {}, {}, {}
    scope_contexts = defaultdict(list)
    for function, entry in entries.items():
        for scope in entry["scopes"]:
            scope_contexts[str(scope["id"])].append({"persona":function,"kind":scope["kind"],
                                                    "name":scope.get("name") or str(scope["id"])})
    def index_persona(persona):
        if persona in scopes or persona not in entries:
            return
        entry = entries[persona]
        counts = Counter(s["id"] for s in entry["scopes"])
        scopes[persona] = {s["id"]: s if counts[s["id"]] == 1 else {"id":s["id"], "kind":"ambiguous_scope"} for s in entry["scopes"]}
        known, unknown = defaultdict(list), defaultdict(list)
        for device, membership in scope_memberships(entry["scopes"]).items():
            if scopes[persona][device]["kind"] == "device":
                known["device", device].append(device)
            for kind, ancestor in membership.items():
                if ancestor is None:
                    unknown[kind].append(device)
                else:
                    known[kind, ancestor].append(device)
        memberships[persona] = (known, unknown)
    # Group by exact assignment identity; repeated identical records are
    # harmless duplicates, but distinct bodies must never disappear silently.
    inventory_by_identity = defaultdict(list)
    for record in assignment_view.get("rows", []):
        key = assignment_identity(record)
        if key is not None:
            inventory_by_identity[key].append(record)
    seen = set()
    rows = []
    invalid = []
    overlaps = {}
    for a in assignment_view.get("rows", []):
        keys = ("profile-type", "profile-instance", "device-function", "scope-id")
        if assignment_identity(a) is None:
            invalid.append(a)
            continue
        module, identity, persona, sid = (str(a[k]) for k in keys)
        if module_filter and module != module_filter or persona_filter and persona != persona_filter or identity_filter and identity != identity_filter:
            continue
        if profile_window is not None and identity not in profile_window:
            continue
        key = (module, identity, persona, sid)
        if key in seen:
            continue
        seen.add(key)
        inventory_records=inventory_by_identity[(sid, persona, module, identity)]
        inventory_variants=len({canonical(record) for record in inventory_records})
        individual_records = keyed[(sid, persona, module, identity)]
        if len(individual_records) > 1:
            assignment_state = "multiple_observations"
        elif not individual_records:
            assignment_state = "not_collected"
        else:
            observation = individual_records[0]
            state = observation.get("status")
            assignment_state = ("body_difference_observed" if state == "identity_observed" and observation.get("body_matches_inventory") is False else
                                "identity_observed" if state == "identity_observed" else
                                "scope_only_observed" if state == "scope_only_observed" else "individual_read_unqualified")
        index_persona(persona)
        source = scopes.get(persona, {}).get(sid)
        # Other-function scope evidence is diagnostic only. Do not convert
        # a matching ID into a verified assignment or infer membership.
        other_contexts = [c for c in scope_contexts[sid] if c["persona"] != persona]
        ambiguous = bool(source and source["kind"] == "ambiguous_scope")
        scope_state = ("scope_identity_ambiguous" if ambiguous else "resolved" if source else
                       "function_not_collected" if persona not in entries else
                       "scope_observed_other_function" if other_contexts else
                       "scope_not_observed")
        lib = collections.get(module, {})
        expected = lib.get("profiles", {}).get(identity) if lib.get("status") == "list_parsed" else None
        known, unknown = [], []
        if source:
            kind = source["kind"]
            by_scope, by_unknown = memberships[persona]
            if ambiguous:
                unknown = sorted({device for devices in by_unknown.values() for device in devices} |
                                 {device for (k,_), devices in by_scope.items() if k == "device" for device in devices})
            else:
                known = by_scope.get((kind, sid), [])
                unknown = by_unknown.get(kind, [])
        view_key = (persona, module)
        if view_key not in views:
            data = entries.get(persona, {}).get("modules", {}).get(module, {})
            indexed = defaultdict(list)
            for record in data.get("scope_results", []):
                indexed[record["scope"]].append(record.get("effective_view", {}))
            views[view_key] = indexed
        expected_body = profile_body(expected) if expected is not None else None
        expected_signature = canonical(expected_body) if expected is not None else None
        library_conflict = contradiction(lib, expected_body, "Library", "", module, identity, "library")
        known_set, unknown_set = set(known), set(unknown)
        recipients = []
        devices = known + unknown
        if device_window is not None:
            devices = [device for device in devices if device in device_window]
        for device in devices:
            records = views[view_key].get(device, [])
            view = records[0] if len(records) == 1 else {}
            actual = view.get("profiles", {}).get(identity) if view.get("status") == "list_parsed" else None
            actual_body = profile_body(actual) if actual is not None else None
            comparable = expected is not None and actual is not None
            # The exact canonical comparison already establishes whether
            # recursive field comparison can return a non-empty result.
            same_body = comparable and canonical(actual_body) == expected_signature
            direct_conflict = contradiction(view, actual_body, persona, device, module, identity, "effective")
            read = direct.get(persona, {}).get(str(device), {}).get(module, {}).get(identity, {}).get("effective", {})
            individual_body = profile_body(read["profile"]) if read.get("status") == "identity_observed" and isinstance(read.get("profile"), dict) else None
            if device in unknown_set:
                state = "membership_unverified"
            elif library_conflict or direct_conflict:
                state = "individual_evidence_conflict"
            elif len(records) > 1:
                state = "ambiguous_collection"
            elif actual is None and individual_body is not None:
                state = "individual_only"
            elif expected is None or view.get("status") != "list_parsed":
                state = "unverified"
            elif actual is None:
                state = "not_visible" if count_confirmed(view) else "unverified"
            elif not same_body:
                state = "different_body"
            elif isinstance(actual.get("@"), dict) and actual["@"].get("aruba-annotation:object_type") == "SHARED":
                state = "matching_shared"
            else:
                state = "matching_source_unverified"
            recipient = {"scope": device, "device": scopes[persona][device].get("name") or device,
                         "status": state, "collection_records": len(records),
                         "collection_status": view.get("status", "not_collected"),
                         "count_confirmed": count_confirmed(view), "individual_status": read.get("status", "not_collected"),
                         "individual_body": individual_body,
                         "differences": field_differences(expected_body, actual_body)
                         if comparable and not same_body else []}
            if direct_conflict:
                recipient["individual_conflict"] = direct_conflict
            if module == "layer2-vlan" and device in known_set:
                from .vlan_operational_review import vlan_operational_review
                recipient["operational_vlan"] = vlan_operational_review(bundle, persona, device, identity)
            recipients.append(recipient)
            if device in known_set:
                overlap_key = (persona, device, module, "*" if module in ATOMIC else identity)
                overlaps.setdefault(overlap_key, []).append({"scope": sid, "identity": identity})
        row = {"module": module, "identity": identity, "persona": persona, "scope": sid,
                     "scope_name": source.get("name") or sid if source else sid, "scope_kind": source["kind"] if source else "unknown",
                     "library_present": expected is not None, "scope_resolved": source is not None and not ambiguous,
                     "scope_resolution":scope_state,"other_scope_contexts":other_contexts,
                     "function_context": function_context(persona),
                     "assignment_evidence_state": assignment_state, "individual_assignment_observations": individual_records,
                     "inventory_observation_count":len(inventory_records),
                     "inventory_body_variants":inventory_variants,
                     "inventory_body_conflict":inventory_variants>1,
                     "recipients": recipients, "known_count": len(known), "unknown_count": len(unknown)}
        if inventory_variants>1:
            row["conflicting_inventory_observations"]=inventory_records
        if library_conflict:
            row["library_individual_conflict"] = library_conflict
        rows.append(row)
    collisions = [{"persona": p, "device": d, "module": m, "identity": i, "assignments": a}
                  for (p, d, m, i), a in overlaps.items() if len(a) > 1]
    return {"rows": rows, "overlaps": collisions, "invalid_rows": invalid,
            "capture_status": assignment_view.get("status", "not_collected"), "complete": False, "safe_to_apply": False}


ASSIGNMENT_FILTERS = {
    "all": "All assignments", "attention": "Requires review",
    "scope_unresolved": "Unresolved assignment scope",
    "function_not_collected": "Assignment function not collected",
    "scope_observed_other_function": "Scope observed in another function",
    "scope_not_observed": "Scope not observed",
    "scope_identity_ambiguous": "Duplicate scope identity",
    "overlap": "Overlapping assignments",
    "assignment_identity_observed": "Individual assignment identity observed",
    "assignment_body_difference": "Individual assignment body differs",
    "inventory_body_conflict": "Conflicting assignment inventory bodies",
    "assignment_identity_unverified": "Individual assignment identity unverified",
    "library_unobserved": "Library definition not observed",
    "different_body": "Different effective settings",
    "individual_evidence_conflict": "Contradictory individual evidence",
    "not_visible": "Count-confirmed profile absence",
    "operational_not_observed": "Configured VLAN not observed in monitoring",
    "membership_unverified": "Unknown recipient membership",
    "unverified": "Unverified effective evidence",
    "individual_only": "Individual profile observed; collection unqualified",
    "ambiguous_collection": "Duplicate effective collection observations",
    "matching_source_unverified": "Matching body, source unverified",
    "matching_shared": "Matching shared profile observed",
    "no_recipients": "Resolved scope, no observed recipients",
}


def filter_assignment_review(report, module="", persona="", identity="", state="all", *, scope=""):
    """Filter cached review rows without discarding their overlap context.

    An atomic module may overlap across different profile names. Retain the
    complete collision when any selected assignment participates.
    """
    if state not in ASSIGNMENT_FILTERS:
        raise ValueError("Unknown assignment evidence filter")
    def key(row):
        return (row["persona"], row["module"], row["identity"], row["scope"])
    def participants(collision):
        return {(collision["persona"], collision["module"], item["identity"], item["scope"])
                for item in collision["assignments"]}
    overlap_keys = set().union(*(participants(c) for c in report["overlaps"]))
    def matches(row):
        if ((module and row["module"] != module) or (persona and row["persona"] != persona)
                or (identity and row["identity"] != identity) or (scope and row["scope"] != scope)):
            return False
        states = {r["status"] for r in row["recipients"]}
        unresolved = not row["scope_resolved"]
        overlap = key(row) in overlap_keys
        no_recipients = not unresolved and not row["recipients"]
        if state == "all":
            return True
        conflict = bool(row.get("library_individual_conflict") or any(r.get("individual_conflict") for r in row["recipients"]))
        assignment_state = row.get("assignment_evidence_state", "not_collected")
        from .vlan_operational_review import assignment_operational_attention
        operational_attention = any(assignment_operational_attention(d) for d in row["recipients"])
        if state == "operational_not_observed":
            return operational_attention
        if state == "attention":
            return (operational_attention or unresolved or overlap or not row["library_present"] or no_recipients
                    or assignment_state in ("body_difference_observed", "multiple_observations")
                    or conflict or row.get("inventory_body_conflict",False) or bool(states - {"matching_shared"}))
        if state == "inventory_body_conflict":
            return row.get("inventory_body_conflict",False)
        if state == "assignment_identity_observed":
            return assignment_state == "identity_observed"
        if state == "assignment_body_difference":
            return assignment_state == "body_difference_observed"
        if state == "assignment_identity_unverified":
            return assignment_state not in ("identity_observed", "body_difference_observed")
        if state == "individual_evidence_conflict":
            return conflict
        if state == "scope_unresolved":
            return unresolved
        if state in ("function_not_collected", "scope_observed_other_function", "scope_not_observed", "scope_identity_ambiguous"):
            return unresolved and row["scope_resolution"] == state
        if state == "overlap":
            return overlap
        if state == "library_unobserved":
            return not row["library_present"]
        if state == "no_recipients":
            return no_recipients
        return state in states
    rows = [row for row in report["rows"] if matches(row)]
    selected = {key(row) for row in rows}
    return {**report, "rows": rows, "overlaps": [c for c in report["overlaps"] if participants(c) & selected]}
