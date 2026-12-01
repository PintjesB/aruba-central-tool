"""Offline comparison of residual role VLAN fields across exact saved scopes.

No Central calls, no deployment inference, and no removal of graph edges.
The optional control role is selected explicitly, never by fuzzy matching.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from .advanced_review import effective_views, unique_scope_views
from .central_tool import canonical, parse_reference_ids, profile_body, write_private
from .consolidation import scope_memberships
from .dependency_evidence import reference_review
from .standard_evidence import collection_count_qualified, conflicting_profiles

FIELDS = (
    ("access-vlan-id",), ("access-vlan-name",), ("vlan-type",),
    ("vlan-parameters", "access-vlan"), ("vlan-parameters", "access-vlan-name"),
    ("vlan-parameters", "wired-access-vlan-id"),
    ("vlan-parameters", "wired-access-vlan-name"),
    ("vlan-parameters", "vlan-type"), ("vlan-parameters", "named-vlan"),
    ("vlan-parameters", "vlan"),
)
SWITCHES = {"ACCESS_SWITCH", "AGG_SWITCH", "CORE_SWITCH"}


def field(body, path):
    value = body
    for part in path:
        if not isinstance(value, dict) or part not in value:
            return {"state": "omitted"}
        value = value[part]
    if value is None:
        return {"state": "null"}
    if isinstance(value, str) and not value.strip():
        return {"state": "empty"}
    if type(value) in (str, int, bool):
        return {"state": "explicit", "value": value}
    return {"state": "structured"}


def inspect(bundle, persona, scope, view, side, identity, vlans):
    result = {"status": "view_unqualified"}
    if view.get("status") != "list_parsed":
        return result
    if identity in conflicting_profiles(bundle, persona, "roles", scope, view, {identity}, side=side):
        return {"status": "individual_conflict"}
    raw = view.get("profiles", {}).get(identity)
    if not isinstance(raw, dict):
        return {"status": "count_confirmed_absence" if collection_count_qualified(view) else "not_observed"}
    body = profile_body(raw)
    fields = {"/".join(p): field(body, p) for p in FIELDS}
    nested = fields["vlan-parameters/wired-access-vlan-id"]
    value = nested.get("value")
    vid = str(value) if type(value) in (int, str) and parse_reference_ids(value) == {str(value)} else None
    target = "id_unqualified"
    if vid is not None:
        if vlans.get("status") != "list_parsed":
            target = "vlan_view_unqualified"
        elif vid in conflicting_profiles(bundle, persona, "layer2-vlan", scope, vlans, {vid}, side=side):
            target = "vlan_individual_conflict"
        elif isinstance(vlans.get("profiles", {}).get(vid), dict):
            target = "vlan_identity_observed"
        else:
            target = "vlan_count_confirmed_absence" if collection_count_qualified(vlans) else "vlan_not_observed"
    ann = raw.get("@", {})
    if not isinstance(ann, dict):
        ann = {}
    return {"status": "observed", "fields": fields, "numeric_target": target,
            "inherited": ann.get("aruba-annotation:inherited"),
            "object_type": ann.get("aruba-annotation:object_type"),
            "gpid": body.get("gpid", body.get("gp-id"))}


def compare(bundle, references, control=None):
    pending = [r for r in references if r.get("source_module") == "roles"
               and r.get("target_module") == "layer2-vlan"
               and tuple(r.get("path", ())) == ("vlan-parameters", "access-vlan-name")
               and not reference_review(r)[1]]
    identities = {r["source"] for r in pending}
    library = bundle.get("library", {}).get("modules", {})
    rows = []
    for identity in sorted(identities | ({control} if control else set())):
        label = "residual" if identity in identities else "control"
        base = inspect(bundle, "Library", "", library.get("roles", {}), "library",
                       identity, library.get("layer2-vlan", {}))
        rows.append({"role": identity, "group": label, "context": "library", **base})
        for persona, entry in sorted(bundle.get("results", {}).items()):
            if persona not in SWITCHES:
                continue
            views = effective_views(entry)
            local = unique_scope_views(entry["modules"].get("roles", {}).get("scope_results", []), "local_view")
            memberships = scope_memberships(entry["scopes"])
            scope_counts = Counter(s["id"] for s in entry["scopes"])
            device_ids = {r["scope"] for r in pending if r.get("persona") == persona
                          and r.get("source_scope_kind") == "device"}
            site_ids = {memberships.get(sid, {}).get("site") for sid in device_ids} - {None}
            for kind, selected in (("site", site_ids), ("device", device_ids)):
                for sid in sorted(selected, key=str):
                    if scope_counts[sid] != 1:
                        rows.append({"role": identity, "group": label, "context": kind,
                                     "scope": sid, "status": "scope_ambiguous"})
                        continue
                    data = inspect(bundle, persona, sid, views.get("roles", {}).get(sid, {}),
                                   "effective", identity, views.get("layer2-vlan", {}).get(sid, {}))
                    direct = inspect(bundle, persona, sid, local.get(sid, {}), "local", identity, {})
                    rows.append({"role": identity, "group": label, "context": kind, "scope": sid,
                                 **data, "local_status": direct["status"],
                                 "library_fields_equal": data["status"] == base["status"] == "observed"
                                 and canonical(data["fields"]) == canonical(base["fields"])})
    groups = []
    for group in ("residual", "control"):
        for context in ("library", "site", "device"):
            selected = [r for r in rows if r["group"] == group and r["context"] == context]
            if not selected:
                continue
            observed = [r for r in selected if r["status"] == "observed"]
            groups.append({"group": group, "context": context,
                           "status_counts": dict(Counter(r["status"] for r in selected)),
                           "numeric_target_counts": dict(Counter(r["numeric_target"] for r in observed)),
                           "distinct_field_signatures": len({canonical(r["fields"]) for r in observed}),
                           "distinct_wired_ids": len({canonical(r["fields"]["vlan-parameters/wired-access-vlan-id"])
                                                      for r in observed if r["fields"]["vlan-parameters/wired-access-vlan-id"]["state"] == "explicit"}),
                           "matching_library_fields": sum(r.get("library_fields_equal", False) for r in observed),
                           "inherited_true": sum(r.get("inherited") is True for r in observed),
                           "shared_object": sum(r.get("object_type") == "SHARED" for r in observed),
                           "local_status_counts": dict(Counter(r["local_status"] for r in selected if "local_status" in r)),
                           "field_states": {"/".join(p): dict(Counter(r["fields"]["/".join(p)]["state"] for r in observed))
                                            for p in FIELDS}})
    return {"schema": 1, "kind": "anonymous_residual_role_scope_comparison",
            "remaining_role_observations": len(pending), "distinct_roles": len(identities),
            "groups": groups, "central_mutations": 0, "logical_get_attempts": 0,
            "complete": False, "safe_to_apply": False}, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--snapshot")
    parser.add_argument("--control-role")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--private-output", type=Path, required=True)
    args = parser.parse_args()
    if args.output == args.private_output or any(p.exists() or p.is_symlink() for p in (args.output, args.private_output)):
        parser.error("Choose distinct new filenames")
    from .config_app import Workspace, audit_files
    from .review_dispositions import snapshot_binding
    try:
        w = Workspace(args.directory)
        files = audit_files(w.directory)
        if not files:
            raise ValueError("No saved capture")
        name = args.snapshot or files[0].name
        bundle = w.reviewed_snapshot(name)
        binding = snapshot_binding(w, name, bundle)
        report, rows = compare(bundle, w.advanced_snapshot(bundle)["references"], args.control_role)
        if snapshot_binding(w, name, bundle) != binding:
            raise ValueError("Capture changed")
        report["same_capture_verified"] = True
        write_private(args.private_output, {"schema": 1, "kind": "private_residual_role_scope_comparison",
                                           "rows": rows, "safe_to_apply": False})
        write_private(args.output, report)
        print(json.dumps(report, indent=2))
    except (ValueError, KeyError, TypeError, RuntimeError, OSError):
        parser.exit(1, "Offline comparison blocked; verify capture and output paths.\n")


if __name__ == "__main__":
    main()
