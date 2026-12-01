"""Bounded read-only qualification of remaining named reference gaps.

Offline planning uses the original saved capture. Optional live sampling
verifies the tenant/scope continuity and reads exact documented target
selectors. Results are anonymous and never alter the saved graph or capture.
"""
import argparse
from collections import Counter, defaultdict
import getpass
import json
import os
from pathlib import Path

from .central_tool import (Central, CONFIG_MODULES, keyed_profile_contracts,
                           keyed_profile_read, read_module_view, write_private,
                           parse_reference_ids)
from .dependency_evidence import reference_review, reference_semantics, qualified_conditional_role_target
from .coverage_diagnostics import raw_shape, safe_status
from .standard_evidence import collection_count_qualified
from .live_collection_probe import qualified_scopes
from .targeted_device_review import ReadBudget, target_scope

FIELDS = {
    ("switchport", "native-vlan"): "ap_native_vlan",
    ("switchport", "access-vlan"): "ap_access_vlan",
    ("vlan-parameters", "access-vlan"): "role_access_vlan",
    ("access-vlan-name",): "gateway_access_vlan_name",
    ("vlan-parameters", "access-vlan-name"): "nested_access_vlan_name",
    ("vlan-parameters", "wired-access-vlan-name"): "wired_access_vlan_name",
}
MODULES = {"layer2-vlan", "roles"}
AP_PERSONAS = {"CAMPUS_AP", "MICROBRANCH_AP"}


def sample_supported(module, persona):
    # The existing VLAN adapter is switch-only. Qualify, rather than assume,
    # whether the documented device-function selector accepts AP scopes.
    return persona in CONFIG_MODULES[module][1] or (module == "layer2-vlan" and persona in AP_PERSONAS)


def residual_rows(references):
    for row in references:
        if (row.get("status") == "unresolved"
                and reference_semantics(row) == "direct_or_unclassified"
                and row.get("target_module") in MODULES
                and not reference_review(row)[1]):
            yield row


def field_category(row):
    path = tuple(row.get("path", ()))
    if row.get("source_module") == "policies" and row.get("target_module") == "roles":
        return "policy_role"
    return FIELDS.get(path, "other")


def selector_plan(references):
    """Deduplicate by exact target and select a single device sample per persona.

    Multiple observations or devices do not authorize extrapolation. A
    separate Library read is shared across all samples of an exact identity.
    """
    libraries, samples = set(), defaultdict(set)
    fields, targets, names = Counter(), defaultdict(set), set()
    field_targets = defaultdict(set)
    for r in residual_rows(references):
        module, target = r["target_module"], r.get("target")
        persona = r.get("persona")
        category = field_category(r)
        key = (category, module)
        fields[key] += 1
        if isinstance(target, str) and target.strip():
            targets[key].add(target)
            libraries.add((module, target))
            field_targets[module, target].add(category)
            if r.get("source_scope_kind") == "device" and r.get("source_view") == "effective" and sample_supported(module, persona):
                scope = str(r.get("scope", ""))
                if scope.isascii() and scope.isdigit():
                    samples[persona, module, target].add(scope)
        else:
            review = r.get("role_vlan_name_review") or {}
            name = review.get("configured_name")
            if module == "layer2-vlan" and isinstance(name, str) and name:
                names.add(name)
    summary = []
    for (field, module), n in sorted(fields.items()):
        ids = targets[field, module]
        summary.append({"field": field, "target_module": module, "observations": n,
                        "distinct_scalar_targets": len(ids),
                        "includes_vlan_1": module == "layer2-vlan" and "1" in ids})
    return {"library": sorted(libraries),
            "devices": [(p, m, t, sorted(scopes)[0], len(scopes))
                        for (p, m, t), scopes in sorted(samples.items())],
            "names": names, "summary": summary, "field_targets": field_targets}


def residual_candidate_summary(references, membership):
    """Fixed anonymous counts from the exact outstanding investigation rows."""
    names, roles = defaultdict(Counter), Counter()
    categories = Counter()
    nac = Counter()
    for i in membership:
        row = references[i]
        category = reference_review(row)[0]
        categories[category] += 1
        if row.get("source_evidence") == "nac_enforcement":
            nac["observations"] += 1
            nac["policy_enabled"] += row.get("policy_enabled") is True
            nac["policy_disabled"] += row.get("policy_enabled") is False
            nac["policy_state_unknown"] += row.get("policy_enabled") is None
            nac["rule_enabled"] += row.get("rule_enabled") is True
            nac["rule_disabled"] += row.get("rule_enabled") is False
            nac["rule_state_unknown_or_default"] += row.get("rule_enabled") is None
            nac["qualified_candidate_attributes"] += row.get("enforcement_qualified") is True
            nac["qualified_literal_source_attributes"] += row.get("nac_source_attributes_qualified") is True
            default_state = row.get("nac_default_profile_state")
            nac["default_profile_omitted"] += default_state == "omitted"
            nac["default_profile_qualified"] += default_state == "qualified"
            nac["default_profile_unqualified_or_unknown"] += default_state not in ("omitted", "qualified")
            nac["rule_occurrences_state_unknown"] += row.get("rule_index") is not None and row.get("rule_enabled") is None
            nac["default_enforcement_occurrences"] += "rule_index" in row and row["rule_index"] is None
            visibility = row.get("nac_target_visibility") or {}
            library = visibility.get("library_status")
            states = visibility.get("device_states") or {}
            nac["library_target_observed"] += library == "observed"
            nac["library_target_individual_only"] += library == "individual_only"
            nac["library_target_count_confirmed_absent"] += library == "count_confirmed_absence"
            nac["library_target_conflicting"] += library == "individual_evidence_conflict"
            nac["library_target_unverified_or_not_assessed"] += library not in (
                "observed", "individual_only", "count_confirmed_absence", "individual_evidence_conflict")
            nac["target_observed_on_at_least_one_device"] += states.get("observed", 0) > 0
            nac["target_individual_only_on_at_least_one_device"] += states.get("individual_only", 0) > 0
            nac["target_count_confirmed_absent_on_at_least_one_device"] += states.get("count_confirmed_absence", 0) > 0
            nac["target_conflicting_on_at_least_one_device"] += states.get("individual_evidence_conflict", 0) > 0
            nac["target_without_device_observations"] += not bool(states)
            continue
        field = field_category(row)
        review = row.get("role_vlan_name_review") or {}
        if field in ("gateway_access_vlan_name", "nested_access_vlan_name", "wired_access_vlan_name"):
            counts = names[field]
            counts["observations"] += 1
            counts["named_vlan_candidate"] += any(o.get("status") == "identity_observed"
                for o in review.get("named_vlan_observations", []))
            counts["named_vlan_conflict"] += any(o.get("status") == "individual_evidence_conflict"
                for o in review.get("named_vlan_observations", []))
            counts["operational_name_candidate"] += any(o.get("status") == "identity_observed"
                for o in review.get("operational_name_observations", []))
            counts["numeric_access_vlan_sibling"] += review.get("numeric_access_vlan") is not None
            counts["numeric_wired_access_vlan_sibling"] += review.get("numeric_wired_access_vlan") is not None
            counts["gateway_id_selector"] += review.get("gateway_vlan_selector") == "VLAN_ID"
            counts["gateway_name_selector"] += review.get("gateway_vlan_selector") == "VLAN_NAME"
            counts["gateway_numeric_id_sibling"] += review.get("gateway_access_vlan_id") is not None
            counts["saved_or_individual_name_candidate"] += any(
                o.get("status") == "identity_observed" and o.get("context") in (
                    "saved_vlan_name", "individual_library_vlan_name",
                    "individual_local_vlan_name", "individual_effective_vlan_name")
                for o in review.get("observations", []))
            counts["configured_layer2_name_candidate"] += review.get("status") in ("single_candidate_id", "multiple_candidate_ids")
        elif field == "policy_role":
            from .dependency_evidence import gateway_lifecycle_candidate
            roles["observations"] += 1
            roles["retained_system_policy_candidates"] += gateway_lifecycle_candidate(row)
            lifecycle = row.get("gateway_lifecycle_evidence") or {}
            roles["wlan_library_count_confirmed_absence"] += lifecycle.get("library_wlan_state") == "count_confirmed_absence"
            roles["role_definition_observations"] += lifecycle.get("role_definition_observations", 0)
            roles["wlan_definition_observations"] += lifecycle.get("wlan_definition_observations", 0)
            roles["unqualified_views"] += lifecycle.get("unqualified_views", 0)
            roles["conflicting_observations"] += lifecycle.get("conflicting_observations", 0)
            roles["exact_wlan_role_reference"] += bool(row.get("default_gateway_role_context"))
            roles["wlan_reference_observations"] += len(row.get("default_gateway_role_context", []))
    return {"investigation_categories": dict(sorted(categories.items())),
            "role_vlan_candidates": [{"field": field, **dict(counts)} for field, counts in sorted(names.items())],
            "policy_role_context": dict(roles),
            "conditional_nac_context": dict(nac)}


def corroborate_wlan_ui_inventory(bundle, references, names, count):
    """Compare operator-transcribed full GUI inventory against saved identities.

    This is not API count qualification, proof of historical deletion,
    or permission to change configuration.
    """
    from .dependency_evidence import default_gateway_policy_role
    if (type(count) is not int or not 1 <= count <= 10000
            or not isinstance(names, list) or len(names) != count
            or any(not isinstance(n, str) or not n.strip() for n in names)
            or len(set(names)) != count):
        raise ValueError("Provide the complete, unique WLAN Library names and displayed count")
    view = bundle.get("library", {}).get("modules", {}).get("wlan-ssids", {})
    profiles = view.get("profiles", {}) if view.get("status") == "list_parsed" else {}
    parsed = (view.get("status") == "list_parsed" and isinstance(profiles, dict)
              and all(isinstance(k, str) and isinstance(v, dict) for k, v in profiles.items()))
    exact = parsed and set(names) == set(profiles)
    candidates = 0
    for row in references:
        if not exact or not default_gateway_policy_role(row) or row["target"] in names:
            continue
        ev = row.get("gateway_lifecycle_evidence") or {}
        if (ev.get("role_definition_observations") == 0
                and ev.get("wlan_definition_observations") == 0
                and ev.get("conflicting_observations") == 0
                and ev.get("exact_wlan_role_edges") == 0
                and not row.get("target_alternative_observations")
                and row.get("target_individual_status") != "identity_observed"
                and not any(row.get(k) for k in ("collection_conflict", "source_body_conflict",
                        "target_body_conflict", "scope_identity_ambiguous",
                        "source_collection_ambiguous", "target_collection_ambiguous"))):
            candidates += 1
    return {"source": "operator_transcribed_current_wlan_library_ui",
            "displayed_count": count, "captured_identity_count": len(profiles) if parsed else 0,
            "exact_inventory_match": bool(exact),
            "api_count_confirmed": collection_count_qualified(view),
            "possible_retained_system_policy_observations": candidates,
            "historical_deletion_verified": False, "safe_to_apply": False}


def qualification(bundle, references, client=None, *, budget=40, discover=qualified_scopes,
                  wlan_ui_inventory=None, wlan_ui_count=None):
    if type(budget) is not int or not 10 <= budget <= 100:
        raise ValueError("Invalid GET budget")
    plan = selector_plan(references)
    report = {"schema": 1, "kind": "anonymous_reference_gap_qualification",
              "fields": plan["summary"], "distinct_library_selectors": len(plan["library"]),
              "device_samples_planned": len(plan["devices"]),
              "outside_adapter_samples": sum(p not in CONFIG_MODULES[m][1] for p, m, _, _, _ in plan["devices"]),
              "distinct_unmatched_vlan_names": len(plan["names"]),
              "library_reads": [], "device_reads": [], "vlan_name_matches": None,
              "selector_evidence": [], "collection_fallbacks": [],
              "logical_get_attempts": 0, "central_mutations": 0,
              "complete": False, "safe_to_apply": False}
    from .residual_reference_evidence import residual_capture_evidence
    report["saved_target_contexts"] = residual_capture_evidence(bundle, references)
    from .detailed_assessment import reference_action_groups
    grouped, membership = reference_action_groups(references)
    report["remaining_investigation_observations"] = len(membership)
    report["grouped_investigations"] = len(grouped)
    # Retain the original total. Split out fully identified conditional
    # targets so unresolved identities are not conflated with runtime checks.
    from .dependency_evidence import wired_vlan_name_discrepancy
    known_mismatches = sum(wired_vlan_name_discrepancy(references[i]) for i in membership)
    report["confirmed_role_vlan_name_discrepancy_observations"] = known_mismatches
    qualified_conditional = sum(qualified_conditional_role_target(references[i]) for i in membership)
    report["unclassified_reference_investigations_excluding_qualified_conditional_targets_and_confirmed_role_vlan_discrepancies"] = len(membership) - qualified_conditional - known_mismatches
    report["qualified_conditional_role_targets"] = qualified_conditional
    report["remaining_reference_investigations_excluding_qualified_conditional_targets"] = len(membership) - qualified_conditional
    report["conditional_runtime_investigation_observations"] = sum(
        references[i].get("source_evidence") == "nac_enforcement" for i in membership)
    report["residual_candidate_evidence"] = residual_candidate_summary(references, membership)
    if wlan_ui_inventory is not None or wlan_ui_count is not None:
        report["wlan_ui_inventory_corroboration"] = corroborate_wlan_ui_inventory(
            bundle, [references[i] for i in membership], wlan_ui_inventory, wlan_ui_count)
    report["ap_access_profile_context"] = [
        {"observations": g[7], "device_contexts": g[8], "definition_observations": g[9],
         "settings": g[11], "observed_port_references": g[12],
         "effective_template_mappings": g[14], "template_definition_mappings": g[15]}
        for g in grouped if g[2] == "ap-port-profiles" and g[3] == "/switchport/access-vlan"
    ]
    if client is None:
        return report
    if client.base != bundle["region"]:
        raise ValueError("Region mismatch")
    reader = ReadBudget(client, budget)
    current = discover(reader, bundle)
    contracts = keyed_profile_contracts(include_raw=True)
    lib_counts, dev_counts = Counter(), Counter()
    collection_cache = {}
    statuses = {"identity_observed", "identity_unresolved", "schema_unresolved",
                "request_rejected", "read_failed", "count_mismatch", "invalid_selector"}
    def fallback(module, target, params):
        # One collection request per exact context, not per unresolved target.
        # A collection hit provides positive identity evidence, never upgrades
        # an incomplete or unsupported keyed response to a qualified absence.
        cache_key = module, tuple(sorted(params.items()))
        if cache_key not in collection_cache:
            if reader.attempted >= reader.limit:
                reader.exhausted = True
                return "budget_not_attempted"
            view = read_module_view(reader, module, contracts[module], params)
            collection_cache[cache_key] = view
        view = collection_cache[cache_key]
        from .central_tool import observed_profile_candidates
        candidates = observed_profile_candidates(view, contracts[module])
        if target in candidates:
            result = "identity_observed"
        elif collection_count_qualified(view):
            result = "not_observed_in_count_qualified_collection"
        else:
            result = "collection_unqualified"
        return result

    def inspect(module, target, params):
        kind = "library" if params.get("view-type") == "LIBRARY" else "effective_device"
        evidence = {"module": module, "view": kind,
                    "fields": sorted(plan["field_targets"][module, target]),
                    "is_vlan_1": module == "layer2-vlan" and target == "1"}
        if kind == "effective_device":
            evidence["persona"] = params["device-function"]
        report["selector_evidence"].append(evidence)
        if module not in contracts:
            evidence["outcome"] = "contract_unqualified"
            return "contract_unqualified"
        if reader.exhausted or reader.attempted >= reader.limit:
            reader.exhausted = True
            evidence["outcome"] = "budget_not_attempted"
            return "budget_not_attempted"
        read = keyed_profile_read(reader, module, contracts[module], target, params, None)
        status = read.get("status")
        if status not in statuses:
            status = "other"
        error = read.get("http_error")
        outcome = status + (":HTTP_" + str(error) if type(error) is int and 400 <= error <= 599 else "")
        evidence["outcome"] = outcome
        if "raw" in read:
            shape, rows, identities = raw_shape(read["raw"], (contracts[module],))
            evidence["response_shape"] = shape
            evidence["rows"] = rows
            evidence["rows_with_identity"] = identities
        if status in ("schema_unresolved", "identity_unresolved"):
            evidence["collection_outcome"] = fallback(module, target, params)
        return outcome
    for module, target in plan["library"]:
        outcome = inspect(module, target, {"view-type": "LIBRARY", "detailed": "true"})
        lib_counts[module, outcome] += 1
    for persona, module, target, scope, _ in plan["devices"]:
        try:
            _, old_serial = target_scope(bundle["results"], persona, scope)
            _, new_serial = target_scope(current, persona, scope)
            if old_serial != new_serial:
                raise ValueError("Identity changed")
        except ValueError:
            dev_counts[persona, module, "scope_unqualified"] += 1
            continue
        outcome = inspect(module, target, {"view-type": "LOCAL", "scope-id": scope,
                          "device-function": persona, "effective": "true", "detailed": "true"})
        dev_counts[persona, module, outcome] += 1
    if plan["names"] and reader.attempted < reader.limit:
        params = {"view-type": "LIBRARY", "detailed": "true"}
        cache_key = "layer2-vlan", tuple(sorted(params.items()))
        if cache_key not in collection_cache:
            collection_cache[cache_key] = read_module_view(reader, "layer2-vlan", "vlan", params)
        view = collection_cache[cache_key]
        from .central_tool import observed_profile_candidates
        candidates = observed_profile_candidates(view, "vlan")
        by_name = defaultdict(set)
        for vid, raw in candidates.items():
            name = raw.get("name")
            if isinstance(name, str) and name in plan["names"] and parse_reference_ids(vid) == {vid}:
                by_name[name].add(vid)
        report["vlan_name_matches"] = {
            "collection_status": view.get("status") if view.get("status") in ("list_parsed", "read_failed", "empty_object", "permission_denied", "request_rejected", "count_mismatch") else "unqualified",
            "count_confirmed": collection_count_qualified(view),
            "single_candidate": sum(len(by_name[n]) == 1 for n in plan["names"]),
            "multiple_candidates": sum(len(by_name[n]) > 1 for n in plan["names"]),
            "not_observed": sum(not by_name[n] for n in plan["names"]),
        }
    for (module, items), view in sorted(collection_cache.items()):
        params = dict(items)
        kind = "library" if params.get("view-type") == "LIBRARY" else "effective_device"
        shape, rows, identities = raw_shape(view.get("raw"), (contracts.get(module, ""),))
        evidence = {"module": module, "view": kind, "status": safe_status(view.get("status")),
                    "count_confirmed": collection_count_qualified(view), "response_shape": shape,
                    "rows": rows, "rows_with_identity": identities}
        if kind == "effective_device":
            evidence["persona"] = params["device-function"]
        report["collection_fallbacks"].append(evidence)
    report["library_reads"] = [{"module": m, "outcome": s, "count": n}
                               for (m, s), n in sorted(lib_counts.items())]
    report["device_reads"] = [{"persona": p, "module": m, "outcome": s, "count": n}
                              for (p, m, s), n in sorted(dev_counts.items())]
    report["logical_get_attempts"] = reader.attempted
    report["budget_exhausted"] = reader.exhausted
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--snapshot")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--live", action="store_true", help="Explicitly opt into bounded read-only Central requests")
    parser.add_argument("--get-budget", type=int, default=40)
    parser.add_argument("--wlan-ui-count", type=int, help="Displayed full WLAN Library item count")
    parser.add_argument("--wlan-ui-name", action="append", help="One exact visible WLAN Library profile name; repeat for every item")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new report filename")
    from .config_app import Workspace, audit_files
    from .review_dispositions import snapshot_binding
    client = None
    try:
        w = Workspace(args.directory)
        files = audit_files(w.directory)
        if not files:
            raise ValueError("No saved capture")
        name = args.snapshot or files[0].name
        bundle = w.reviewed_snapshot(name)
        binding = snapshot_binding(w, name, bundle)
        references = w.advanced_snapshot(bundle)["references"]
        if args.live:
            token = os.getenv("CENTRAL_ACCESS_TOKEN")
            client_id = os.getenv("CENTRAL_CLIENT_ID") or (None if token else getpass.getpass("Central client ID: "))
            secret = os.getenv("CENTRAL_CLIENT_SECRET") or (None if token else getpass.getpass("Central client secret: "))
            client = Central(bundle["region"], token, client_id, secret)
        report = qualification(bundle, references, client, budget=args.get_budget,
                               wlan_ui_inventory=args.wlan_ui_name, wlan_ui_count=args.wlan_ui_count)
        if snapshot_binding(w, name, bundle) != binding:
            raise ValueError("Saved capture changed")
        report["same_capture_verified"] = True
        write_private(args.output, report)
        print(json.dumps(report, indent=2))
    except (ValueError, KeyError, TypeError, RuntimeError, OSError):
        parser.exit(1, "Reference qualification blocked; verify capture and Central access.\n")
    finally:
        if client is not None:
            client.client_id = client.client_secret = client.token = None


if __name__ == "__main__":
    main()
