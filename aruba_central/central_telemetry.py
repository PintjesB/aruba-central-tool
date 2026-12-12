"""Bounded New Central v1 readings for unambiguous in-scope inventory only."""

import re
from collections import Counter
from datetime import UTC, datetime
from urllib.parse import quote

from .api_coverage import TELEMETRY_PATHS
from .central_tool import (
    AP_PERSONAS,
    GATEWAY_PERSONAS,
    PERSONAS,
    APIError,
    audit_progress,
    health_serial,
)
from .network_telemetry import RANGES, number

RADIO_LIMIT = 32


def numeric(value, lo=0, hi=100):
    if isinstance(value, str) and re.fullmatch(r"-?\d{1,9}(?:\.\d{1,8})?", value):
        value = float(value)
    return value if number(value) and lo <= value <= hi else None


def pages(client, path, size, limit):
    rows = []
    cursors = set()
    params = {"limit": size}
    total = None
    for _ in range(limit):
        try:
            response = client.get(path, **params)
        except APIError as exc:
            if exc.status in (401, 429):
                raise
            return rows, f"HTTP {exc.status}"
        except (RuntimeError, OSError, ValueError):
            return rows, "Read failed"
        items = response.get("items") if isinstance(response, dict) else None
        if not isinstance(items, list) or len(items) > size or any(not isinstance(i, dict) for i in items):
            return rows, "Invalid response"
        if "count" in response and (type(response["count"]) is not int or response["count"] != len(items)):
            return rows, "Inconsistent count"
        if "total" in response:
            if (
                type(response["total"]) is not int
                or total not in (None, response["total"])
                or response["total"] < len(rows) + len(items)
            ):
                return rows, "Inconsistent total"
            total = response["total"]
        rows.extend(items)
        cursor = response.get("next")
        if cursor in (None, ""):
            return rows, "Observed" if total == len(rows) else "Partial"
        if not items or not isinstance(cursor, str) or len(cursor) > 2048 or cursor in cursors:
            return rows, "Partial"
        cursors.add(cursor)
        params["next"] = cursor
    return rows, "Page limit reached"


def capture(client, records, progress=None, persona=None):
    counts = Counter(health_serial(r["inventory"]) for r in records)
    candidates = {
        health_serial(r["inventory"]): r["identity"]["persona"]
        for r in records
        if health_serial(r["inventory"])
        and counts[health_serial(r["inventory"])] == 1
        and (not persona or r["identity"]["persona"] == persona)
    }
    result = {"devices": {}, "coverage": {}, "at": datetime.now(UTC).isoformat()}
    for group, roles in (("switches", PERSONAS), ("aps", AP_PERSONAS), ("gateways", GATEWAY_PERSONAS)):
        selected = {s for s, p in candidates.items() if p in roles}
        if not selected:
            continue
        data, state = pages(client, TELEMETRY_PATHS[group], 500, 3)
        seen = Counter(map(health_serial, data))
        result["coverage"][group] = state
        for row in data:
            serial = health_serial(row)
            if serial not in selected or seen[serial] != 1:
                continue
            values = row.get("switchTrends") if group == "switches" else row
            if not isinstance(values, dict) or (
                ("serial" in values or "serialNumber" in values) and health_serial(values) != serial
            ):
                continue
            metrics = {}
            for src, dst in (
                ("cpuUtilization", "cpu_pct"),
                ("memoryUtilization", "memory_pct"),
                ("systemTemperature", "temperature_c"),
                ("poeConsumption", "poe_used_w"),
                ("poeAvailable", "poe_budget_w"),
            ):
                val = numeric(values.get(src), *RANGES[dst])
                if val is not None:
                    metrics[dst] = val
            result["devices"][serial] = {"metrics": metrics}
        if state == "Observed" and any(not result["devices"].get(key, {}).get("metrics") for key in selected):
            result["coverage"][group] = "Partial"
    aps = sorted(s for s, p in candidates.items() if p in AP_PERSONAS)
    if aps:
        result["coverage"]["radios_omitted"] = max(0, len(aps) - RADIO_LIMIT)
    for i, serial in enumerate(aps[:RADIO_LIMIT]):
        audit_progress(progress, "Device telemetry", i, min(len(aps), RADIO_LIMIT), "Reading radio measurements")
        path = TELEMETRY_PATHS["radios"].replace(":serial", quote(serial, safe=""))
        data, state = pages(client, path, 20, 1)
        device = result["devices"].setdefault(serial, {"metrics": {}})
        radios = device["radios"] = []
        numbers = Counter(r["radioNumber"] for r in data if type(r.get("radioNumber")) is int)
        for row in data:
            idx = row.get("radioNumber")
            if (
                type(idx) is not int
                or not 0 <= idx <= 10
                or numbers[idx] != 1
                or (("serial" in row or "serialNumber" in row) and health_serial(row) != serial)
            ):
                state = "Partial"
                continue
            radio = {
                "number": idx,
                "usage": numeric(row.get("channelUtilization")),
                "quality": numeric(row.get("channelQuality")),
                "noise": numeric(row.get("noiseFloor"), -150, 0),
            }
            for key in ("channel", "band", "status"):
                if type(row.get(key)) in (int, str):
                    radio[key] = str(row[key])[:32]
            radios.append(radio)
        device["radio_status"] = "Partial" if not radios and state == "Observed" else state
        loads = [r["usage"] for r in radios if r["usage"] is not None]
        if loads:
            device["metrics"]["channel_pct"] = max(loads)
    sites = {}
    for record in records:
        raw = record["inventory"]
        serial = health_serial(raw)
        site = str(raw.get("siteId", "")) if isinstance(raw, dict) else ""
        if serial in candidates and re.fullmatch(r"[0-9]{1,16}", site):
            sites.setdefault(site, set()).add(serial)
    result["links"] = []
    eligible = [k for k in sorted(sites) if len(sites[k]) >= 2]
    for site in eligible[:32]:
        links, status = site_links(client, site, sites[site])
        result["links"].extend(links)
        result["coverage"]["Topology · " + site] = status
    if len(eligible) > 32:
        result["coverage"]["Sites beyond topology limit"] = len(eligible) - 32
    return result


def site_links(client, site, serials):
    """Retain only same-site Ethernet endpoints. Never zip LAG port lists by position."""
    try:
        payload = client.get(TELEMETRY_PATHS["topology"].replace(":site-id", site))
    except APIError as exc:
        if exc.status in (401, 429):
            raise
        return [], f"HTTP {exc.status}"
    except (RuntimeError, ValueError, OSError):
        return [], "Read failed"
    if not isinstance(payload, dict) or str(payload.get("siteId", site)) != site:
        return [], "Invalid response"
    rows = payload.get("links")
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        return [], "Unavailable"

    def port(items):
        if isinstance(items, list) and len(items) == 1 and isinstance(items[0], dict):
            name = items[0].get("name")
            if isinstance(name, str) and name.isprintable() and len(name) <= 80:
                return name
        return ""

    result = []
    for link in rows[:2000]:
        if not isinstance(link, dict) or link.get("edgeType") != "ETHERNET":
            continue
        a, b = link.get("from"), link.get("to")
        if not isinstance(a, str) or not isinstance(b, str) or a not in serials or b not in serials or a == b:
            continue
        pa, pb = port(link.get("fromPortList")), port(link.get("toPortList"))
        if a > b:
            a, b, pa, pb = b, a, pb, pa
        health = link.get("health")
        stp = link.get("stpState")
        result.append(
            {
                "a": a,
                "b": b,
                "pa": pa,
                "pb": pb,
                "health": health if health in ("Good", "Fair", "Poor", "Bad", "Down") else "",
                "stp": stp
                if stp in ("FORWARDING", "BLOCKING", "DISCARDING", "DISABLED", "LEARNING", "LISTENING")
                else "",
            }
        )
    return result, "Observed" if len(rows) == len(result) else "Partial"
