"""Correlate scope-reported device counts with explicit captured inventory membership.

Reported count agreement is not an authoritative membership or deployment proof.
Scope IDs and entity IDs are resolved using the existing exact membership rules.
"""
from collections import defaultdict, Counter
from .central_tool import health_serial, scope_id
from .consolidation import scope_memberships


def membership_review(bundle):
    shared = defaultdict(list)
    captured = defaultdict(list)
    for persona, entry in bundle.get("results", {}).items():
        for scope in entry.get("scopes", []):
            if scope["kind"] in ("site", "group", "collection"):
                shared[scope["kind"], scope["id"]].append(scope)
            elif scope["kind"] == "device":
                captured[scope["id"]].append(persona)
    # Merge only observed scope metadata with matching entity and parent IDs.
    # A contradictory scope is excluded from resolution rather than selected.
    known_scopes = []
    conflicting = set()
    for key, observations in shared.items():
        signatures = {tuple((field, type((s.get("metadata") or {}).get(field)).__name__,
                             str((s.get("metadata") or {}).get(field)))
                            for field in ("id", "collectionId")) for s in observations}
        if len(signatures) == 1:
            known_scopes.append(observations[0])
        else:
            conflicting.add(key)
    # Duplicate scope IDs across different kinds are ambiguous.
    id_counts = Counter(s["id"] for s in known_scopes)
    for s in known_scopes:
        if id_counts[s["id"]] != 1:
            conflicting.add((s["kind"], s["id"]))
    known_scopes = [s for s in known_scopes if (s["kind"], s["id"]) not in conflicting]
    inventory = bundle.get("inventory")
    raw_devices = defaultdict(list)
    unqualified = 0
    for record in inventory if isinstance(inventory, list) else []:
        raw = record.get("inventory") if isinstance(record, dict) else None
        serial = health_serial(raw)
        try:
            sid = scope_id(raw) if isinstance(raw, dict) else None
        except ValueError:
            sid = None
        if not serial or not sid:
            unqualified += 1
            continue
        raw_devices[sid].append((serial, raw))
    serial_counts = Counter(serial for records in raw_devices.values() for serial, _ in records)
    scope_ids = {s["id"] for s in known_scopes}
    devices = []
    for sid, records in sorted(raw_devices.items()):
        if len(records) != 1 or serial_counts[records[0][0]] != 1 or sid in scope_ids:
            unqualified += len(records)
            continue
        serial, raw = records[0]
        devices.append({"id": sid, "kind": "device", "metadata": raw,
                        "name": raw.get("deviceName") or sid})
    memberships = scope_memberships([*known_scopes, *devices])
    groups = defaultdict(list)
    unknown = Counter()
    for device in devices:
        sid = device["id"]
        for kind in ("site", "group", "collection"):
            parent = memberships[sid][kind]
            if parent is None:
                unknown[kind] += 1
            else:
                groups[kind, parent].append(sid)
    rows = []
    for (kind, sid), observations in sorted(shared.items()):
        counts = [(s.get("metadata") or {}).get("deviceCount") for s in observations]
        reported = counts[0] if counts and all(type(n) is int and n >= 0 and n == counts[0] for n in counts) else None
        members = groups[kind, sid]
        observed = len(members) if isinstance(inventory, list) and (kind, sid) not in conflicting else None
        if (kind, sid) in conflicting:
            state = "scope_identity_conflict"
        elif reported is None or observed is None:
            state = "count_unavailable"
        elif observed == reported:
            state = "observed_count_matches"
        elif observed < reported:
            state = "observed_below_reported"
        else:
            state = "observed_above_reported"
        rows.append({"kind": kind, "scope": sid, "name": observations[0].get("name") or sid,
                     "reported": reported, "observed": observed, "state": state,
                     "observed_members": members, "captured_configuration_members": sum(d in captured for d in members),
                     "unknown_inventory_membership": unknown[kind] if isinstance(inventory, list) else None})
    return {"rows": rows, "inventory_available": isinstance(inventory, list),
            "qualified_inventory_identities": len(devices), "unqualified_inventory_records": unqualified,
            "unknown_membership_by_kind": dict(unknown), "complete": False, "safe_to_apply": False}


def anonymous_membership_review(bundle):
    report = membership_review(bundle)
    counts = Counter((row["kind"], row["state"]) for row in report["rows"])
    return {"inventory_available": report["inventory_available"],
            "qualified_inventory_identities": report["qualified_inventory_identities"],
            "unqualified_inventory_records": report["unqualified_inventory_records"],
            "unknown_membership_by_kind": report["unknown_membership_by_kind"],
            "scope_count_comparisons": [{"kind": kind, "state": state, "scopes": n}
                                        for (kind, state), n in sorted(counts.items())],
            "complete": False, "safe_to_apply": False}
