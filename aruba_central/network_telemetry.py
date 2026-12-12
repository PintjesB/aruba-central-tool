"""Optional, bounded standards-based device measurements for explicitly listed agents."""

import asyncio
import math
import time
from datetime import date

from .local_snmp import Unavailable, text

MIB = (1, 3, 6, 1, 2, 1)
IF = MIB + (2, 2, 1)
IFX = MIB + (31, 1, 1, 1)
ETHER = MIB + (10, 7, 2, 1)
POWER = MIB + (105, 1, 3, 1, 1)
SENSOR = MIB + (99, 1, 1, 1)
HR = MIB + (25,)
COLUMNS = {
    "name": IFX + (1,),
    "speed_mbps": IFX + (15,),
    "in_octets": IFX + (6,),
    "out_octets": IFX + (10,),
    "discontinuity": IFX + (19,),
    "in_errors": IF + (14,),
    "out_errors": IF + (20,),
    "in_discards": IF + (13,),
    "out_discards": IF + (19,),
    "crc": ETHER + (3,),
}
COUNTERS = ("in_errors", "out_errors", "in_discards", "out_discards", "crc")


def number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def utilization(first, last, seconds):
    """Peak direction, full duplex. Never derive rates across resets or port changes."""
    if (
        seconds <= 0
        or not first.get("name")
        or first.get("name") != last.get("name")
        or not number(first.get("discontinuity"))
        or first["discontinuity"] != last.get("discontinuity")
        or not number(first.get("speed_mbps"))
        or first["speed_mbps"] <= 0
        or first["speed_mbps"] != last.get("speed_mbps")
    ):
        return None
    deltas = []
    for field in ("in_octets", "out_octets"):
        if not number(last.get(field)) or not number(first.get(field)) or last[field] < first[field]:
            return None
        deltas.append(last[field] - first[field])
    percent = max(deltas) * 800 / (seconds * first["speed_mbps"] * 1000000)
    return round(percent, 1) if percent <= 100 else None


async def ports(reader, row):
    data = {}
    incomplete = False
    for field, prefix in COLUMNS.items():
        values, limited = await reader.column(prefix)
        incomplete |= limited or not values
        if field == "name" and not values:
            return
        for idx, value in values.items():
            if len(idx) != 1:
                continue
            if field == "name" and text(value):
                data[idx] = {"name": text(value)}
            elif idx in data and type(value) is int and value >= 0:
                data[idx][field] = value
    row["interfaces"] = list(data.values())
    row["interface_status"] = "Partial"
    if not any("in_octets" in v and "out_octets" in v for v in data.values()):
        return

    # Use two independent timestamped samples to avoid combining different walk durations.
    async def sample():
        samples = {}
        for idx, port in data.items():
            if "in_octets" not in port or "out_octets" not in port:
                continue
            oids = {
                k: COLUMNS[k] + idx for k in ("name", "speed_mbps", "in_octets", "out_octets", "discontinuity")
            }
            values = await reader.get(list(oids.values()))
            point = {k: values[oid] for k, oid in oids.items()}
            point["name"] = text(point["name"])
            samples[idx] = (time.monotonic(), point)
        return samples

    first = await sample()
    await asyncio.sleep(1)
    last = await sample()
    for idx, port in data.items():
        if idx in first and first[idx][1]["name"] == port["name"]:
            port["load_pct"] = utilization(first[idx][1], last[idx][1], last[idx][0] - first[idx][0])
        incomplete |= port.get("load_pct") is None or any(k not in port for k in COUNTERS)
    if not incomplete:
        row["interface_status"] = "Sampled"


async def resources(reader, row):
    metrics = row.setdefault("metrics", {})

    async def column(prefix):
        values, limited = await reader.column(prefix)
        if limited:
            return {}
        return {k: v for k, v in values.items() if len(k) == 1 and type(v) is int}

    load = await column(HR + (3, 3, 1, 2))
    if load and all(0 <= v <= 100 for v in load.values()):
        metrics["cpu_pct"] = round(sum(load.values()) / len(load), 1)
    storage = HR + (2, 3, 1)
    types, limited = await reader.column(storage + (2,))
    ram = [idx for idx, v in types.items() if len(idx) == 1 and v == HR + (2, 1, 2)]
    if not limited and len(ram) == 1:
        oids = [storage + (n,) + ram[0] for n in (2, 5, 6)]
        values = await reader.get(oids)
        kind, size, used = (values[oid] for oid in oids)
        if kind == HR + (2, 1, 2) and number(size) and number(used) and size > 0 and 0 <= used <= size:
            metrics["memory_pct"] = round(100 * used / size, 1)
    budgets = await column(POWER + (2,))
    if budgets:
        used = await column(POWER + (4,))
        if budgets.keys() == used.keys() and all(v >= 0 for v in (*budgets.values(), *used.values())):
            metrics.update(poe_budget_w=sum(budgets.values()), poe_used_w=sum(used.values()))
    types = await column(SENSOR + (1,))
    temperatures = []
    for idx in [k for k, v in types.items() if v == 8][:16]:
        oids = [SENSOR + (n,) + idx for n in (1, 2, 3, 4, 5)]
        values = await reader.get(oids)
        kind, scale, precision, raw, status = (values[k] for k in oids)
        if (
            kind == 8
            and status == 1
            and scale in range(1, 18)
            and precision in range(-8, 10)
            and type(raw) is int
            and abs(raw) < 1000000000
        ):
            value = raw * 10 ** (3 * (scale - 9) - precision)
            if -100 <= value <= 300:
                temperatures.append(round(value, 1))
    if temperatures:
        metrics["temperature_c"] = max(temperatures)


async def measure(reader, row):
    for method, seconds in ((resources, 3), (ports, 7)):
        try:
            async with asyncio.timeout(seconds):
                await method(reader, row)
        except (Unavailable, TimeoutError):
            continue


# Operator-supplied readings use the same normalized units as native reads.
RANGES = {
    "cpu_pct": (0, 100),
    "memory_pct": (0, 100),
    "temperature_c": (-100, 300),
    "poe_budget_w": (0, 1000000),
    "poe_used_w": (0, 1000000),
    "fan_failures": (0, 10000),
    "channel_pct": (0, 100),
    "rssi_dbm": (-130, 0),
    "roams": (0, 1e9),
    "failed_roams": (0, 1e9),
    "auth_failures": (0, 1e9),
    "ap_count": (0, 1e6),
    "ap_capacity": (1, 1e6),
}
DATES = ("certificate_expiry", "firmware_end_support")


def validated_metrics(values):
    if not isinstance(values, dict):
        raise TypeError("Invalid measurements")
    for field, value in values.items():
        if field in RANGES:
            lo, hi = RANGES[field]
            if not number(value) or not lo <= value <= hi:
                raise ValueError("Measurement outside supported range")
        elif field in DATES and isinstance(value, str):
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError("Use ISO dates")
        elif field == "standby_ready" and type(value) is bool:
            continue
        else:
            raise ValueError("Unknown measurement")
    return dict(values)


def evaluate(metrics, today):
    values = validated_metrics(metrics)
    alerts = []

    def alert(key, reason):
        alerts.append((key, reason))

    for key, threshold in (("cpu_pct", 85), ("memory_pct", 90), ("temperature_c", 75), ("channel_pct", 80)):
        if values.get(key, 0) >= threshold:
            alert(key, f"At or above {threshold}")
    if values.get("rssi_dbm", 0) < -70:
        alert("rssi_dbm", "Weak sampled signal")
    for field in ("fan_failures", "auth_failures", "failed_roams"):
        if values.get(field, 0) > 0:
            alert(field, "Failures reported")
    if values.get("standby_ready") is False:
        alert("standby_ready", "Standby unavailable")
    if "poe_budget_w" in values and "poe_used_w" in values:
        values["poe_free_w"] = round(values["poe_budget_w"] - values["poe_used_w"], 2)
        if values["poe_budget_w"] and values["poe_free_w"] <= values["poe_budget_w"] * 0.1:
            alert("poe_free_w", "At most 10% remaining")
    for total, used, label, threshold in (
        ("ap_capacity", "ap_count", "controller_pct", 90),
        ("roams", "failed_roams", "roam_failure_pct", 5),
    ):
        if values.get(total) and used in values:
            values[label] = round(100 * values[used] / values[total], 1)
            if values[label] >= threshold:
                alert(label, f"At least {threshold}%")
    for key in DATES:
        if key in values:
            remaining = (date.fromisoformat(values[key]) - today).days
            if remaining <= 30:
                alert(key, "Expired" if remaining < 0 else f"{remaining} days left")
    return values, alerts
