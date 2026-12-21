"""Compare captured switch configuration before and after a replacement without connecting to Central."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys

from .central_tool import PERSONAS, health_serial, scope_id, write_private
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


def inventory_identities(bundle):
    """Return unique, mutually corroborated serial/scope pairs, not guessed aliases."""
    scopes, serials, candidates = Counter(), Counter(), {}
    for record in bundle.get("inventory", []):
        raw = record.get("inventory") if isinstance(record, dict) else None
        if not isinstance(raw, dict):
            continue
        scopes.update({sid for key in ("scopeId", "scopeID") if (sid := reported_id(raw.get(key)))})
        serials.update(serial_options(raw))
        serial = health_serial(raw)
        if serial is None:
            continue
        try:
            sid = scope_id(raw)
        except ValueError:
            continue
        candidates[sid] = serial.casefold()
    return {sid: serial for sid, serial in candidates.items() if scopes[sid] == serials[serial] == 1}


def selectable_switches(bundle, persona, identities):
    scopes = unique_scopes(bundle, "device", functions={persona})
    serials = Counter()
    for scope in bundle["results"][persona]["scopes"]:
        metadata = scope.get("metadata")
        if scope.get("kind") == "device" and isinstance(metadata, dict):
            serials.update(serial_options(metadata))
    output = {}
    for (_, sid), scope in scopes.items():
        metadata = scope.get("metadata")
        serial = health_serial(metadata)
        if serial is None or identities.get(sid) != serial.casefold() or serials[serial.casefold()] != 1:
            continue
        try:
            if scope_id(metadata) != sid:
                continue
        except ValueError:
            continue
        output[sid] = {"id": sid, "name": scope.get("name") or sid, "serial": serial}
    return output


def change_location(change):
    # No raw config values or whole profile bodies are needed for a verification handoff.
    return {key: change[key] for key in ("identity", "status", "before_status", "after_status") if key in change} | {
        "fields": [{"path": field["path"], "kind": field["kind"]} for field in change.get("fields", [])]
    }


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
    anchors = (set(before_inventory.values()) & set(after_inventory.values())) - selected_serials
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
            result = compare_profile_views(before, after, persona, module, source, target,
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
