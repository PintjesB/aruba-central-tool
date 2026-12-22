"""One private workspace at a time. Observed adjacency is not forwarding evidence."""

import hashlib
from collections import Counter, defaultdict, deque
from datetime import UTC, datetime

from .central_tool import canonical, health_serial, monitoring_vlan_records
from .local_network import topology
from .log_review import RULES, health_tasks
from .nac_review import normalized_mac
from .network_telemetry import COUNTERS, evaluate, number
from .inventory_reconciliation import captured_inventory
from .operations_review import capture_time


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def role(value):
    key = str(value).upper().replace(" ", "_")
    if "SWITCH" in key or key in ("CX", "AOS-S"):
        return "Switch"
    if key.endswith("_AP") or key in ("ACCESS_POINT", "AP"):
        return "AP"
    if "GATEWAY" in key or "CONTROLLER" in key or key.endswith("_GW") or key == "WLC":
        return "Controller"
    return "Device"


def unique(items, key):
    counts = Counter(key(row) for row in items)
    return {key(row): row for row in items if key(row) and counts[key(row)] == 1}


def profile_evidence(bundle, nodes):
    for persona, entry in bundle.get("results", {}).items():
        scopes = unique(
            [s for s in entry["scopes"] if s["kind"] == "device"], lambda s: health_serial(s.get("metadata"))
        )
        by_id = unique(entry["scopes"], lambda s: s["id"])
        modules = entry.get("modules", {})
        indexes = {
            key: unique(modules.get(key, {}).get("scope_results", []), lambda r: r["scope"])
            for key in ("wlan-ssids", "layer2-vlan")
        }
        for serial, scope in scopes.items():
            sid = scope["id"]
            node = nodes.get(serial)
            if not node or sid not in by_id or node.get("persona") not in ("", persona):
                continue
            node["persona"] = persona
            if node["role"] == "Device":
                node["role"] = role(persona)
            for module, index in indexes.items():
                view = index.get(sid, {}).get("effective_view", {})
                if view.get("status") != "list_parsed":
                    continue
                profiles = view.get("profiles") or {}
                if module == "wlan-ssids":
                    node["ssids"] = {k: digest(v) for k, v in profiles.items()}
                else:
                    node["configured_vlans"] = list(profiles)
            evidence = (bundle.get("operational_vlans") or {}).get(persona, {}).get(sid, {})
            if evidence.get("status") != "response_received":
                continue
            payload = evidence.get("payload")
            rows = monitoring_vlan_records(payload)
            if rows is None:
                continue
            node["vlans_complete"] = type(payload.get("total")) is int and payload["total"] == len(rows)
            for vid, record in rows.items():
                fields = [record.get(k) for k in ("taggedPorts", "untaggedPorts")]
                if all(isinstance(v, list) and all(type(port) in (str, int) for port in v) for v in fields):
                    node["vlans"][vid] = [str(p) for ports in fields for p in ports]
                else:
                    node["vlans"][vid] = None


def device(key, name, kind, site, source, serial="", persona=""):
    return {
        "id": key,
        "name": name or key,
        "role": kind,
        "site": site or "Unassigned",
        "source": source,
        "serial": serial,
        "persona": persona,
        "interfaces": [],
        "metrics": {},
        "metric_sources": {},
        "vlans": {},
        "events": [],
        "logs": {},
        "flags": [],
        "score": None,
    }


def link_evidence(nodes, devices, local_ids, central_macs):
    links = {}
    unmatched = 0
    for obs in topology(devices):
        left = local_ids[obs["source"]]
        right = local_ids.get(obs["target"])
        if not right and obs["identity"] == "unlinked" and obs.get("chassis_key", "").startswith("4:"):
            right = central_macs.get(obs["chassis_key"][2:])
        if not right or left == right:
            unmatched += 1
            continue
        pa = obs["local_port"] or ""
        pb = obs["remote_port"] or ""
        if left > right:
            left, right, pa, pb = right, left, pb, pa
        k = (left, right, pa, pb)
        link = links.setdefault(k, {"a": left, "b": right, "pa": pa, "pb": pb, "sources": [], "load": None})
        if obs["source"] not in link["sources"]:
            link["sources"].append(obs["source"])
    indexes = {key: unique(n["interfaces"], lambda i: i["name"]) for key, n in nodes.items()}
    for link in links.values():
        loads = [indexes[link[k]].get(link["p" + k], {}).get("load_pct") for k in ("a", "b")]
        link["load"] = max((v for v in loads if number(v)), default=None)
    return list(links.values()), unmatched


def build(bundle=None, report=None, *, measurements=None, now=None):
    bundle = bundle or {"results": {}}
    report = report or {}
    now = now or datetime.now(UTC)
    inventory = captured_inventory(bundle)
    records = bundle.get("inventory") or []
    counts = Counter(r["serial"] for r in inventory)
    nodes = {}
    macs = defaultdict(list)
    for i, rec in enumerate(inventory):
        serial = rec["serial"]
        key = serial if serial and counts[serial] == 1 else f"unresolved:{i}"
        raw = records[i] if isinstance(records[i], dict) else {}
        data = raw.get("inventory") or {}
        if not isinstance(data, dict):
            data = {}
        persona = (raw.get("identity") or {}).get("persona") or ""
        node = device(
            key, rec["name"], role(persona or data.get("deviceType")), rec["site"], "Central", serial, persona
        )
        nodes[key] = node
        node.update(
            model=rec["model"], software=data.get("firmwareVersion", ""), site_id=str(data.get("siteId") or "")
        )
        mac = normalized_mac(data.get("macAddress"))
        if mac and mac not in ("000000000000", "ffffffffffff"):
            macs[mac].append(key)
    telemetry = bundle.get("device_telemetry") or {}
    for key, reading in telemetry.get("devices", {}).items():
        if key in nodes:
            nodes[key]["metrics"] = reading["metrics"].copy()
            nodes[key]["metric_sources"] = dict.fromkeys(reading["metrics"], "Central")
            nodes[key]["radios"] = reading.get("radios", [])
            nodes[key]["radio_status"] = reading.get("radio_status", "Unavailable")
    profile_evidence(bundle, nodes)
    events = bundle.get("network_events") or {}
    sites = {str(s["site"]): s["status"] for s in events.get("sites", [])}
    for key, n in nodes.items():
        n["logs"]["Central events"] = (
            sites.get(n["site_id"], "Unavailable")
            if key == n["serial"] and (not events.get("persona") or n["persona"] == events["persona"])
            else "Unavailable"
        )
    for event in [*events.get("tasks", []), *health_tasks(bundle)]:
        if event["device"] in nodes:
            nodes[event["device"]]["events"].append(event)
    devices = report.get("devices", [])
    local_ids = {}
    serial_counts = Counter(health_serial(d) for d in devices)
    for d in devices:
        ip = d["ip"]
        if ip in local_ids:
            raise ValueError("Duplicate local identity")
        serial = health_serial(d)
        key = serial if serial and serial_counts[serial] == 1 and counts[serial] <= 1 else f"local:{ip}"
        local_ids[ip] = key
        method = d.get("method") or report.get("method", "Local")
        if key in nodes:
            n = nodes[key]
            n["source"] += " + " + method
        else:
            n = nodes[key] = device(
                key, d.get("name") or ip, role(d.get("role")), d.get("site"), method, serial or ""
            )
        if d.get("error"):
            n["flags"].append("Device read incomplete")
        n.update(
            ip=ip,
            chassis=d.get("chassis_key", ""),
            uptime=d.get("uptime_seconds"),
            interfaces=d.get("interfaces", []),
        )
        n["metrics"].update(d.get("metrics", {}))
        n["metric_sources"].update(dict.fromkeys(d.get("metrics", {}), method))
        n["interface_status"] = d.get("interface_status", "Unavailable")
        n["lldp_status"] = d.get("lldp", "Unavailable")
        for field in ("model", "software"):
            if d.get(field):
                n[field] = d[field]
        logs = d.get("logs") or {}
        n["logs"][method] = logs.get("status", "Unavailable")
        n["events"].extend(logs.get("tasks", []))
    for key, extra in (measurements or {}).items():
        if key not in nodes or key != nodes[key]["serial"]:
            raise ValueError("Unknown or ambiguous measurement identity")
        if set(extra) & nodes[key]["metrics"].keys():
            raise ValueError("Conflicting measurements")
        nodes[key]["metrics"].update(extra)
        nodes[key]["metric_sources"].update(dict.fromkeys(extra, "External"))
    links, unmatched = link_evidence(nodes, devices, local_ids, {m: v[0] for m, v in macs.items() if len(v) == 1})
    merged = {(l["a"], l["b"], l["pa"], l["pb"]): l for l in links}
    for l in telemetry.get("links", []):
        if l["a"] not in nodes or l["b"] not in nodes:
            continue
        key = (l["a"], l["b"], l["pa"], l["pb"])
        item = merged.setdefault(key, dict(l, sources=[], load=None))
        if "Central" not in item["sources"]:
            item["sources"].append("Central")
            item.update(health=l["health"], stp=l["stp"])
        elif (item.get("health"), item.get("stp")) != (l["health"], l["stp"]):
            item.update(health="Conflicting", stp="Conflicting")
    links = list(merged.values())
    for n in nodes.values():
        n["values"], alerts = evaluate(n["metrics"], now.date())
        for derived, inputs in (
            ("poe_free_w", ("poe_budget_w", "poe_used_w")),
            ("controller_pct", ("ap_capacity", "ap_count")),
            ("roam_failure_pct", ("roams", "failed_roams")),
        ):
            if derived not in n["values"]:
                continue
            origins = {n["metric_sources"][k] for k in inputs}
            if len(origins) == 1:
                n["metric_sources"][derived] = origins.pop()
            else:
                del n["values"][derived]
        n["alert_fields"] = [field for field, _ in alerts if field in n["values"]]
        n["flags"].extend(f"{field} · {message}" for field, message in alerts if field in n["values"])
        for port in n["interfaces"]:
            if (port.get("load_pct") or 0) >= 85:
                n["flags"].append(f"{port['name']} · link load at least 85%")
        for ev in n["events"]:
            ev_priority = ev["priority"]
            if type(ev_priority) is not int or ev_priority not in (0, 1, 2) or ev["category"] not in RULES:
                raise ValueError("Invalid observation")
        if (
            n["events"]
            or n["metrics"]
            or any(v in ("Sampled", "Observed") for v in n["logs"].values())
            or any(number(p.get("load_pct")) for p in n["interfaces"])
        ):
            penalty = sum((35, 20, 5)[ev["priority"]] for ev in n["events"]) + 10 * len(n["flags"])
            n["score"] = max(0, 100 - penalty)
    return {
        "schema": 1,
        "captured": report.get("finished") or bundle.get("captured_at") or now.isoformat(),
        "central_at": bundle.get("captured_at"),
        "local_at": report.get("finished"),
        "nodes": nodes,
        "links": links,
        "unmatched": unmatched,
        "coverage": telemetry.get("coverage", {}),
        "safe_to_apply": False,
    }


def summary(model):
    values = [n["score"] for n in model["nodes"].values() if n["score"] is not None]
    return {
        "devices": len(model["nodes"]),
        "scored": len(values),
        "score": round(sum(values) / len(values), 1) if values else None,
        "issues": sum(len(n["events"]) + len(n["flags"]) for n in model["nodes"].values()),
        "links": len(model["links"]),
        "captured": model["captured"],
    }


def vlan_state(node, vid, port):
    if vid not in node["vlans"]:
        return "missing" if node.get("vlans_complete") else "unknown"
    ports = node["vlans"][vid]
    if ports is None or not port:
        return "unknown"
    return "member" if port in ports else "port not listed"


def graph(model, vid="", exclude=""):
    adj = {k: set() for k in model["nodes"] if k != exclude}
    for link in model["links"]:
        a, b = link["a"], link["b"]
        if exclude in (a, b):
            continue
        if vid and (
            link.get("stp") not in (None, "", "FORWARDING") or link.get("health") in ("Down", "Conflicting")
        ):
            continue
        if vid and any(vlan_state(model["nodes"][link[k]], vid, link["p" + k]) != "member" for k in ("a", "b")):
            continue
        adj[a].add(b)
        adj[b].add(a)
    return adj


def routes(adj, start):
    if start not in adj:
        return {}
    parent = {start: None}
    todo = deque([start])
    while todo:
        key = todo.popleft()
        for other in sorted(adj[key]):
            if other not in parent:
                parent[other] = key
                todo.append(other)
    return parent


def path(model, start, end, vid=""):
    parents = routes(graph(model, vid), start)
    result = []
    if end not in parents:
        return result
    while end is not None:
        result.append(end)
        end = parents[end]
    return result[::-1]


def impact(model, root, outage):
    if outage == root:
        raise ValueError("Choose a different anchor")
    reachable = routes(graph(model), root)
    remaining = routes(graph(model, exclude=outage), root)
    return sorted(set(reachable) - set(remaining) - {outage})


def articulation_points(adj):
    # Iterative low-link traversal keeps large campuses linear and stack-safe.
    entered, low, parent, children, critical = {}, {}, {}, Counter(), set()
    for start in adj:
        if start in entered:
            continue
        parent[start] = None
        entered[start] = low[start] = len(entered)
        stack = [(start, iter(adj[start]))]
        while stack:
            u, neighbors = stack[-1]
            v = next(neighbors, None)
            if v is None:
                stack.pop()
                p = parent[u]
                if p is None:
                    if children[u] > 1:
                        critical.add(u)
                else:
                    low[p] = min(low[p], low[u])
                    if parent[p] is not None and low[u] >= entered[p]:
                        critical.add(p)
            elif v not in entered:
                parent[v] = u
                children[u] += 1
                entered[v] = low[v] = len(entered)
                stack.append((v, iter(adj[v])))
            elif v != parent[u]:
                low[u] = min(low[u], entered[v])
    return critical


def resilience(model):
    adj = graph(model)
    critical = articulation_points(adj)
    result = []
    pairs = defaultdict(list)
    for edge in model["links"]:
        if edge["pa"] and edge["pb"]:
            pairs[(edge["a"], edge["b"])].append(edge)
    for key, peers in adj.items():
        if not peers:
            continue
        if len(peers) > 1:
            if key in critical:
                result.append(
                    (key, "Potential single point of failure", "Removing this device separates observed neighbors")
                )
            else:
                result.append((key, "Alternate path observed", "Neighbors remain connected in the physical graph"))
    for (a, b), ports in pairs.items():
        count = len(ports)
        if count > 1 and all(len({link[k] for link in ports}) == count for k in ("pa", "pb")):
            result.append((a, "Parallel links", f"{count} port pairs to {model['nodes'][b]['name']}"))
    return result


def incidents(model):
    """Correlate direct adjacent failures in a five-minute window, never assert causation."""
    adj = graph(model)
    grouped = []
    for key, n in model["nodes"].items():
        for ev in n["events"]:
            stamps = [capture_time(ref.split(" · ")[0]) for ref in ev["references"]]
            stamps += [capture_time(ref.split(" · ")[-1]) for ref in ev["references"]]
            instant = max(filter(None, stamps), default=None)
            grouped.append((key, ev, instant))
    grouped.sort(key=lambda t: (t[1]["priority"], -len(adj[t[0]]), -t[1]["count"], t[0]))
    by_node = defaultdict(list)
    for i, (key, _, _) in enumerate(grouped):
        by_node[key].append(i)
    used = set()
    results = []
    for i, (key, ev, stamp) in enumerate(grouped):
        if i in used:
            continue
        related = []
        if stamp and ev["category"] in ("hardware", "power", "link", "loop", "routing"):
            for neighbor in sorted(adj[key]):
                for j in by_node[neighbor]:
                    _, other, t = grouped[j]
                    if (
                        j > i
                        and j not in used
                        and t
                        and abs((stamp - t).total_seconds()) <= 300
                        and other["category"] in ("link", "routing", "loop", "dhcp", "auth")
                    ):
                        related.append((neighbor, other))
                        used.add(j)
        results.append(
            {
                "id": key,
                "event": ev,
                "related": related,
                "title": RULES[ev["category"]][1],
                "action": RULES[ev["category"]][2],
                "priority": ev["priority"],
                "time": stamp.isoformat() if stamp else "",
            }
        )
    return results


def compare(old, new):
    a, b = capture_time(old["captured"]), capture_time(new["captured"])
    if not a or not b or a >= b:
        raise ValueError("Choose an earlier sample")
    checks = []
    counters = []
    old_chassis = unique(old["nodes"].values(), lambda n: n.get("chassis"))
    new_chassis = unique(new["nodes"].values(), lambda n: n.get("chassis"))
    for key, first in old["nodes"].items():
        last = new["nodes"].get(key)
        # A management IP alone is insufficient for comparing two samples.
        if not last or not (
            key == first["serial"] == last["serial"]
            or (
                first.get("chassis") in old_chassis
                and first["chassis"] in new_chassis
                and first["chassis"] == last.get("chassis")
                and not first["serial"]
                and not last["serial"]
            )
        ):
            checks.extend((key, RULES[e["category"]][1], "Device identity unverified") for e in first["events"])
            checks.extend((key, flag, "Device identity unverified") for flag in first["flags"])
            continue

        def signature(e):
            return tuple(e[field] for field in ("source", "category", "port", "code"))

        recent = {signature(e) for e in last["events"]}
        for event in first["events"]:
            src = event["source"]
            method = "Central events" if src == "Central events" else "SNMPv3" if src == "SNMPv3 syslog" else "SSH"
            field = "central_at" if method == "Central events" else "local_at"
            prior, later = capture_time(old.get(field)), capture_time(new.get(field))
            coverage = last["logs"].get(method)
            status = "Unverified"
            if prior and later and prior < later and src not in ("Active issues", "Deployment health"):
                if signature(event) in recent:
                    status = "Still observed"
                elif coverage in ("Observed", "Sampled"):
                    status = "Absent in later sample"
            checks.append((key, RULES[event["category"]][1], status))
        for metric in first.get("alert_fields", []):
            source = first["metric_sources"][metric]
            clock = {"Central": "central_at", "External": "external_at"}.get(source, "local_at")
            prior, later = capture_time(old.get(clock)), capture_time(new.get(clock))
            status = "Unverified"
            if (
                prior
                and later
                and prior < later
                and "alert_fields" in last
                and last.get("metric_sources", {}).get(metric) == source
                and metric in last["values"]
            ):
                status = "Still observed" if metric in last["alert_fields"] else "Within threshold in later sample"
            checks.append((key, metric, status))
        prior_ports = unique(first["interfaces"], lambda p: p["name"])
        later_ports = unique(last["interfaces"], lambda p: p["name"])
        local_a, local_b = capture_time(old.get("local_at")), capture_time(new.get("local_at"))
        for name, port in prior_ports.items():
            if (port.get("load_pct") or 0) >= 85:
                status = "Unverified"
                load = later_ports.get(name, {}).get("load_pct")
                if local_a and local_b and local_a < local_b and number(load):
                    status = "Still observed" if load >= 85 else "Within threshold in later sample"
                checks.append((key, name + " · link load", status))
        for name, port in later_ports.items():
            before = prior_ports.get(name)
            if not before:
                continue
            valid = (
                local_a
                and local_b
                and local_a < local_b
                and number(port.get("discontinuity"))
                and before.get("discontinuity") == port.get("discontinuity")
                and number(first.get("uptime"))
                and number(last.get("uptime"))
                and last["uptime"] > first["uptime"]
            )
            for counter in COUNTERS:
                x, y = before.get(counter), port.get(counter)
                if number(x) and number(y) and x != y:
                    counters.append((key, name, counter, y - x if valid and y >= x else "Reset or unknown"))
    return checks, counters
