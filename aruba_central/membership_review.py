"""Correlate scope-reported device counts with explicit captured inventory membership.

Reported count agreement is not an authoritative membership or deployment proof.
Scope IDs and entity IDs are resolved using the existing exact membership rules.
"""
from collections import defaultdict, Counter
from .central_tool import health_serial, scope_id
from .consolidation import scope_memberships


HIERARCHY_STATES = ("not_collected", "multiple_observations", "selector_unqualified",
                    "response_received", "empty_response", "request_rejected", "read_failed", "unqualified")


def hierarchy_read_context(bundle):
    """Index direct hierarchy request evidence by exact scope kind and ID.

    Never use response bodies to establish parentage. Preserve indices for
    snapshot-bound private evidence inspection, including duplicate reads.
    """
    from .scope_evidence import SCOPE_TYPES
    records = (bundle.get("scope_hierarchy_evidence") or {}).get("records", [])
    index = defaultdict(list)
    for position, record in enumerate(records):
        if not isinstance(record, dict):
            continue
        kind, sid = record.get("kind"), record.get("scope")
        if not isinstance(kind, str) or kind not in SCOPE_TYPES or type(sid) not in (str, int) or not str(sid).strip():
            continue
        index[kind, str(sid)].append((position, record))
    def lookup(kind, sid):
        observations = index.get((kind, str(sid)), [])
        result = {"state": "not_collected", "indices": [position for position, _ in observations],
                  "endpoint_version": None, "http_error": None}
        if len(observations) > 1:
            result["state"] = "multiple_observations"
        elif observations:
            _, record = observations[0]
            version = record.get("endpoint_version")
            if record.get("scope_type") != SCOPE_TYPES[kind] or version not in ("v1", "v1alpha1"):
                result["state"] = "selector_unqualified"
            else:
                state = record.get("status")
                result["state"] = state if state in HIERARCHY_STATES[3:7] else "unqualified"
                result["endpoint_version"] = version
                status = record.get("http_error")
                if type(status) is int and 400 <= status <= 599:
                    result["http_error"] = status
        return result
    return lookup


def membership_review(bundle):
    shared = defaultdict(list)
    shared_contexts = Counter()
    captured = defaultdict(list)
    for persona, entry in bundle.get("results", {}).items():
        for scope in entry.get("scopes", []):
            if scope["kind"] in ("site", "group", "collection"):
                shared[scope["kind"], scope["id"]].append(scope)
                shared_contexts[persona, scope["kind"], scope["id"]] += 1
            elif scope["kind"] == "device":
                captured[scope["id"]].append(persona)
    # Merge only observed scope metadata with matching entity and parent IDs.
    # A contradictory scope is excluded from resolution rather than selected.
    known_scopes = []
    conflicting = {(kind, sid) for (_, kind, sid), n in shared_contexts.items() if n > 1}
    for key, observations in shared.items():
        signatures = {tuple((field, field in (s.get("metadata") or {}), type((s.get("metadata") or {}).get(field)).__name__,
                             str((s.get("metadata") or {}).get(field)))
                            for field in ("id", "collectionId")) for s in observations}
        if len(signatures) == 1 and key not in conflicting:
            known_scopes.append(observations[0])
        else:
            conflicting.add(key)
    # Duplicate scope IDs across different kinds are ambiguous.
    id_counts = Counter(sid for _, sid in shared)
    for s in known_scopes:
        if id_counts[s["id"]] != 1:
            conflicting.add((s["kind"], s["id"]))
    known_scopes = [s for s in known_scopes if (s["kind"], s["id"]) not in conflicting]
    inventory = bundle.get("inventory")
    raw_devices = defaultdict(list)
    serial_counts = Counter()
    unqualified = 0
    for record in inventory if isinstance(inventory, list) else []:
        raw = record.get("inventory") if isinstance(record, dict) else None
        serial = health_serial(raw)
        if serial:
            serial_counts[serial] += 1
        try:
            sid = scope_id(raw) if isinstance(raw, dict) else None
        except ValueError:
            sid = None
        if not serial or not sid:
            unqualified += 1
            continue
        raw_devices[sid].append((serial, raw))
    scope_ids = {sid for _, sid in shared}
    devices = []
    for sid, records in sorted(raw_devices.items()):
        if len(records) != 1 or serial_counts[records[0][0]] != 1 or sid in scope_ids:
            unqualified += len(records)
            continue
        serial, raw = records[0]
        devices.append({"id": sid, "kind": "device", "metadata": raw,
                        "name": raw.get("deviceName") or sid})
    memberships = scope_memberships([*known_scopes, *devices])
    groups = defaultdict(list)
    unknown = Counter()
    collection_states = Counter()
    sites = {s["id"]: s for s in known_scopes if s["kind"] == "site"}
    for device in devices:
        sid = device["id"]
        for kind in ("site", "group", "collection"):
            parent = memberships[sid][kind]
            if parent is None:
                unknown[kind] += 1
            else:
                groups[kind, parent].append(sid)
        site = memberships[sid]["site"]
        if memberships[sid]["collection"] is not None:
            collection_states["resolved"] += 1
        elif site not in sites:
            collection_states["site_unresolved"] += 1
        else:
            metadata = sites[site].get("metadata") or {}
            value = metadata.get("collectionId")
            if "collectionId" not in metadata:
                state = "parent_field_missing"
            elif value is None:
                state = "parent_field_null"
            elif type(value) not in (str, int) or not str(value).isdigit():
                state = "parent_field_invalid"
            else:
                state = "parent_scope_unresolved"
            collection_states[state] += 1
    rows = []
    hierarchy = hierarchy_read_context(bundle)
    for (kind, sid), observations in sorted(shared.items()):
        counts = [(s.get("metadata") or {}).get("deviceCount") for s in observations]
        reported = counts[0] if counts and all(type(n) is int and n >= 0 and n == counts[0] for n in counts) else None
        members = groups[kind, sid]
        observed = len(members) if isinstance(inventory, list) and (kind, sid) not in conflicting else None
        if (kind, sid) in conflicting:
            state = "scope_identity_conflict"
        elif reported is None or observed is None:
            state = "count_unavailable"
        elif observed == reported:
            state = "observed_count_matches"
        elif observed < reported:
            state = "observed_below_reported"
        else:
            state = "observed_above_reported"
        rows.append({"kind": kind, "scope": sid, "name": observations[0].get("name") or sid,
                     "reported": reported, "observed": observed, "state": state,
                     "observed_members": members, "captured_configuration_members": sum(d in captured for d in members),
                     "unknown_inventory_membership": unknown[kind] if isinstance(inventory, list) else None,
                     "hierarchy_read": hierarchy(kind, sid)})
    return {"rows": rows, "inventory_available": isinstance(inventory, list),
            "qualified_inventory_identities": len(devices), "unqualified_inventory_records": unqualified,
            "unknown_membership_by_kind": dict(unknown), "collection_membership_evidence": dict(collection_states),
            "complete": False, "safe_to_apply": False}


# Official Central device function display names and API persona identifiers.
# https://developer.arubanetworks.com/new-central/docs/device-function-and-persona
# Only these exact pairs are supported; no case-folded or device-type aliases.
DOCUMENTED_FUNCTION_PERSONAS = {
    "Access Switch": "ACCESS_SWITCH",
    "Aggregation Switch": "AGG_SWITCH",
    "Core Switch": "CORE_SWITCH",
    "Campus Access Point": "CAMPUS_AP",
    "Microbranch Access Point": "MICROBRANCH_AP",
    "Mobility Gateway": "MOBILITY_GW",
    "Branch Gateway": "BRANCH_GW",
    "Bridge": "BRIDGE",
    "Hybrid Network Access Control": "HYBRID_NAC",
}


def persona_mapping_observation(bundle, persona, sid, raw):
    """Compare the exact captured device type/function with the documented mapping.

    HPE documents device-type and supported-persona entries with a value,
    label, name and sub-type. Inspect only the literal value field.
    Literal values and explicitly documented function/persona pairs are
    distinct observations. Device-type vocabulary, absent bodies and conflicts
    remain unresolved. No hardware/firmware or deployment inference.
    """
    from .central_tool import canonical, profile_body
    module = "device-persona-mapping"
    dtype, function = raw.get("deviceType"), raw.get("deviceFunction")
    if not all(isinstance(value, str) and value.strip() and value != "-"
               for value in (dtype, function)):
        return "inventory_selector_unqualified"
    rows = (bundle.get("results", {}).get(persona, {}).get("modules", {})
            .get(module, {}).get("scope_results", []))
    matches = [row for row in rows if str(row.get("scope")) == sid]
    if len(matches) != 1:
        return "context_unavailable" if not matches else "ambiguous_context"
    view = matches[0].get("effective_view") or {}
    if view.get("status") != "list_parsed":
        return "collection_unqualified"
    body = (view.get("profiles") or {}).get(dtype)
    if not isinstance(body, dict) or body.get("device-type") != dtype:
        return "exact_device_type_not_observed"
    entries = body.get("supported-persona")
    if not isinstance(entries, list) or not all(
            isinstance(entry, dict) and isinstance(entry.get("value"), str)
            and entry["value"].strip() for entry in entries):
        return "supported_persona_shape_unqualified"
    values = [entry["value"] for entry in entries]
    if len(values) != len(set(values)):
        return "ambiguous_supported_persona_values"
    # Do not silently normalize an ambiguous list of equivalent identifiers.
    # An undocumented string can still be an exact observed value.
    normalized = [DOCUMENTED_FUNCTION_PERSONAS.get(value, value) for value in values]
    if len(set(normalized)) != len(normalized):
        return "ambiguous_supported_persona_values"
    exact = function in values
    equivalent = (not exact and DOCUMENTED_FUNCTION_PERSONAS.get(function, function)
                  in normalized)
    keyed = ((bundle.get("keyed_profile_details") or {}).get("profiles", {})
             .get(persona, {}).get(sid, {}).get(module, {}).get(dtype, {}).get("effective", {}))
    if keyed.get("status") == "identity_observed":
        individual = keyed.get("profile")
        if not isinstance(individual, dict) or canonical(profile_body(individual)) != canonical(profile_body(body)):
            return "collection_individual_conflict"
        if exact:
            return "exact_function_keyed_body_agrees"
        if equivalent:
            return "documented_function_alias_keyed_body_agrees"
        return "function_not_listed_in_observed_body"
    if exact:
        return "exact_function_collection_observed"
    if equivalent:
        return "documented_function_alias_collection_observed"
    return "function_not_listed_in_observed_body"


def inventory_input_qualification(bundle):
    """Count exact inventory/scope associations and field coverage, not authority."""
    from .central_tool import NETWORK_PERSONAS, device_identity
    inventory = bundle.get("inventory")
    by_scope = defaultdict(list)
    by_serial = Counter()
    fields = Counter()
    provisioning = Counter()
    persona_mappings = Counter()
    contexts = defaultdict(list)
    for persona, entry in bundle.get("results", {}).items():
        for scope in entry.get("scopes", []):
            if scope.get("kind") == "device":
                contexts[str(scope.get("id"))].append((persona, scope))
    invalid = 0
    for record in inventory if isinstance(inventory, list) else []:
        raw = record.get("inventory") if isinstance(record, dict) else None
        if not isinstance(raw, dict):
            invalid += 1
            continue
        identity = device_identity(raw)
        serial = health_serial(raw)
        if serial:
            by_serial[serial] += 1
        for key in ("deviceFunction", "deviceType", "model", "firmwareVersion", "siteId", "deviceGroupId", "isProvisioned", "deployment"):
            value = raw.get(key)
            if type(value) in (str, int, bool) and value != "" and value != "-":
                fields[key] += 1
        try:
            sid = scope_id(raw)
        except ValueError:
            invalid += 1
            continue
        if not serial:
            invalid += 1
            continue
        by_scope[sid].append((serial, identity, raw))
    states = Counter()
    for sid, records in by_scope.items():
        serial, identity, raw = records[0]
        if len(records) != 1 or by_serial[serial] != 1:
            states["ambiguous_inventory_identity"] += len(records)
            continue
        matches = contexts.get(sid, [])
        if not matches:
            states["not_in_captured_configuration"] += 1
            continue
        if len(matches) != 1:
            states["ambiguous_scope_identity"] += 1
            continue
        persona, scope = matches[0]
        metadata = scope.get("metadata") or {}
        if health_serial(metadata) != serial:
            states["serial_unqualified_or_conflicting"] += 1
        elif identity["persona"] not in NETWORK_PERSONAS or identity["persona"] != persona:
            states["persona_unqualified_or_conflicting"] += 1
        elif any(k in raw and k in metadata and str(raw[k]) != str(metadata[k])
                 for k in ("siteId", "deviceGroupId")):
            states["metadata_conflict"] += 1
        elif any(k in raw and k in metadata and
                 (type(raw[k]) is not type(metadata[k]) or raw[k] != metadata[k])
                 for k in ("deviceType", "deviceFunction", "model", "firmwareVersion")):
            states["metadata_conflict"] += 1
        else:
            states["exact_inventory_scope_identity"] += 1
            persona_mappings[persona_mapping_observation(bundle, persona, sid, raw)] += 1
            # HPE PyCentral's Device.get_all_devices(...,
            # new_central_provisioned=True) selects literal "Yes".
            # Preserve the source contract, not inferred Classic authority.
            value = raw.get("isProvisioned")
            if "isProvisioned" in raw and "isProvisioned" in metadata and (
                    type(value) is not type(metadata["isProvisioned"])
                    or value != metadata["isProvisioned"]):
                provisioning["conflicting_observations"] += 1
            elif "isProvisioned" not in raw:
                provisioning["missing"] += 1
            elif value is None:
                provisioning["null"] += 1
            elif type(value) is str and value == "Yes":
                provisioning["new_central_provisioned_observed"] += 1
            elif type(value) is str and value == "No":
                provisioning["not_provisioned_reported"] += 1
            else:
                provisioning["unqualified_value"] += 1
    return {"inventory_available": isinstance(inventory, list),
            "records": len(inventory) if isinstance(inventory, list) else None,
            "invalid_identity_records": invalid, "identity_states": dict(states),
            "captured_scope_ids_without_inventory": len(set(contexts) - set(by_scope)),
            "literal_field_observations": dict(fields),
            "exact_identity_provisioning_observations": dict(provisioning),
            "exact_identity_persona_mapping_observations": dict(persona_mappings),
            "configuration_authority_verified": False, "authoritative_tenant_identity_verified": False,
            "complete": False, "safe_to_apply": False}


def anonymous_membership_review(bundle):
    report = membership_review(bundle)
    counts = Counter((row["kind"], row["state"]) for row in report["rows"])
    hierarchy = Counter((row["kind"], row["hierarchy_read"]["state"]) for row in report["rows"])
    return {"inventory_available": report["inventory_available"],
            "qualified_inventory_identities": report["qualified_inventory_identities"],
            "unqualified_inventory_records": report["unqualified_inventory_records"],
            "unknown_membership_by_kind": report["unknown_membership_by_kind"],
            "collection_membership_evidence": report["collection_membership_evidence"],
            "inventory_input_qualification": inventory_input_qualification(bundle),
            "scope_count_comparisons": [{"kind": kind, "state": state, "scopes": n}
                                        for (kind, state), n in sorted(counts.items())],
            "hierarchy_read_comparisons": [{"kind": kind, "state": state, "scopes": n}
                                            for (kind, state), n in sorted(hierarchy.items())],
            "complete": False, "safe_to_apply": False}
