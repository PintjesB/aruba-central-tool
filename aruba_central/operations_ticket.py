"""Private ticket drafts and allowlisted, identifier-free sharing copy."""
from collections import Counter

from .bulk_review import source_recipient_evidence, source_recipient_index
from .optimization_worklist import engineering_group_id
from .review_dispositions import finding_key

CATEGORIES = {
    "remove_override": "Matching Global profiles",
    "promote_local": "Repeated local profiles",
    "reuse_library": "Matching Library profiles",
    "duplicates": "Duplicate Library definitions",
    "ports": "Repeated switchport settings",
}
TICKET_FIELDS = {
    "title": ("Ticket title", "Configuration change review", 120),
    "rollout": ("Rollout steps", "Confirm the approved scope and baseline. Apply the approved steps to one target, validate it, then continue in stages.", 2400),
    "rollback": ("Rollback checks", "Stop if the pilot fails. Restore the approved baseline and verify management access and affected services.", 2400),
    "validation": ("Post-change validation", "Capture a new snapshot. Compare selected settings with the intended state and check service behavior separately.", 2400),
}


def ticket_search(workspace, bundle, binding, selection, query):
    catalog = {}
    if len(query) > 160:
        raise ValueError("Search with 160 characters or fewer.")
    terms = query.casefold().split()
    selection = set(selection)
    matches = {}
    for row in workspace.optimization_worklist(bundle):
        key = finding_key(binding, row)
        if key in selection:
            catalog[key] = row
        searchable = " ".join((row["profile"], row["module"], row["persona"], CATEGORIES[row["category"]])).casefold()
        if all(term in searchable for term in terms):
            matches[key] = row
    return list(matches.items()), catalog


def recipient_names(workspace, bundle, rows):
    """Resolve positive recipient identities from the same review findings."""
    categories = {row["category"] for row in rows}
    findings = ({row["id"]: row for row in workspace.consolidation_snapshot(bundle)}
                if categories & {"remove_override", "promote_local", "reuse_library"} else {})
    engineering = workspace.advanced_snapshot(bundle) if categories & {"duplicates", "ports"} else {}
    groups = {
        group: {engineering_group_id(group, item): item for item in engineering.get(field, [])}
        for group, field in (("duplicates", "library_duplicates"), ("ports", "port_groups"))
    }
    indexes = {}
    devices = {}
    for row in rows:
        category, group = row["category"], row["params"]["group"]
        if group in findings and category in {"remove_override", "promote_local", "reuse_library"}:
            entry = bundle["results"][row["persona"]]
            if row["persona"] not in indexes:
                indexes[row["persona"]] = source_recipient_index(entry)
            evidence = source_recipient_evidence(entry, findings[group]["sources"], index=indexes[row["persona"]])
            for device in evidence["known"]:
                devices[row["persona"], device["scope"]] = device["name"]
        elif category == "ports" and group in groups["ports"]:
            selected = groups["ports"][group]
            requested = {port["scope"] for port in selected["ports"]}
            scopes = bundle["results"][row["persona"]]["scopes"]
            counts = Counter(s["id"] for s in scopes)
            for scope in scopes:
                if scope["id"] in requested and scope["kind"] == "device" and counts[scope["id"]] == 1:
                    devices[row["persona"], scope["id"]] = scope.get("name") or scope["id"]
        elif category == "duplicates" and group in groups["duplicates"]:
            for usage in groups["duplicates"][group]["usage"].values():
                for device in usage["shared_devices"]:
                    devices[device["persona"], device["scope"]] = device.get("name") or device["scope"]
    return sorted(((persona, sid, label) for (persona, sid), label in devices.items()),
                  key=lambda item: (item[2].casefold(), item[0], item[1]))


def ticket_drafts(workspace, bundle, rows, fields, snapshot):
    """Only vetted static text and numeric aggregates enter the sharing copy."""
    devices = recipient_names(workspace, bundle, rows)
    known = len(devices)
    unknown = sum(row["unknown"] or 0 for row in rows)
    uncounted = sum(row["unknown"] is None for row in rows)
    context = (f"{known} uniquely identified captured devices. "
               f"{unknown} unresolved recipient observations across findings. "
               f"{uncounted} findings lack an unresolved-recipient count.")
    private = [fields["title"], f"Baseline snapshot: {snapshot}", context, "", "Captured evidence"]
    for row in rows:
        private.append(f"- {CATEGORIES[row['category']]} | {row['module']} | {row['persona']} | "
                       f"{row['profile']} | {row['instances']} {row['unit']} | {row['next_step']}")
    if devices:
        private.extend(["", "Affected devices observed", *(
            f"- {label} ({persona}, scope {sid})" for persona, sid, label in devices)])
    sharing = ["Configuration change review", context, "", "Selected finding categories"]
    counts = Counter(row["category"] for row in rows)
    sharing.extend(f"- {CATEGORIES[key]}: {counts[key]}" for key in CATEGORIES if counts[key])
    for key in ("rollout", "rollback", "validation"):
        label, default, _ = TICKET_FIELDS[key]
        private.extend(["", label, fields[key]])
        sharing.extend(["", label, default])
    footer = ["", "Review draft. Approval and operational checks are required before implementation.", ""]
    return "\n".join(private + footer), "\n".join(sharing + footer)
