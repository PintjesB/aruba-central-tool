"""Offline snapshot drift and explicit reference-device standards checks."""
from collections import Counter
from .central_tool import canonical, field_differences, profile_body, health_serial
from .consolidation import scope_memberships
from .standard_evidence import (collection_count_qualified, conflicting_profiles, standard_effective_reads,
                                standard_scope_observations)

# Exact module-body comparisons for these explicit reference choices are useful.
# Physical topology, system identity and other device-specific modules are not
# included in the default standards worklist.
STANDARD_MODULES = {"layer2-vlan", "roles", "wlan-ssids", "dns", "ntp", "snmp",
                    "snmp-trap", "logging", "sw-port-profiles", "ap-port-profiles",
                    "gw-port-profiles", "interface-profiles", "auth-servers",
                    "server-groups", "qos-queues", "macauth", "aliases",
                    "net-groups", "policies", "role-acls", "alg", "object-groups"}


# Templates select configuration domains; values always come from an explicitly
# chosen baseline, never from guessed universal network settings.
STANDARD_TEMPLATES = {
    "template:services": ("Infrastructure services", {"dns", "ntp", "logging", "snmp", "snmp-trap"}),
    "template:switching": ("Switch access and VLAN policy", {"layer2-vlan", "sw-port-profiles", "interface-profiles", "qos-queues"}),
    "template:wireless": ("Wireless access policy", {"wlan-ssids", "ap-port-profiles", "roles", "auth-servers", "server-groups"}),
    "template:security": ("Authentication and security policy", {"roles", "auth-servers", "server-groups", "macauth", "aliases", "net-groups", "policies", "role-acls", "alg", "object-groups"}),
}


def snapshot_identity_checks(before, after):
    """Conservative continuity, not an authoritative tenant identifier."""
    def global_ids(bundle):
        ids = set()
        for entry in bundle["results"].values():
            scopes = [s for s in entry["scopes"] if s["kind"] == "global"]
            if len(scopes) > 1:
                raise ValueError("Ambiguous Global scope identity")
            if scopes:
                sid = scopes[0].get("id")
                if type(sid) not in (str, int) or not str(sid).strip():
                    raise ValueError("Invalid Global scope identity")
                ids.add(str(sid))
        return ids
    def serials(bundle):
        counts = Counter(serial for record in bundle.get("inventory", [])
                         if isinstance(record, dict)
                         and (serial := health_serial(record.get("inventory"))))
        return {serial for serial, n in counts.items() if n == 1}
    a, b = global_ids(before), global_ids(after)
    sa, sb = serials(before), serials(after)
    if not before.get("region") or before.get("region") != after.get("region"):
        raise ValueError("Different or unavailable API regions")
    if len(a) != 1 or a != b:
        raise ValueError("Different or unavailable Global scope identity")
    if not sa & sb:
        raise ValueError("No common unambiguous device serial; tenant comparison not established")
    return {"common_serial_count": len(sa & sb), "same_tenant_verified": False}


def view_changes(before, after, *, include_source=True):
    """Compare positive bodies, and require verified counts for absence claims."""
    before, after = before or {}, after or {}
    if before.get("status") != "list_parsed" or after.get("status") != "list_parsed":
        return [{"identity": "", "status": "unavailable", "before_status": before.get("status", "not_collected"),
                 "after_status": after.get("status", "not_collected")}]
    a, b = before["profiles"], after["profiles"]
    changes = []
    for identity in sorted(a.keys() | b.keys()):
        old, new = a.get(identity), b.get(identity)
        if old is None or new is None:
            absent_view = before if old is None else after
            state = ("added" if old is None else "removed") if collection_count_qualified(absent_view) else "presence_unverified"
            changes.append({"identity": identity, "status": state,
                            "before": profile_body(old) if old is not None else None,
                            "after": profile_body(new) if new is not None else None})
            continue
        x, y = profile_body(old), profile_body(new)
        fields = field_differences(x, y)
        source_fields = ("aruba-annotation:object_type", "aruba-annotation:inherited",
                         "aruba-annotation:scope_id", "aruba-annotation:device_function", "aruba-annotation:is_default")
        def source(row):
            ann = row.get("@")
            return {k: ann[k] for k in source_fields if k in ann} if isinstance(ann, dict) else {}
        annotations = field_differences(source(old), source(new)) if include_source else []
        if fields or annotations:
            changes.append({"identity": identity, "status": "changed" if fields else "source_changed",
                            "before": x, "after": y, "fields": fields, "source_fields": annotations})
    if not changes and not (collection_count_qualified(before) and collection_count_qualified(after)):
        return [{"identity": "", "status": "coverage_unverified"}]
    return changes


def qualify_drift_times(records):
    """Keep recorded evidence but not definite transitions from mixed-time captures."""
    for row in records:
        row["observation_time_unverified"] = True
        if row["status"] in ("added", "removed"):
            # A count-qualified collection records presence or absence, but
            # reused observations cannot establish a definite transition.
            row["presence_observation"] = row["status"]
            row["status"] = "presence_unverified"


def configuration_drift(before, after, *, confirmed=False):
    if not confirmed:
        raise ValueError("Confirm that both snapshots belong to the same tenant")
    identity_checks = snapshot_identity_checks(before, after)
    mixed = {name: (bundle.get("collection_checkpoint") or {}).get("mixed_capture_times") is True
             for name, bundle in (("before", before), ("after", after))}
    time_unverified = any(mixed.values())
    records = []
    def compare(persona, scope, name, module, kind, a, b):
        for row in view_changes(a, b):
            records.append({"persona": persona, "scope": scope, "scope_name": name,
                            "module": module, "view": kind, **row})
    for persona in sorted(before["results"].keys() | after["results"].keys()):
        a, b = before["results"].get(persona, {}), after["results"].get(persona, {})
        def inventory(entry):
            scopes=entry.get("scopes",[])
            counts=Counter(s["id"] for s in scopes)
            serials=Counter(health_serial(s.get("metadata")) for s in scopes if s["kind"]=="device")
            return {s["id"]:s if counts[s["id"]]==1 and (s["kind"]!="device" or serials[health_serial(s.get("metadata"))]==1)
                    else {"id":s["id"],"kind":"ambiguous_scope"} for s in scopes}
        sa,sb=inventory(a),inventory(b)
        modules = sorted(a.get("modules", {}).keys() | b.get("modules", {}).keys())
        def scope_index(entry):
            index = {}
            for module, data in entry.get("modules", {}).items():
                by_scope = {}
                for row in data.get("scope_results", []):
                    sid = row["scope"]
                    if sid in by_scope:
                        ambiguous = {"status":"ambiguous_collection"}
                        by_scope[sid] = {"local_view":ambiguous,"effective_view":ambiguous}
                    else:
                        by_scope[sid] = row
                index[module] = by_scope
            return index
        indexed_a, indexed_b = scope_index(a), scope_index(b)
        for sid in sorted(sa.keys() | sb.keys()):
            x, y = sa.get(sid), sb.get(sid)
            name = (y or x).get("name") or sid
            if x is None or y is None:
                records.append({"persona": persona, "scope": sid, "scope_name": name, "module": "Scope inventory",
                                "view": "inventory", "identity": "", "status": "scope_presence_changed"})
                continue
            if "ambiguous_scope" in (x["kind"],y["kind"]) or x["kind"] != y["kind"] or (x["kind"] == "device" and
                    (not health_serial(x.get("metadata")) or health_serial(x.get("metadata")) != health_serial(y.get("metadata")))):
                records.append({"persona": persona, "scope": sid, "scope_name": name, "module": "Scope inventory",
                                "view": "inventory", "identity": "", "status": "scope_identity_unverified"})
                continue
            ma, mb = x.get("metadata") or {}, y.get("metadata") or {}
            fields = field_differences({"name": x.get("name"), **{k: ma[k] for k in ("siteId", "deviceGroupId", "collectionId", "deviceFunction", "model", "firmwareVersion", "isProvisioned", "deployment") if k in ma}},
                                      {"name": y.get("name"), **{k: mb[k] for k in ("siteId", "deviceGroupId", "collectionId", "deviceFunction", "model", "firmwareVersion", "isProvisioned", "deployment") if k in mb}})
            if fields:
                records.append({"persona": persona, "scope": sid, "scope_name": name, "module": "Scope inventory",
                                "view": "inventory", "identity": "", "status": "changed", "fields": fields})
            for module in modules:
                va = indexed_a.get(module, {}).get(sid, {})
                vb = indexed_b.get(module, {}).get(sid, {})
                if not va and not vb:
                    continue
                for kind in ("local", "effective"):
                    compare(persona, sid, name, module, kind, va.get(kind + "_view"), vb.get(kind + "_view"))
    a = (before.get("library") or {}).get("modules", {})
    b = (after.get("library") or {}).get("modules", {})
    for module in sorted(a.keys() | b.keys()):
        compare("Library", "", "Library", module, "library", a.get(module), b.get(module))
    # Assignment capture is not exhaustive. Report observed set differences
    # without asserting that absence means a real assignment was deleted.
    def assignments(bundle):
        view = (bundle.get("library") or {}).get("assignments") or {}
        rows = view.get("rows", [])
        keys = ("scope-id", "device-function", "profile-type", "profile-instance")
        return {tuple(str(row[k]) for k in keys) for row in rows
                if all(type(row.get(k)) in (str, int) for k in keys)}
    aa, bb = assignments(before), assignments(after)
    for sid, persona, module, profile in sorted(aa ^ bb):
        records.append({"persona": persona, "scope": sid, "scope_name": sid, "module": module,
                        "view": "assignment", "identity": profile,
                        "status": "assignment_observation_changed",
                        "before": (sid, persona, module, profile) in aa,
                        "after": (sid, persona, module, profile) in bb})
    if time_unverified:
        qualify_drift_times(records)
    from .additional_drift import additional_evidence_drift
    unavailable = Counter()
    for row in records:
        if row["status"] != "unavailable":
            continue
        old, new = row["before_status"], row["after_status"]
        if old == new:
            reason = "same_unavailable_status"
        elif old == "list_parsed" or new == "list_parsed":
            reason = "parsed_view_availability_changed"
        else:
            reason = "different_unavailable_status"
        unavailable[reason] += 1
    return {"identity_checks": identity_checks, "records": records, "mixed_capture_times": mixed,
            "unavailable_reasons": dict(unavailable),
            "counts": dict(Counter(r["status"] for r in records)),
            "additional_evidence": additional_evidence_drift(before, after, time_unverified=time_unverified),
            "complete": False, "safe_to_apply": False}


def reference_compliance(bundle, persona, module, reference, target_scope, *, baseline=None, confirmed=False, selected_modules=None, include_reference=False, field_rules=None):
    """Compare a selected standard against explicitly selected device recipients.

    This is an exact observed-body check, not a claim of operational compliance.
    Unknown reads and count-unverified absence never become violations.
    """
    entry = bundle["results"][persona]
    historical = baseline is not None and baseline is not bundle
    if historical:
        if not confirmed:
            raise ValueError("Confirm the baseline and current snapshots belong to the same tenant")
        snapshot_identity_checks(baseline, bundle)
    from .site_comparison import reported_id

    reference_bundle = baseline if historical else bundle
    baseline_entry = reference_bundle["results"].get(persona, {})
    raw_scopes = entry["scopes"]
    scopes, devices, scope_counts = standard_scope_observations(raw_scopes, persona)
    baseline_scopes, _, baseline_scope_counts = standard_scope_observations(baseline_entry.get("scopes", []), persona)
    if (type(reference) is not str or reported_id(reference) is None
            or type(target_scope) is not str or reported_id(target_scope) is None):
        raise ValueError("Invalid reference or target scope")
    if scope_counts[target_scope] > 1 or baseline_scope_counts[reference] > 1:
        raise ValueError("Ambiguous reference or target scope")
    baseline_devices = {sid: scope for sid, scope in baseline_scopes.items() if scope["kind"] == "device"}
    available = STANDARD_MODULES & (entry["modules"].keys() | baseline_entry.get("modules", {}).keys())
    if (reference not in baseline_devices or target_scope not in scopes
            or (module != "all" and module not in available and module not in STANDARD_TEMPLATES and selected_modules is None)):
        raise ValueError("Invalid reference, module or target scope")
    modules = (sorted(available) if module == "all" else
               sorted(available & STANDARD_TEMPLATES[module][1]) if module in STANDARD_TEMPLATES else [module])
    if selected_modules is not None:
        if not selected_modules or not set(selected_modules) <= STANDARD_MODULES:
            raise ValueError("Invalid frozen module set")
        modules = sorted(set(selected_modules))
    if field_rules is not None:
        if not field_rules or not {rule["module"] for rule in field_rules} <= set(modules):
            raise ValueError("Invalid field standard")
        modules = sorted({rule["module"] for rule in field_rules})
    if not modules:
        raise ValueError("No supported standards modules available")
    members = scope_memberships([s for s in raw_scopes if reported_id(s.get("id")) is not None])
    kind = scopes[target_scope]["kind"]
    targets, unknown = set(), set()
    if kind == "device":
        targets.add(target_scope)
    else:
        for sid in devices:
            membership = members.get(sid, {})
            assigned = membership.get(kind)
            joins = (assigned, membership.get("site")) if kind == "collection" else (assigned,)
            if sid not in scopes or any(type(hop) is not str or hop not in scopes for hop in joins):
                unknown.add(sid)
            elif assigned == target_scope:
                targets.add(sid)
    if not historical and not include_reference:
        targets.discard(reference)
        unknown.discard(reference)

    empty = ({}, {}, set())
    current_views = standard_effective_reads(bundle, persona, modules, targets)
    baseline_views = standard_effective_reads(reference_bundle, persona, modules, {reference})
    expected_views = {name: baseline_views.get((name, reference), empty)[0] for name in modules}
    reference_conflicts = {name:conflicting_profiles(reference_bundle,persona,name,reference,expected_views[name],
                           {r["identity"] for r in field_rules if r["module"]==name} if field_rules is not None else None)
                           for name in modules}
    findings = []
    for sid in sorted(targets):
        changes = []
        module_results = {}
        for name in modules:
            expected, reference_gaps, reference_excluded = baseline_views.get((name, reference), empty)
            actual, target_gaps, target_excluded = current_views.get((name, sid), empty)
            selected_rules = [rule for rule in field_rules if rule["module"] == name] if field_rules is not None else None
            actual_conflicts = conflicting_profiles(bundle,persona,name,sid,actual,
                               {r["identity"] for r in selected_rules} if selected_rules is not None else None)
            conflicts = reference_conflicts[name].keys() | actual_conflicts.keys()
            excluded = conflicts | reference_excluded | target_excluded
            if excluded:
                def exclude(view):
                    return {**view, "profiles": {k: v for k, v in view.get("profiles", {}).items() if k not in excluded}}
                expected, actual = exclude(expected), exclude(actual)
            if expected.get("status") != "list_parsed":
                observations = [{"identity": "", "status": "reference_unavailable"}]
            elif not expected.get("profiles") and not collection_count_qualified(expected):
                observations = [{"identity": "", "status": "reference_unavailable"}]
            elif field_rules is not None:
                from .field_standards import compare_fields
                observations = compare_fields(expected, actual, [rule for rule in selected_rules if rule["identity"] not in excluded])
            else:
                observations = view_changes(expected, actual, include_source=False)
            observations.extend({"identity":identity,"status":"individual_evidence_conflict",
                                 "reference_conflict":reference_conflicts[name].get(identity),
                                 "target_conflict":actual_conflicts.get(identity)}
                                for identity in sorted(conflicts))
            observations.extend({"identity": identity, "status": reason, "evidence_side": side}
                                for side, gaps in (("reference", reference_gaps), ("target", target_gaps))
                                for identity, reason in sorted(gaps.items()))
            for change in observations:
                if change["status"] == "changed" and all(
                        d["kind"] in ("missing_local", "missing_reference", "null_vs_value")
                        for d in change.get("fields", [])):
                    change["status"] = "field_values_unavailable"
            differences = any(r["status"] in ("added", "removed", "changed", "field_profile_absent") for r in observations)
            gaps = any(r["status"] not in ("added", "removed", "changed", "field_profile_absent") for r in observations)
            # A difference and an evidence gap may coexist in one profile.
            gaps = gaps or not collection_count_qualified(expected) or not collection_count_qualified(actual)
            gaps = gaps or any(d["kind"] in ("missing_local", "missing_reference", "null_vs_value")
                               for row in observations for d in row.get("fields", []))
            if differences:
                state = "differences_observed"
            elif gaps:
                state = "verification_required"
            else:
                state = "matches_reference"
            module_results[name] = {"status": state, "has_gaps": gaps,
                                    "difference_count": len(observations)}
            changes.extend({**row, "module": name} for row in observations)
        states = {row["status"] for row in module_results.values()}
        state = ("differences_observed" if "differences_observed" in states else
                 "verification_required" if "verification_required" in states else "matches_reference")
        findings.append({"scope": sid, "device": devices[sid].get("name") or sid,
                         "status": state, "differences": changes, "module_results": module_results,
                         "has_gaps": any(row["has_gaps"] for row in module_results.values())})
    for sid in sorted(unknown):
        findings.append({"scope": sid, "device": devices[sid].get("name") or sid,
                         "status": "membership_unverified", "differences": []})
    return {"findings": findings, "historical_baseline": historical,
            "reference_scope": reference, "reference_name": baseline_devices[reference].get("name") or reference,
            "reference_count_confirmed": all(collection_count_qualified(v) for v in expected_views.values()),
            "modules": modules,
            "target_count": len(targets), "unknown_membership": len(unknown), "safe_to_apply": False}
