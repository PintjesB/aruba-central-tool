"""Compare site configuration evidence within one local saved capture (no vendor calls)."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from .central_tool import CONFIG_MODULES, write_private
from .configuration_history import view_changes
from .consolidation import scope_memberships
from .module_contract_register import identity_matches
from .standard_evidence import collection_count_qualified, conflicting_profiles

SITE_CHECKS = {
    "switching": ("Switching", ("layer2-vlan", "sw-port-profiles")),
    "vlans": ("VLANs", ("layer2-vlan",)),
    "routing": ("Routing", ("vlan-interfaces", "vrfs", "static-route")),
    "wireless": ("Wireless", ("wlan-ssids",)),
    "services": ("Shared services", ("dns", "ntp", "roles")),
}
DIFFERENCES = {"added", "removed", "changed"}
FIELD_GAPS = {"missing_local", "missing_reference", "null_vs_value"}


def mixed_capture(bundle):
    return bool((bundle.get("collection_checkpoint") or {}).get("mixed_capture_times"))


def reported_id(value):
    """Recognize textual aliases for ambiguity; only native strings are selectable."""
    return str(value) if type(value) in (str, int) and str(value).isascii() and str(value).isdigit() else None


def unique_scopes(bundle, kind, *, functions=None):
    """Select only native scope IDs unique before filtering kind or raw type."""
    scopes = {}
    for persona, entry in bundle["results"].items():
        if functions is not None and persona not in functions:
            continue
        counts = Counter(reported_id(s.get("id")) for s in entry["scopes"])
        for s in entry["scopes"]:
            raw = s.get("id")
            key = reported_id(raw)
            if s.get("kind") == kind and type(raw) is str and key is not None and counts[key] == 1:
                scopes[(persona, key)] = s
    return scopes


def profile_views(bundle, persona, modules, scopes, kind, *, require_profile_identity=True):
    """Index the requested reads once while preserving duplicate-read ambiguity."""
    index = {}
    for module in modules:
        field, functions, device_only = CONFIG_MODULES[module]
        if persona not in functions or (device_only and kind != "device"):
            continue
        records = bundle["results"][persona]["modules"].get(module, {}).get("scope_results", [])
        for record in records:
            raw_scope = record.get("scope")
            scope = reported_id(raw_scope)
            if scope not in scopes:
                continue
            key = module, scope
            if key in index or type(raw_scope) is not str or record.get("scope_kind") != kind:
                index[key] = {}
                continue
            index[key] = {}
            for side in ("effective_view", "local_view"):
                view = record.get(side)
                if not isinstance(view, dict):
                    continue
                if view.get("status") == "list_parsed":
                    profiles = view.get("profiles")
                    if not isinstance(profiles, dict) or (require_profile_identity and not all(
                            identity_matches(identity, body, field) for identity, body in profiles.items())):
                        continue
                index[key][side] = view
    return index


def compare_profile_views(before, after, persona, module, source, target, left, right, side):
    # For local reads, prove absence from the actual committed collection.
    # An empty object or a sampled response cannot establish equality.
    a = left.get(side + "_view") or {}
    b = right.get(side + "_view") or {}
    gaps = (mixed_capture(before) or mixed_capture(after)
            or not (collection_count_qualified(a) and collection_count_qualified(b)))
    conflicts = set(conflicting_profiles(before, persona, module, source, a, side=side))
    conflicts.update(conflicting_profiles(after, persona, module, target, b, side=side))
    if conflicts:
        a = {**a, "profiles": {key: value for key, value in a.get("profiles", {}).items() if key not in conflicts}}
        b = {**b, "profiles": {key: value for key, value in b.get("profiles", {}).items() if key not in conflicts}}
    changes = view_changes(a, b, include_source=False)
    gaps |= bool(conflicts) or any(row["status"] not in DIFFERENCES or
                                   any(field["kind"] in FIELD_GAPS for field in row.get("fields", []))
                                   for row in changes)
    different = any(row["status"] in ("added", "removed") or
                    (row["status"] == "changed" and any(field["kind"] not in FIELD_GAPS
                     for field in row.get("fields", []))) for row in changes)
    state = "different" if different else "unresolved" if gaps else "match"
    changes += [{"identity": identity, "status": "individual_evidence_conflict"}
                for identity in sorted(conflicts)]
    return {"state": state, "gaps": gaps, "changes": changes}


def site_readiness(bundle, persona, reference, targets, checks):
    sites = {sid: scope for (_, sid), scope in unique_scopes(bundle, "site", functions={persona}).items()}
    if (reference not in sites or not 1 <= len(targets) <= 50 or len(set(targets)) != len(targets)
            or reference in targets or not set(targets) <= sites.keys() or checks not in SITE_CHECKS):
        raise ValueError("Choose a reference site and up to 50 distinct target sites for this function.")
    modules = SITE_CHECKS[checks][1]
    index = profile_views(bundle, persona, modules, {reference, *targets}, "site")
    raw_scopes = bundle["results"][persona]["scopes"]
    eligible = unique_scopes(bundle, "device", functions={persona})
    memberships = scope_memberships(raw_scopes)
    counts = Counter()
    for _, device in eligible:
        assigned = memberships.get(device, {}).get("site")
        counts[assigned if assigned in sites else None] += 1
    # Invalid or duplicate raw observations are not a count of physical devices.
    unqualified_rows = sum(s.get("kind") == "device" for s in raw_scopes) - len(eligible)
    rows = []
    for site in targets:
        results = {module: compare_profile_views(bundle, bundle, persona, module, reference, site,
                   index.get((module, reference), {}), index.get((module, site), {}), "effective")
                   for module in modules}
        differences = any(r["state"] == "different" for r in results.values())
        gaps = any(r["gaps"] for r in results.values())
        rows.append({"site": site, "name": sites[site].get("name") or site, "devices": counts[site],
                     "state": "different" if differences else "unresolved" if gaps else "match",
                     "gaps": gaps, "modules": results})
    return {"rows": rows, "unresolved_membership": counts[None], "unqualified_device_scope_rows": unqualified_rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path, help="Existing private config-audit JSON")
    parser.add_argument("--persona", required=True, help="Exact captured function, e.g. ACCESS_SWITCH")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list-sites", action="store_true", help="Write selection IDs to a new private JSON")
    mode.add_argument("--reference", help="Exact captured reference site ID")
    parser.add_argument("--target", action="append", default=[], help="Exact target site ID; repeat up to 50 times")
    parser.add_argument("--checks", choices=sorted(SITE_CHECKS))
    parser.add_argument("--output", type=Path, required=True, help="New private result JSON")
    args = parser.parse_args(argv)
    try:
        if not args.audit.is_file():
            raise ValueError("Invalid input type")
        with args.audit.open(encoding="utf-8-sig") as source:
            bundle = json.load(source)
        if (not isinstance(bundle, dict) or type(bundle.get("schema")) is not int or bundle["schema"] != 1
                or bundle.get("kind") != "configuration_audit" or not isinstance(bundle.get("results"), dict)
                or args.persona not in bundle["results"]):
            raise ValueError("Unsupported configuration audit or unknown persona")
        sites = unique_scopes(bundle, "site", functions={args.persona})
        ids = {}
        for (_, sid) in sites:
            ids.setdefault(str(sid), []).append(sid)
        # Internally distinct values that look the same on the CLI cannot be selected.
        ids = {key: values[0] for key, values in ids.items() if len(values) == 1}
        if args.list_sites:
            if args.target or args.checks:
                raise ValueError("Listing does not accept a target or check family")
            result = {"sites": [{"id": key, "name": sites[args.persona, sid].get("name") or key}
                                for key, sid in sorted(ids.items())]}
        else:
            if not args.checks or args.reference not in ids or any(t not in ids for t in args.target):
                raise ValueError("Select known scope IDs and an explicit check family")
            result = site_readiness(bundle, args.persona, ids[args.reference],
                                    [ids[t] for t in args.target], args.checks)
            result.update(reference=args.reference, checks=args.checks)
        result.update(schema=1, kind="saved_site_comparison", persona=args.persona,
                      central_api_requests=0, safe_to_apply=False)
        write_private(args.output, result)
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        print("Saved site review could not be written. Check capture, unique site IDs, selected checks and new output path.",
              file=sys.stderr)
        return 1
    print("Private saved-site review written; no connection or device change.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
