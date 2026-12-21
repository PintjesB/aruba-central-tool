"""Compare captured switch configuration before and after a replacement without connecting to Central."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys

from .central_tool import (PERSONAS, canonical, device_identity, health_serial, interpret_vlan_instance,
                           parse_reference_ids, profile_body, scope_id, write_private)
from .standard_evidence import collection_count_qualified
from .configuration_history import snapshot_identity_checks
from .site_comparison import compare_profile_views, mixed_capture, profile_views, reported_id, unique_scopes


SWITCH_MODULES = (
    "layer2-vlan", "ethernet-interfaces", "portchannels", "vlan-interfaces", "sw-port-profiles",
)


def capture_time(bundle):
    try:
        instant = datetime.fromisoformat(bundle["captured_at"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("Both inputs need recorded timestamp offsets.") from None
    if instant.utcoffset() is None:
        raise ValueError("Both inputs need recorded timestamp offsets.")
    return instant


def serial_options(row):
    """Count even competing aliases from rows which cannot qualify as a whole."""
    return {row[k].casefold() for k in ("serial", "serialNumber") if isinstance(row.get(k), str)}


def scope_options(row):
    return {sid for key in ("scopeId", "scopeID") if (sid := reported_id(row.get(key)))}


def device_functions(row):
    return {device_identity({key: row[key]})["persona"]
            for key in ("deviceFunction", "device-function", "persona") if key in row}


def inventory_identities(bundle):
    """Return unique, mutually corroborated serial/scope pairs, not guessed aliases."""
    scopes, serials, candidates = Counter(), Counter(), {}
    for record in bundle.get("inventory", []):
        raw = record.get("inventory") if isinstance(record, dict) else None
        if not isinstance(raw, dict):
            continue
        scopes.update(scope_options(raw))
        serials.update(serial_options(raw))
        serial = health_serial(raw)
        if serial is None:
            continue
        try:
            sid = scope_id(raw)
        except ValueError:
            continue
        candidates[sid] = (serial.casefold(), device_functions(raw))
    return {sid: entry for sid, entry in candidates.items() if scopes[sid] == serials[entry[0]] == 1}


def selectable_switches(bundle, persona, identities):
    scopes = unique_scopes(bundle, "device", functions={persona})
    serials, aliased_scopes = Counter(), Counter()
    for scope in bundle["results"][persona]["scopes"]:
        metadata = scope.get("metadata")
        ids = {reported_id(scope.get("id"))}
        if scope.get("kind") == "device" and isinstance(metadata, dict):
            serials.update(serial_options(metadata))
            ids.update(scope_options(metadata))
        aliased_scopes.update(ids - {None})
    output = {}
    for (_, sid), scope in scopes.items():
        metadata = scope.get("metadata")
        serial = health_serial(metadata)
        inventory = identities.get(sid)
        if (serial is None or not inventory or inventory[0] != serial.casefold()
                or serials[serial.casefold()] != 1 or aliased_scopes[sid] != 1):
            continue
        if inventory[1] - {persona} or device_functions(metadata) - {persona}:
            continue
        try:
            if scope_id(metadata) != sid:
                continue
        except ValueError:
            continue
        name = scope.get("name")
        output[sid] = {"id": sid, "name": name if isinstance(name, str) and 0 < len(name) <= 256 else sid,
                       "serial": serial}
    return output


def change_location(change):
    # No raw config values, unrecognized source statuses or whole profile bodies.
    return {"identity": change["identity"], "status": change["status"],
            **({"capture": change["capture"]} if "capture" in change else {}),
            "fields": [{"path": field["path"], "kind": field["kind"]} for field in change.get("fields", [])]}


def augment_fields(base, detail):
    """Add missing fields from the same observation source; never choose between conflicts."""
    output = dict(base)
    for key, value in detail.items():
        if key not in base:
            output[key] = value
        elif isinstance(base[key], dict) and isinstance(value, dict):
            output[key] = augment_fields(base[key], value)
        elif canonical(base[key]) != canonical(value):
            raise ValueError("VLAN collection and individual evidence disagree.")
    return output


def source_consistent(annotations, persona, sid, side):
    """Treat explicit contradictory source tags as gaps, not as selectable evidence."""
    if not isinstance(annotations, dict):
        return False
    function = annotations.get("aruba-annotation:device_function", persona)
    inherited = annotations.get("aruba-annotation:inherited", False)
    object_type = annotations.get("aruba-annotation:object_type")
    source_scope = reported_id(annotations.get("aruba-annotation:scope_id", sid))
    if function != persona or type(inherited) is not bool or not source_scope:
        return False
    if side == "local":
        return not inherited and source_scope == sid and annotations.get("aruba-annotation:object_type", "LOCAL") == "LOCAL"
    # Inherited/shared effective profiles may legitimately originate elsewhere.
    return source_scope == sid or inherited or object_type == "SHARED"


def sources_agree(collection, individual):
    """Two explicit origins must agree before one can supplement the other."""
    for name in ("scope_id", "device_function", "object_type", "inherited", "is_default"):
        key = "aruba-annotation:" + name
        if key not in collection or key not in individual:
            continue
        left, right = collection[key], individual[key]
        if name == "scope_id":
            left, right = reported_id(left), reported_id(right)
        if canonical(left) != canonical(right):
            return False
    return True


def qualified_view(bundle, persona, sid, side, module, view, *, require_vlan_fields=True):
    """Validate explicit collection tags and exact saved VLAN-by-ID provenance."""
    if view.get("status") != "list_parsed":
        return view, {}, set()
    profiles = dict(view["profiles"])
    gaps = {identity: "profile_source_unverified" for identity, profile in profiles.items()
            if not source_consistent(profile.get("@", {}), persona, sid, side)}
    quarantine = set(gaps)
    if module != "layer2-vlan":
        return view, gaps, quarantine
    details = (bundle.get("vlan_instance_details") or {}).get(persona, {}).get(sid, {})
    for vid, sides in details.items():
        if not isinstance(sides, dict):
            gaps[""] = "vlan_instance_unverified"
            continue
        if side not in sides:
            continue
        if parse_reference_ids(vid) != {vid}:
            gaps[""] = "vlan_instance_identity_unverified"
            continue
        if vid in quarantine:
            continue
        row = sides[side]
        if (not isinstance(row, dict) or row.get("status") != "observed"
                or not isinstance(row.get("raw"), dict)):
            gaps[vid] = "vlan_instance_unverified"
            continue
        observed = interpret_vlan_instance(row["raw"], vid, side == "effective")
        if (observed["status"] != "observed"
                or not source_consistent(observed.get("annotations"), persona, sid, side)
                or canonical(observed.get("profile")) != canonical(row.get("profile"))):
            gaps[vid] = "vlan_instance_unverified"
            continue
        if vid not in profiles:
            gaps[vid] = ("vlan_instance_collection_conflict" if collection_count_qualified(view)
                         else "vlan_presence_unverified")
            quarantine.add(vid)
            continue
        if not sources_agree(profiles[vid].get("@", {}), observed["annotations"]):
            gaps[vid] = "vlan_instance_source_conflict"
            quarantine.add(vid)
            continue
        try:
            profiles[vid] = augment_fields(profile_body(profiles[vid]), observed["profile"])
        except ValueError:
            gaps[vid] = "vlan_instance_collection_conflict"
            quarantine.add(vid)
    if require_vlan_fields:
        for vid, body in profiles.items():
            if not isinstance(body.get("name"), str) or type(body.get("enable")) is not bool:
                gaps.setdefault(vid, "vlan_fields_unobserved")
    return {**view, "profiles": profiles}, gaps, quarantine


def replacement_comparison(before, after, persona, module, source, target, left, right, side):
    key = side + "_view"
    first, a_gaps, a_unusable = qualified_view(before, persona, source, side, module, left.get(key) or {})
    second, b_gaps, b_unusable = qualified_view(after, persona, target, side, module, right.get(key) or {})
    excluded = a_unusable | b_unusable
    def usable(view):
        if view.get("status") != "list_parsed":
            return view
        return {**view, "profiles": {vid: p for vid, p in view["profiles"].items() if vid not in excluded}}
    result = compare_profile_views(before, after, persona, module, source, target,
                                   {key: usable(first)}, {key: usable(second)}, side)
    if a_gaps or b_gaps:
        result["gaps"] = True
        if result["state"] == "match":
            result["state"] = "unresolved"
        result["changes"] += [
            {"identity": vid, "status": status, "capture": capture}
            for capture, gaps in (("before", a_gaps), ("after", b_gaps))
            for vid, status in sorted(gaps.items())
        ]
    return result


def replacement_review(before, after, persona, source, target):
    if capture_time(before) >= capture_time(after):
        raise ValueError("The replacement capture must be later than the source capture.")
    before_inventory, after_inventory = map(inventory_identities, (before, after))
    original = selectable_switches(before, persona, before_inventory).get(source)
    replacement = selectable_switches(after, persona, after_inventory).get(target)
    if not original or not replacement:
        raise ValueError("Choose unambiguous inventory-backed switch IDs in both captures.")
    selected_serials = {original["serial"].casefold(), replacement["serial"].casefold()}
    if len(selected_serials) != 2:
        raise ValueError("Use two distinct captured switch serials.")
    snapshot_identity_checks(before, after)
    anchors = ({serial for serial, _ in before_inventory.values()}
               & {serial for serial, _ in after_inventory.values()}) - selected_serials
    if not anchors:
        raise ValueError("No other unambiguous common serial supports comparing these captures.")

    modules = SWITCH_MODULES
    if any("switch-system" in bundle["results"][persona]["modules"] for bundle in (before, after)):
        modules = (*modules, "switch-system")
    left = profile_views(before, persona, modules, {source}, "device")
    right = profile_views(after, persona, modules, {target}, "device")
    checks = {}
    for module in modules:
        checks[module] = {}
        for side in ("effective", "local"):
            result = replacement_comparison(before, after, persona, module, source, target,
                                            left.get((module, source), {}), right.get((module, target), {}), side)
            result["changes"] = [change_location(change) for change in result["changes"]]
            checks[module][side] = result
    return {"source": original, "replacement": replacement,
            "before_captured_at": before["captured_at"], "after_captured_at": after["captured_at"],
            "mixed_capture_times": mixed_capture(before) or mixed_capture(after),
            "continuity": {"common_other_serial_count": len(anchors), "same_tenant_verified": False},
            "modules": checks}


def read_capture(path, persona):
    if not path.is_file():
        raise ValueError("Choose an existing saved configuration audit file.")
    with path.open(encoding="utf-8-sig") as file:
        data = json.load(file)
    if (not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != 1
            or data.get("kind") != "configuration_audit" or not isinstance(data.get("results"), dict)
            or persona not in data["results"]):
        raise ValueError("Choose a supported configuration audit containing the selected switch function.")
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Existing privately stored source configuration audit JSON")
    parser.add_argument("--persona", required=True, choices=sorted(PERSONAS), help="Captured switch function")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list-switches", action="store_true", help="List selectable switches in the source capture")
    mode.add_argument("--after", type=Path, help="Later existing private configuration audit JSON")
    parser.add_argument("--source", help="Exact source scope ID")
    parser.add_argument("--target", help="Exact replacement scope ID")
    parser.add_argument("--confirm-same-tenant", action="store_true", help="Confirm both are your same tenant's captures")
    parser.add_argument("--output", type=Path, required=True, help="New private result JSON")
    args = parser.parse_args(argv)
    try:
        before = read_capture(args.before, args.persona)
        if args.list_switches:
            if args.source is not None or args.target is not None or args.confirm_same_tenant:
                raise ValueError("Listing does not accept a replacement selection or confirmation.")
            selectable = selectable_switches(before, args.persona, inventory_identities(before))
            report = {"switches": [selectable[sid] for sid in sorted(selectable)]}
        else:
            if not (args.source and args.target and args.confirm_same_tenant):
                raise ValueError("Select both scope IDs and confirm the captures came from the same tenant.")
            after = read_capture(args.after, args.persona)
            report = replacement_review(before, after, args.persona, args.source, args.target)
        report.update(schema=1, kind="saved_switch_replacement", persona=args.persona,
                      central_api_requests=0, safe_to_apply=False)
        write_private(args.output, report)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        # Selected, bounded messages are useful; never print raw parser errors or file paths.
        explanation = str(exc) if type(exc) is ValueError and not isinstance(exc, UnicodeError) else ""
        if explanation not in _EXPECTED_ERRORS:
            explanation = "Check your capture format and use a new private output path."
        print(f"Replacement review not written: {explanation}", file=sys.stderr)
        return 1
    print("Private switch replacement review written; no device connection or change.")
    return 0


_EXPECTED_ERRORS = {
    "Both inputs need recorded timestamp offsets.",
    "The replacement capture must be later than the source capture.",
    "Choose unambiguous inventory-backed switch IDs in both captures.",
    "Use two distinct captured switch serials.",
    "Different or unavailable API regions",
    "Different or unavailable Global scope identity",
    "No common unambiguous device serial; tenant comparison not established",
    "No other unambiguous common serial supports comparing these captures.",
    "Choose an existing saved configuration audit file.",
    "Choose a supported configuration audit containing the selected switch function.",
    "Listing does not accept a replacement selection or confirmation.",
    "Select both scope IDs and confirm the captures came from the same tenant.",
}


if __name__ == "__main__":
    raise SystemExit(main())
