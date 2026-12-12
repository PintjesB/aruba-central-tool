"""Read-only comparisons and reconciliation for operational workflows."""
import csv
import io
import re
from collections import Counter, defaultdict
from datetime import datetime

from .central_tool import CONFIG_MODULES, PERSONAS, health_serial, scope_id
from .configuration_history import view_changes
from .consolidation import scope_memberships
from .module_contract_register import identity_matches
from .standard_evidence import collection_count_qualified, conflicting_profiles

CSV_BYTES = 128 * 1024
CSV_ROWS = 5000
SWITCH_FUNCTIONS = PERSONAS
SWITCH_CHECKS = (
    "layer2-vlan", "ethernet-interfaces", "portchannels", "vlan-interfaces", "sw-port-profiles",
)
SITE_CHECKS = {
    "switching": ("Switching", ("layer2-vlan", "sw-port-profiles")),
    "vlans": ("VLANs", ("layer2-vlan",)),
    "routing": ("Routing", ("vlan-interfaces", "vrfs", "static-route")),
    "wireless": ("Wireless", ("wlan-ssids",)),
    "services": ("Shared services", ("dns", "ntp", "roles")),
}
DIFFERENCES = {"added", "removed", "changed"}
FIELD_GAPS = {"missing_local", "missing_reference", "null_vs_value"}


def capture_time(value):
    """Use a recorded, timezone-aware capture instant for interval claims."""
    try:
        instant = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return instant if instant.utcoffset() is not None else None


def mixed_capture(bundle):
    return bool((bundle.get("collection_checkpoint") or {}).get("mixed_capture_times"))


def unique_scopes(bundle, kind, *, functions=None):
    """Selection keys are exact function/scope pairs, with ambiguous IDs excluded."""
    scopes = {}
    for persona, entry in bundle["results"].items():
        if functions is not None and persona not in functions:
            continue
        counts = Counter(s["id"] for s in entry["scopes"])
        scopes.update({(persona, s["id"]): s for s in entry["scopes"]
                       if s["kind"] == kind and counts[s["id"]] == 1})
    return scopes


def profile_views(bundle, persona, modules, scopes, kind):
    """Index the requested reads once while preserving duplicate-read ambiguity."""
    index = {}
    for module in modules:
        field, functions, device_only = CONFIG_MODULES[module]
        if persona not in functions or (device_only and kind != "device"):
            continue
        records = bundle["results"][persona]["modules"].get(module, {}).get("scope_results", [])
        for record in records:
            scope = record["scope"]
            if scope not in scopes:
                continue
            key = module, scope
            if key in index or record.get("scope_kind") != kind:
                index[key] = {}
                continue
            index[key] = {}
            for side in ("effective_view", "local_view"):
                view = record.get(side)
                if not isinstance(view, dict):
                    continue
                if view.get("status") == "list_parsed":
                    profiles = view.get("profiles")
                    if not isinstance(profiles, dict) or not all(
                            identity_matches(identity, body, field) for identity, body in profiles.items()):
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


def replacement_review(before, after, persona, source, target):
    devices = unique_scopes(before, "device", functions=SWITCH_FUNCTIONS)
    if (persona, source) not in devices:
        raise ValueError("Choose an unambiguous captured source switch.")
    reference = devices[persona, source]
    old = capture_time(before.get("captured_at"))
    new = capture_time(after.get("captured_at")) if after is not None else None
    reference_serial = health_serial(reference.get("metadata"))
    candidate = None
    if after is not None:
        from .configuration_history import snapshot_identity_checks
        snapshot_identity_checks(before, after)
        if old is None or new is None or old >= new:
            raise ValueError("Choose a later snapshot with a recorded capture time.")
        candidate = unique_scopes(after, "device", functions={persona}).get((persona, target))
        if candidate is None:
            raise ValueError("Choose an unambiguous replacement of the same captured switch function.")
        candidate_serial = health_serial(candidate.get("metadata"))
        if not reference_serial or not candidate_serial or reference_serial.casefold() == candidate_serial.casefold():
            raise ValueError("The source and replacement need distinct captured serials.")
        for bundle, serial, sid in ((before, reference_serial, source), (after, candidate_serial, target)):
            matches = 0
            for record in bundle.get("inventory", []):
                raw = record.get("inventory") if isinstance(record, dict) else None
                same_serial = (health_serial(raw) or "").casefold() == serial.casefold()
                try:
                    same_scope = scope_id(raw) == sid
                except ValueError:
                    same_scope = False
                if same_serial != same_scope:
                    raise ValueError("The selected switch identity is ambiguous in its captured inventory.")
                matches += same_serial
            if matches != 1:
                raise ValueError("The selected switch serial is missing or ambiguous in its captured inventory.")
    elif target:
        raise ValueError("Choose a verification snapshot before selecting the replacement.")
    modules = SWITCH_CHECKS
    if "switch-system" in before["results"][persona]["modules"]:
        modules = (*modules, "switch-system")
    baseline = profile_views(before, persona, modules, {source}, "device")
    observed = profile_views(after, persona, modules, {target}, "device") if candidate is not None else {}
    rows = []
    for module in modules:
        left = baseline.get((module, source), {})
        local = left.get("local_view") or {}
        saved = local.get("profiles", {}) if local.get("status") == "list_parsed" else {}
        checks = {}
        if candidate is not None:
            right = observed.get((module, target), {})
            checks = {side: compare_profile_views(before, after, persona, module, source, target, left, right, side)
                      for side in ("effective", "local")}
        rows.append({"module": module, "saved": sorted(saved), "saved_counted": collection_count_qualified(local),
                     "checks": checks})
    memberships = scope_memberships(before["results"][persona]["scopes"]).get(source, {})
    current_memberships = (scope_memberships(after["results"][persona]["scopes"]).get(target, {})
                           if candidate is not None else {})
    return {"reference": reference, "candidate": candidate, "rows": rows,
            "source_memberships": memberships, "candidate_memberships": current_memberships,
            "mixed": mixed_capture(before) or (after is not None and mixed_capture(after))}


def site_readiness(bundle, persona, reference, targets, checks):
    sites = {sid: scope for (_, sid), scope in unique_scopes(bundle, "site", functions={persona}).items()}
    if (reference not in sites or not 1 <= len(targets) <= 50 or len(set(targets)) != len(targets)
            or reference in targets or not set(targets) <= sites.keys() or checks not in SITE_CHECKS):
        raise ValueError("Choose a reference site and up to 50 distinct target sites for this function.")
    modules = SITE_CHECKS[checks][1]
    index = profile_views(bundle, persona, modules, {reference, *targets}, "site")
    memberships = scope_memberships(bundle["results"][persona]["scopes"])
    counts = Counter(record["site"] for record in memberships.values())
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
    return {"rows": rows, "unresolved_membership": counts[None]}


def csv_inventory(value):
    """Read an explicit serial column and optional name, site and model columns."""
    if len(value.encode("utf-8")) > CSV_BYTES or "\x00" in value:
        raise ValueError("Use a UTF-8 CSV of 128 KiB or less.")
    reader = csv.reader(io.StringIO(value.removeprefix("\ufeff"), newline=""), strict=True)
    records = []
    try:
        header = [column.strip().casefold() for column in next(reader, [])]
        header = ["serial" if name == "serial_number" else name for name in header]
        if "serial" not in header or len(header) > 64 or len(set(header)) != len(header):
            raise ValueError("CSV needs a unique serial column. Optional columns are name, site, and model.")
        for fields in reader:
            if not any(field.strip() for field in fields):
                continue
            if len(records) >= CSV_ROWS or len(fields) != len(header) or any(len(field) > 4096 for field in fields):
                raise ValueError("Check CSV column counts and use at most 5,000 records.")
            columns = dict(zip(header, fields))
            row = {key: columns.get(key, "").strip() for key in ("serial", "name", "site", "model")}
            row["row"] = reader.line_num
            records.append(row)
    except csv.Error:
        raise ValueError("Invalid CSV quoting or field size.") from None
    if not records:
        raise ValueError("Add at least one asset row below the CSV headers.")
    return records


def site_identifier(value):
    if type(value) in (str, int) and str(value).isascii() and str(value).isdigit():
        return str(value).lstrip("0") or "0"
    return None


def captured_inventory(bundle):
    """Use the inventory row's own siteName or unambiguous siteId evidence."""
    sites = defaultdict(set)
    for entry in bundle["results"].values():
        counts = Counter(scope["id"] for scope in entry["scopes"])
        for scope in entry["scopes"]:
            if scope["kind"] != "site":
                continue
            sid = scope["id"]
            entity = site_identifier((scope.get("metadata") or {}).get("id", sid))
            if entity is not None:
                label = scope.get("name")
                sites[entity].add((sid, label.strip() if counts[sid] == 1 and isinstance(label, str) else ""))
    rows = []
    for record in bundle.get("inventory") or []:
        raw = record.get("inventory") if isinstance(record, dict) else None
        raw = raw if isinstance(raw, dict) else {}
        matches = sites.get(site_identifier(raw.get("siteId")), set())
        site = raw["siteName"].strip() if isinstance(raw.get("siteName"), str) else ""
        if len(matches) == 1:
            _, label = next(iter(matches))
            site = "" if site and label and site.casefold() != label.casefold() else site or label
        model_values = {raw[k].strip() for k in ("model", "modelName", "deviceModel")
                        if isinstance(raw.get(k), str) and raw[k].strip()}
        rows.append({"serial": health_serial(raw) or "",
                     "name": raw["deviceName"].strip() if isinstance(raw.get("deviceName"), str) else "",
                     "site": site,
                     "model": next(iter(model_values)) if len(model_values) == 1 else ""})
    return rows


def reconcile_inventory(bundle, value):
    imported = csv_inventory(value)
    captured = captured_inventory(bundle)
    assets, inventory = defaultdict(list), defaultdict(list)
    rows = []
    for source, records, invalid in ((assets, imported, "asset_serial_unknown"),
                                     (inventory, captured, "captured_serial_unknown")):
        for record in records:
            serial = health_serial({"serial": record["serial"]})
            if serial:
                source[serial.casefold()].append(record)
            else:
                rows.append({"state": invalid, "asset": record if source is assets else {},
                             "captured": record if source is inventory else {}, "fields": []})
    for serial in sorted(assets.keys() | inventory.keys()):
        left, right = assets.get(serial, []), inventory.get(serial, [])
        if len(left) > 1 or len(right) > 1:
            rows.append({"state": "duplicate_serial", "asset": {"serial": (left or right)[0]["serial"]},
                         "captured": {}, "fields": [],
                         "duplicates": (len(left), len(right))})
            continue
        asset, device = left[0] if left else {}, right[0] if right else {}
        fields = []
        if not device:
            state = "asset_only"
        elif not asset:
            state = "captured_only"
        else:
            fields = [(key, "unavailable" if not device[key] else "different")
                      for key in ("name", "site", "model")
                      if asset[key] and asset[key].casefold() != device[key].strip().casefold()]
            state = ("different" if any(status == "different" for _, status in fields)
                     else "unresolved" if fields else "match")
        rows.append({"state": state, "asset": asset, "captured": device, "fields": fields})
    return sorted(rows, key=lambda row: row["state"] == "match")


def reconciliation_csv(rows, labels):
    output = io.StringIO(newline="")
    output.write("\ufeff")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    columns = ("serial", "name", "site", "model")
    writer.writerow(("Result", "Asset CSV row", *(f"Asset {key}" for key in columns),
                     *(f"Captured {key}" for key in columns), "Review", "CSV copies", "Captured copies"))
    formula = re.compile(r"^[\s\ufeff\x00-\x1f]*[=+\-@]|^[\t\r\n]")
    for row in rows:
        asset, captured = row["asset"], row["captured"]
        values = (labels[row["state"]], asset.get("row", ""), *(asset.get(k, "") for k in columns),
                  *(captured.get(k, "") for k in columns),
                  ", ".join(f"{key}: {status}" for key, status in row["fields"]), *row.get("duplicates", ("", "")))
        writer.writerow("'" + value if isinstance(value, str) and formula.match(value) else value for value in values)
    return output.getvalue()
