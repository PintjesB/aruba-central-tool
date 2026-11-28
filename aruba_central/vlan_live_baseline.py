"""Read-only VLAN discovery acceptance, independent of migration eligibility."""
from collections import Counter, defaultdict
from .central_tool import (PERSONAS, inventory, inventory_capabilities, discover_shared_scopes,
    discover_scopes, health_serial, read_module_view, recover_local_view, review_module_scope,
    profile_inventory_view, probe_operational_vlans, parse_reference_ids, profile_body, canonical,
    check_empty_local, collect_scoped_assignments)
from .configuration_history import snapshot_identity_checks

KINDS = ("global", "collection", "site", "group", "device")
SOURCE_FIELDS = ("aruba-annotation:object_type", "aruba-annotation:inherited",
                 "aruba-annotation:scope_id", "aruba-annotation:device_function",
                 "aruba-annotation:is_default")


def correlated_local_view(local, effective):
    # Correlation qualifies a consistent observed empty response; it is not
    # a declared committed collection count and must not prove absence.
    if (local.get("status") == "empty_object" and effective.get("status") == "list_parsed"
            and effective.get("count_confirmed") is True
            and check_empty_local(list(effective["profiles"].values())) in
            ("consistent_with_effective_annotations", "no_effective_profiles")):
        return {"status": "list_parsed", "profiles": {}, "count_confirmed": False, "correlated_empty": True}
    return local


def view_comparison(saved, live, *, annotated=False):
    result = Counter()
    if saved.get("status") != "list_parsed" or live.get("status") != "list_parsed":
        result["unqualified_view_pairs"] += 1
        return result
    a, b = saved["profiles"], live["profiles"]
    if saved.get("correlated_empty") or live.get("correlated_empty"):
        result["correlated_empty_pairs"] += 1
        if not a and not b:
            result["matching_empty_observations"] += 1
    else:
        result["parsed_view_pairs"] += 1
    result["both_count_confirmed"] += (saved.get("count_confirmed") is True and live.get("count_confirmed") is True)
    for identity in a.keys() & b.keys():
        x, y = a[identity], b[identity]
        result["matching_bodies" if canonical(profile_body(x)) == canonical(profile_body(y)) else "different_bodies"] += 1
        if annotated:
            def source(row):
                ann = row.get("@")
                return {k: ann[k] for k in SOURCE_FIELDS if k in ann} if isinstance(ann, dict) else {}
            first, second = source(x), source(y)
            if not first or not second:
                result["source_unqualified"] += 1
            else:
                result["matching_source_fields" if canonical(first) == canonical(second) else "different_source_fields"] += 1
    result["saved_only_confirmed"] += len(a.keys() - b.keys()) if live.get("count_confirmed") is True else 0
    result["saved_only_unqualified"] += len(a.keys() - b.keys()) if live.get("count_confirmed") is not True else 0
    result["live_only_confirmed"] += len(b.keys() - a.keys()) if saved.get("count_confirmed") is True else 0
    result["live_only_unqualified"] += len(b.keys() - a.keys()) if saved.get("count_confirmed") is not True else 0
    return result


def assignment_comparison(saved, live):
    def index(view):
        keys, invalid, duplicates = set(), 0, 0
        for row in view.get("rows", []):
            if not isinstance(row, dict):
                invalid += 1
                continue
            if row.get("profile-type") != "layer2-vlan":
                continue
            values = [row.get(k) for k in ("scope-id", "device-function", "profile-instance")]
            if (any(type(v) not in (int, str) for v in values)
                    or not str(values[0]).isdigit() or not isinstance(values[1], str)
                    or parse_reference_ids(values[2]) is None):
                invalid += 1
                continue
            key = tuple(map(str, values))
            duplicates += key in keys
            keys.add(key)
        return keys, invalid, duplicates
    a, ai, ad = index(saved)
    b, bi, bd = index(live)
    return {"saved_observed": len(a), "live_observed": len(b), "matching": len(a & b),
            "saved_only": len(a-b), "live_only": len(b-a), "saved_invalid": ai,
            "live_invalid": bi, "saved_duplicates": ad, "live_duplicates": bd,
            "live_collection_count_confirmed": live.get("collection_count_verified") is True,
            "assignment_completeness_verified": False}


def read_only_baseline(client, bundle, *, max_scopes=20):
    """Match exact saved scope IDs and device serials before bounded GETs.

    The verdict concerns observed read coverage, never UI equivalence,
    complete authority, operational equivalence or change permission.
    """
    if type(max_scopes) is not int or not 1 <= max_scopes <= 40:
        raise ValueError("Invalid scope budget")
    report = {"status": "identity_continuity_unqualified", "central_mutations": 0,
              "safe_to_apply": False, "production_qualified": False, "write_permissions_verified": False,
              "central_ui_equivalence_verified": False, "scope_budget": max_scopes}
    devices = inventory(client)
    shared = discover_shared_scopes(client)
    present = {record["identity"]["persona"] for record in inventory_capabilities(devices)}
    results = {}
    for persona in sorted(PERSONAS & present & set(bundle["results"])):
        scopes, _ = discover_scopes(client, persona, devices, shared_scopes=shared)
        results[persona] = {"scopes": scopes}
    try:
        report["identity_continuity"] = snapshot_identity_checks(bundle, {
            "region": client.base, "inventory": inventory_capabilities(devices), "results": results})
    except (ValueError, KeyError, TypeError):
        return report
    jobs, coverage = [], Counter()
    for persona in sorted(PERSONAS & set(bundle["results"])):
        entry = bundle["results"][persona]
        current = {str(s["id"]): s for s in results.get(persona, {}).get("scopes", [])}
        rows = {str(s["scope"]): s for s in entry.get("modules", {}).get("layer2-vlan", {}).get("scope_results", [])}
        for saved in entry["scopes"]:
            sid = str(saved["id"])
            coverage["saved_scopes"] += 1
            live = current.get(sid)
            if live is None or live["kind"] != saved["kind"]:
                coverage["missing_or_changed_scope"] += 1
                continue
            if saved["kind"] == "device":
                serial = health_serial(saved.get("metadata"))
                if not serial or serial != health_serial(live.get("metadata")):
                    coverage["device_identity_unqualified"] += 1
                    continue
            elif saved["kind"] not in KINDS:
                coverage["scope_kind_unqualified"] += 1
                continue
            elif saved["kind"] != "global":
                old = (saved.get("metadata") or {}).get("id")
                new = (live.get("metadata") or {}).get("id")
                if old is None or new is None or str(old) != str(new):
                    coverage["scope_identity_unqualified"] += 1
                    continue
            if sid not in rows:
                coverage["saved_vlan_view_unavailable"] += 1
                continue
            jobs.append((persona, sid, live, rows[sid]))
        coverage["live_only_scopes"] += len(set(current) - {str(s["id"]) for s in entry["scopes"]})
    # Prefer devices, then each scope kind. All ordinary small tenants fit the
    # default budget; larger ones retain the explicit unattempted count.
    jobs.sort(key=lambda row: (("device", "global", "site", "group", "collection").index(row[2]["kind"]), row[0], row[1]))
    coverage["qualified_scope_selectors"] = len(jobs)
    coverage["not_attempted_budget"] = max(0, len(jobs)-max_scopes)
    grouped = {}
    operational = Counter()
    attempted_scopes = defaultdict(list)
    for persona, sid, scope, saved in jobs[:max_scopes]:
        attempted_scopes[persona].append(scope)
        counts = grouped.setdefault(scope["kind"], {"local": Counter(), "effective": Counter(), "local_status": Counter(),
                                                     "effective_status": Counter(), "scope_review": Counter()})
        params = {"view-type": "LOCAL", "scope-id": sid, "device-function": persona}
        local = read_module_view(client, "layer2-vlan", "vlan", {**params, "object-type": "LOCAL",
                                                                "effective": "false", "detailed": "false"})
        effective = read_module_view(client, "layer2-vlan", "vlan", {**params, "effective": "true", "detailed": "true"})
        local = recover_local_view(client, "layer2-vlan", "vlan", params, local, effective)
        review = review_module_scope(local, effective, None, is_global=scope["kind"] == "global")
        counts["local_status"][review["local_status"]] += 1
        counts["effective_status"][review["effective_status"]] += 1
        counts["scope_review"]["qualified" if review["qualified"] else "unqualified"] += 1
        counts["local"].update(view_comparison(
            correlated_local_view(saved.get("local_view", {}), saved.get("effective_view", {})),
            correlated_local_view(local, effective)))
        counts["effective"].update(view_comparison(saved.get("effective_view", {}), effective, annotated=True))
        coverage["attempted_scopes"] += 1
        if scope["kind"] == "device":
            monitor = probe_operational_vlans(client, scope.get("metadata") or {})
            operational[monitor["status"]] += 1
            if monitor["status"] == "response_received":
                payload = monitor["payload"]
                lists = [v for k,v in payload.items() if k != "metadata" and isinstance(v, list)]
                if len(lists) != 1 or len(lists[0]) >= 1000:
                    operational["unqualified_list"] += 1
                    continue
                ids = [parse_reference_ids(row.get("id")) for row in lists[0] if isinstance(row, dict)]
                if len(ids) != len(lists[0]) or any(not item for item in ids):
                    operational["unqualified_list"] += 1
                    continue
                observed = set().union(*ids)
                if len(observed) != len(ids):
                    operational["unqualified_list"] += 1
                    continue
                operational["distinct_observed_vlan_ids"] += len(observed)
                if effective["status"] == "list_parsed":
                    configured = set(effective["profiles"])
                    operational["matching_configured_ids"] += len(observed & configured)
                    operational["configured_only_observations"] += len(configured-observed)
                    operational["monitoring_only_observations"] += len(observed-configured)
    library = read_module_view(client, "layer2-vlan", "vlan", {"view-type": "LIBRARY", "detailed": "true"})
    assignment = profile_inventory_view(client, "config-assignments", "config-assignment")
    saved_library = bundle.get("library") or {}
    # Use the same observed-assignment aggregation as the saved Deep audit,
    # limited to the exact selected switch scopes. Keep the tenant-wide
    # initial result separate so that disagreement is not silently masked.
    scoped = collect_scoped_assignments(client, assignment, attempted_scopes)
    scoped_status = Counter()
    for reads in scoped.get("scope_reads", {}).values():
        for read in reads.values():
            scoped_status["count_confirmed" if read.get("collection_count_verified") is True
                          and read.get("status") == "response_received" else "count_unqualified"] += 1
    report.update(status="read_only_baseline_collected", scope_coverage=dict(coverage),
                  by_scope_kind={kind: {name: dict(values) for name, values in counts.items()} for kind, counts in grouped.items()},
                  library_status=library["status"],
                  library_comparison=dict(view_comparison(saved_library.get("modules", {}).get("layer2-vlan", {}), library)),
                  assignments=assignment_comparison(saved_library.get("assignments") or {}, assignment),
                  assignment_status=assignment["status"],
                  scoped_assignment_observations={
                      "attempted_scope_selectors": sum(map(len, attempted_scopes.values())),
                      "outcomes": scoped.get("scope_read_outcomes", {}),
                      "count_evidence": dict(scoped_status),
                      "additional_observed_assignments_all_modules": scoped.get("additional_assignments", 0),
                      "combined_vlan_comparison": assignment_comparison(saved_library.get("assignments") or {}, scoped),
                      "assignment_completeness_verified": False},
                  operational_observations=dict(operational))
    return report
