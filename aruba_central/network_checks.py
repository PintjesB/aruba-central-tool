"""Offline checks for two consecutive monitored samples and an independent site reference."""

from collections import Counter
from datetime import UTC, datetime, timedelta

from . import twin_history
from .central_tool import health_serial
from .network_twin import digest, vlan_state
from .operations_review import capture_time

SOURCE_CLOCK = {"Central": "central_at", "SSH": "local_at", "SNMPv3": "local_at", "External": "external_at"}


def clocks(model):
    keys = {"captured"}
    for node in model["nodes"].values():
        origins = set(node["source"].split(" + ")) | set(node.get("metric_sources", {}).values())
        keys.update(SOURCE_CLOCK[s] for s in origins if s in SOURCE_CLOCK)
    keys.update(k for k in SOURCE_CLOCK.values() if model.get(k) is not None)
    if model.get("monitor"):
        keys.add("monitor_started")
    return {key: capture_time(model.get(key)) for key in keys}


def current(model, max_age, now):
    return all(stamp and timedelta(0) <= now - stamp <= max_age for stamp in clocks(model).values())


def incomplete(model):
    for field, value in model.get("coverage", {}).items():
        if field in ("radios_omitted", "Sites beyond topology limit"):
            if value != 0:
                return True
        elif value != "Observed":
            return True
    for node in model["nodes"].values():
        if (
            not node["logs"]
            or "Device read incomplete" in node["flags"]
            or node["score"] is None
            or any(state not in ("Sampled", "Observed") for state in node["logs"].values())
        ):
            return True
        if node["role"] == "AP" and "Central" in node["source"] and node.get("radio_status") != "Observed":
            return True
        if node.get("ip") and node.get("lldp_status") not in ("Observed", "No rows returned"):
            return True
        if "SNMPv3" in node["source"] and node.get("interface_status") != "Sampled":
            return True
    return False


def read_reference(path):
    data = twin_history.read_json(path)
    if not isinstance(data, dict) or set(data) - {"devices", "links"}:
        raise ValueError("Invalid reference")
    devices, links = data.get("devices"), data.get("links", [])
    if not isinstance(devices, list) or not devices or not isinstance(links, list):
        raise ValueError("Expected a device list")
    serials = set()
    for device in devices:
        if not isinstance(device, dict) or set(device) - {
            "serial",
            "model",
            "software",
            "site",
            "ip",
            "role",
            "source",
            "metrics",
        }:
            raise ValueError("Invalid device fields")
        serial = health_serial(device)
        if not serial or serial in serials:
            raise ValueError("Use unique serials")
        serials.add(serial)
        metrics = device.get("metrics", [])
        if not isinstance(metrics, list) or not all(isinstance(v, str) and v for v in metrics):
            raise ValueError("Invalid metrics")
        if not all(isinstance(v, str) and v.strip() for k, v in device.items() if k != "metrics"):
            raise ValueError("Expected text values")
    for link in links:
        if (
            not isinstance(link, dict)
            or set(link) - {"a", "b", "pa", "pb", "vlan"}
            or not {"a", "b", "pa", "pb"} <= set(link)
            or not all(isinstance(v, str) and v.strip() for v in link.values())
            or link["a"] == link["b"]
            or not {link["a"], link["b"]} <= serials
        ):
            raise ValueError("Invalid port pair")
        vid = link.get("vlan")
        if vid is not None and (
            not vid.isascii() or not vid.isdigit() or not 1 <= int(vid) <= 4094 or str(int(vid)) != vid
        ):
            raise ValueError("Invalid VLAN")
    return devices, links


def check_reference(model, reference):
    """Report input row numbers only, keeping serials, ports and sites private."""
    devices, links = reference
    nodes = model["nodes"]
    counts = Counter(n["serial"] for n in nodes.values())
    failures = []
    for i, expected in enumerate(devices, 1):
        serial = expected["serial"]
        node = nodes.get(serial)
        if counts[serial] != 1 or not node or node["serial"] != serial:
            failures.append(f"device {i} identity")
            continue
        for field, value in expected.items():
            if field == "metrics":
                if not set(value) <= node["values"].keys():
                    failures.append(f"device {i} measurements")
            elif node.get(field) != value:
                failures.append(f"device {i} {field}")
        if node["score"] is None or "Device read incomplete" in node["flags"]:
            failures.append(f"device {i} read")
    pairs = {}
    for link in model["links"]:
        a, b, pa, pb = (link[k] for k in ("a", "b", "pa", "pb"))
        pairs[a, b, pa, pb] = pairs[b, a, pb, pa] = link
    for i, expected in enumerate(links, 1):
        key = tuple(expected[k] for k in ("a", "b", "pa", "pb"))
        link = pairs.get(key)
        if not link or "Conflicting" in (link.get("stp"), link.get("health")):
            failures.append(f"link {i} port pair")
        elif "vlan" in expected and (
            link.get("stp") not in (None, "", "FORWARDING")
            or link.get("health") == "Down"
            or any(
                vlan_state(nodes[expected[k]], expected["vlan"], expected["p" + k]) != "member" for k in ("a", "b")
            )
        ):
            failures.append(f"link {i} VLAN")
    return failures


def verify(directory, profile, reference, max_age_minutes, now=None):
    names = twin_history.files(directory)[:2]
    if len(names) < 2:
        return ["Two monitor samples required"]
    now = now or datetime.now(UTC)
    age = timedelta(minutes=max_age_minutes)
    failures = []
    previous = None
    for index, name in enumerate(reversed(names), 1):
        model = twin_history.load(directory, name)
        if model.get("monitor") != digest(profile):
            failures.append(f"Sample {index} collection profile mismatch")
            continue
        times = clocks(model)
        if not current(model, age, now):
            failures.append(f"Sample {index} stale or invalid source time")
        elif times["monitor_started"] > times["captured"]:
            failures.append(f"Sample {index} invalid collection interval")
        elif previous and (
            previous.keys() != times.keys()
            or any(not previous[key] or previous[key] >= stamp for key, stamp in times.items())
            or previous["captured"] > times["monitor_started"]
        ):
            failures.append("Sources did not advance across two separate collections")
        previous = times
        if incomplete(model):
            failures.append(f"Sample {index} incomplete read coverage")
        failures.extend(f"Sample {index} {msg}" for msg in check_reference(model, reference))
    return failures
