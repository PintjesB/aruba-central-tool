"""Offline reconciliation of asset CSV rows and identities in one saved audit."""
import csv
import io
import json
import os
import re
from collections import Counter, defaultdict

from .central_tool import health_serial

CSV_BYTES = 128 * 1024
CSV_ROWS = 5000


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
        # Additional contradictory scope evidence must not turn a single-site
        # discrepancy back into a clean match merely because siteName exists.
        if len(matches) > 1:
            site = ""
        elif len(matches) == 1:
            _, label = next(iter(matches))
            site = label if label and (not site or site.casefold() == label.casefold()) else ""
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


def reconciliation_csv(rows):
    output = io.StringIO(newline="")
    output.write("\ufeff")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    columns = ("serial", "name", "site", "model")
    writer.writerow(("Result", "Asset CSV row", *(f"Asset {key}" for key in columns),
                     *(f"Captured {key}" for key in columns), "Review", "CSV copies", "Captured copies"))
    formula = re.compile(r"^[\s\ufeff\x00-\x1f]*[=+\-@]|^[\t\r\n]")
    for row in rows:
        asset, captured = row["asset"], row["captured"]
        values = (row["state"], asset.get("row", ""), *(asset.get(k, "") for k in columns),
                  *(captured.get(k, "") for k in columns),
                  ", ".join(f"{key}: {status}" for key, status in row["fields"]), *row.get("duplicates", ("", "")))
        writer.writerow("'" + value if isinstance(value, str) and formula.match(value) else value for value in values)
    return output.getvalue()


def compare_files(audit_path, assets_path, output_path):
    """No vendor client, network, or writes to inputs; create only a new report."""
    if not audit_path.is_file() or not assets_path.is_file():
        raise ValueError("Both inputs must be regular files")
    with assets_path.open("rb") as stream:
        raw = stream.read(CSV_BYTES + 1)
    if len(raw) > CSV_BYTES:
        raise ValueError("Use an asset CSV of 128 KiB or less")
    asset_csv = raw.decode("utf-8-sig")
    with audit_path.open(encoding="utf-8-sig") as stream:
        bundle = json.load(stream)
    if (not isinstance(bundle, dict) or type(bundle.get("schema")) is not int
            or bundle["schema"] != 1 or bundle.get("kind") != "configuration_audit"
            or not isinstance(bundle.get("inventory"), list) or not isinstance(bundle.get("results"), dict)):
        raise ValueError("Expected a supported saved configuration audit with inventory")
    for entry in bundle["results"].values():
        if not isinstance(entry, dict) or not isinstance(entry.get("scopes"), list):
            raise ValueError("Missing or invalid scope list")
        for scope in entry["scopes"]:
            if (not isinstance(scope, dict) or type(scope.get("id")) not in (int, str)
                    or not isinstance(scope.get("kind"), str) or
                    (scope.get("metadata") is not None and not isinstance(scope["metadata"], dict))):
                raise ValueError("Invalid scope information")
    report = reconciliation_csv(reconcile_inventory(bundle, asset_csv))
    fd = os.open(output_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
        stream.write(report)
