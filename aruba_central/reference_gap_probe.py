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
from .dependency_evidence import reference_review, reference_semantics
from .live_collection_probe import qualified_scopes
from .targeted_device_review import ReadBudget, target_scope

FIELDS = {
    ("switchport", "native-vlan"): "ap_native_vlan",
    ("switchport", "access-vlan"): "ap_access_vlan",
    ("vlan-parameters", "access-vlan"): "role_access_vlan",
    ("access-vlan-name",): "gateway_access_vlan_name",
    ("vlan-parameters", "access-vlan-name"): "nested_access_vlan_name",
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
    for r in residual_rows(references):
        module, target = r["target_module"], r.get("target")
        persona = r.get("persona")
        category = field_category(r)
        key = (category, module)
        fields[key] += 1
        if isinstance(target, str) and target.strip():
            targets[key].add(target)
            libraries.add((module, target))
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
            "names": names, "summary": summary}


def qualification(bundle, references, client=None, *, budget=40, discover=qualified_scopes):
    if type(budget) is not int or not 10 <= budget <= 100:
        raise ValueError("Invalid GET budget")
    plan = selector_plan(references)
    report = {"schema": 1, "kind": "anonymous_reference_gap_qualification",
              "fields": plan["summary"], "distinct_library_selectors": len(plan["library"]),
              "device_samples_planned": len(plan["devices"]),
              "outside_adapter_samples": sum(p not in CONFIG_MODULES[m][1] for p, m, _, _, _ in plan["devices"]),
              "distinct_unmatched_vlan_names": len(plan["names"]),
              "library_reads": [], "device_reads": [], "vlan_name_matches": None,
              "logical_get_attempts": 0, "central_mutations": 0,
              "complete": False, "safe_to_apply": False}
    if client is None:
        return report
    if client.base != bundle["region"]:
        raise ValueError("Region mismatch")
    reader = ReadBudget(client, budget)
    current = discover(reader, bundle)
    contracts = keyed_profile_contracts(include_raw=True)
    lib_counts, dev_counts = Counter(), Counter()
    statuses = {"identity_observed", "identity_unresolved", "schema_unresolved",
                "request_rejected", "read_failed", "count_mismatch", "invalid_selector"}
    def inspect(module, target, params):
        if module not in contracts:
            return "contract_unqualified"
        if reader.exhausted or reader.attempted >= reader.limit:
            reader.exhausted = True
            return "budget_not_attempted"
        read = keyed_profile_read(reader, module, contracts[module], target, params, None)
        status = read.get("status")
        if status not in statuses:
            status = "other"
        error = read.get("http_error")
        return status + (":HTTP_" + str(error) if type(error) is int and 400 <= error <= 599 else "")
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
        view = read_module_view(reader, "layer2-vlan", "vlan", {"view-type": "LIBRARY", "detailed": "true"})
        from .central_tool import observed_profile_candidates
        candidates = observed_profile_candidates(view, "vlan")
        by_name = defaultdict(set)
        for vid, raw in candidates.items():
            name = raw.get("name")
            if isinstance(name, str) and name in plan["names"] and parse_reference_ids(vid) == {vid}:
                by_name[name].add(vid)
        report["vlan_name_matches"] = {
            "collection_status": view.get("status") if view.get("status") in ("list_parsed", "read_failed", "empty_object", "permission_denied", "request_rejected", "count_mismatch") else "unqualified",
            "count_confirmed": view.get("count_confirmed") is True,
            "single_candidate": sum(len(by_name[n]) == 1 for n in plan["names"]),
            "multiple_candidates": sum(len(by_name[n]) > 1 for n in plan["names"]),
            "not_observed": sum(not by_name[n] for n in plan["names"]),
        }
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
        report = qualification(bundle, references, client, budget=args.get_budget)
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
