"""Conservative, read-only wireless, client and rollback evidence."""

from collections import defaultdict

from .configuration_history import configuration_drift
from .network_twin import build, digest
from .operations_review import capture_time


def wireless(model):
    nodes = model["nodes"]
    variants = defaultdict(lambda: defaultdict(list))
    for key, node in nodes.items():
        for ssid, signature in node.get("ssids", {}).items():
            variants[(node["site"], ssid)][signature].append(key)
    attachments = []
    for link in model["links"]:
        for ap, sw in (("a", "b"), ("b", "a")):
            radio, switch = nodes[link[ap]], nodes[link[sw]]
            if radio["role"] == "AP" and switch["role"] == "Switch":
                attachments.append((radio["name"], switch["name"], link["p" + sw], link["p" + ap]))
    return attachments, [
        (site, ssid, len(groups), ", ".join(nodes[k]["name"] for g in groups.values() for k in g))
        for (site, ssid), groups in sorted(variants.items())
    ]


def rollback(before, after, *, confirmed):
    a, b = capture_time(before.get("captured_at")), capture_time(after.get("captured_at"))
    if (
        not a
        or not b
        or a >= b
        or any((x.get("collection_checkpoint") or {}).get("mixed_capture_times") for x in (before, after))
    ):
        raise ValueError("Select ordered, unmixed captures")
    drift = configuration_drift(before, after, confirmed=confirmed)
    rows = []
    for row in drift["records"]:
        if row.get("status") not in ("changed", "added", "removed") or row["view"] not in (
            "local",
            "library",
            "effective",
        ):
            continue
        status = row["status"]
        step = {
            "added": "Review newly observed profile and all consumers before removal",
            "removed": "Recover baseline profile and verify dependencies",
            "changed": "Review previous values and confirm current ownership",
        }[status]
        if row["view"] == "effective":
            step = "Trace inherited source and verify the effective result after recovery"
        rows.append(
            {
                **{
                    k: row.get(k)
                    for k in (
                        "scope_name",
                        "persona",
                        "scope",
                        "module",
                        "identity",
                        "view",
                        "status",
                        "before",
                        "after",
                    )
                },
                "next_step": step,
                "verify": "Refresh and compare with the baseline. Verify operational health.",
            }
        )
    return {
        "safe_to_apply": False,
        "baseline": a.isoformat(),
        "current": b.isoformat(),
        "changes": rows,
        "coverage": drift["counts"],
        "instructions": [
            "Confirm maintenance window, backups and responsible owner.",
            "Review changes and dependent profiles. Resolve missing coverage before acting.",
            "Make approved changes manually. Recollect and verify recorded values and service health.",
        ],
    }


def trace(client, bundle, mac):
    from .client_authorization_review import investigate_client

    result = investigate_client(client, bundle, mac, hours=24, auto_events=True)
    monitor = result["monitoring"]
    events = result.get("events") or {}
    fields = monitor.get("fields") or {}
    records = []
    for ev in events.get("rows", []):
        description = str(ev.get("eventName", ""))
        lowered = (description + " " + str(ev.get("category", ""))).lower()
        area = next(
            (
                k
                for k, terms in (
                    ("DHCP", ("dhcp", "lease")),
                    ("Authentication", ("radius", "auth", "802.1x", "eap")),
                    ("Roaming", ("roam", "handoff")),
                    ("VLAN", ("vlan",)),
                )
                if any(term in lowered for term in terms)
            ),
            "Connection",
        )
        records.append((ev.get("timeAt", ""), area, description, ev.get("severity", "")))
    return monitor["status"], fields, events.get("status", "Unavailable"), records


def sample_model():
    from .local_network_view import example
    from .local_ssh import logs

    source = example()
    devices = source["devices"]
    core, edge, controller = devices
    ap = {"ip": "192.168.10.4", "name": "Lobby AP", "neighbors": [], "chassis_key": "4:020000000004"}
    devices.append(ap)
    core["metrics"] = {
        "cpu_pct": 32,
        "memory_pct": 45,
        "temperature_c": 48,
        "poe_budget_w": 740,
        "poe_used_w": 270,
    }
    core["interfaces"] = [
        {
            "name": "1/1/49",
            "load_pct": 87.2,
            "crc": 12,
            "in_errors": 15,
            "out_errors": 0,
            "in_discards": 4,
            "out_discards": 0,
        }
    ]
    edge["logs"] = logs(
        edge["ip"],
        "show events -r",
        "2026-03-05T13:02:52Z LOG_ERR Interface 1/1/25 link down\n2026-03-05T12:53:30Z LOG_WARN PoE power budget exceeded",
    )
    controller["metrics"] = {"standby_ready": True, "ap_count": 36, "ap_capacity": 64}
    ap["metrics"] = {"rssi_dbm": -72, "channel_pct": 81, "roams": 18, "failed_roams": 2, "auth_failures": 1}
    for i, (d, kind) in enumerate(zip(devices, ("Switch", "Switch", "Controller", "AP"))):
        d.update(role=kind, serial=f"DEMO{i + 1}", site="West campus")
    source.update(finished="2026-03-05T13:05:00+00:00", method="SSH")
    model = build(report=source)
    for i, ports in enumerate((["1/1/49", "1/1/16"], ["1/1/25"], None, ["eth0"])):
        n = model["nodes"][f"DEMO{i + 1}"]
        n.update(vlans={"120": ports} if ports else {}, vlans_complete=True)
    model["nodes"]["DEMO4"]["ssids"] = {"Guest": digest("example")}
    return model
