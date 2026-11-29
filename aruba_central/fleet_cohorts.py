"""Select observed fleet membership without treating unknown devices as nonmembers."""
from collections import Counter
from .consolidation import scope_memberships

COHORT_KINDS = ("site", "group", "collection")


def cohort_selection(scopes, selector=""):
    counts = Counter(s["id"] for s in scopes)
    unique = [s for s in scopes if counts[s["id"]] == 1]
    membership = scope_memberships(unique)
    devices = {}
    for scope in scopes:
        if scope["kind"] == "device":
            devices.setdefault(scope["id"], scope if counts[scope["id"]]==1 else {"id":scope["id"],"kind":"device","name":scope["id"]})
    options = [("", "All captured devices")]
    targets = {}
    for kind, label in (("site", "Site"), ("group", "Device group"), ("collection", "Site collection")):
        for scope in sorted((s for s in unique if s["kind"] == kind),
                            key=lambda s: ((s.get("name") or s["id"]).casefold(), s["id"])):
            key = kind + ":" + scope["id"]
            targets[key] = (kind, scope["id"])
            options.append((key, f'{label}: {scope.get("name") or scope["id"]} [{scope["id"]}]'))
        key = kind + ":unknown"
        targets[key] = (kind, None)
        options.append((key, f"{label}: unresolved membership"))
    if selector and selector not in targets:
        raise ValueError("Unknown captured fleet cohort")
    selected = set(devices)
    unknown = set()
    if selector:
        kind, destination = targets[selector]
        unknown = {sid for sid in devices if membership.get(sid, {}).get(kind) is None}
        selected = {sid for sid in devices if membership.get(sid, {}).get(kind) == destination}
    return {"options": options, "devices": [devices[sid] for sid in sorted(selected)],
            "total": len(devices), "unknown": len(unknown),
            "excluded_unknown": len(unknown - selected), "complete": False}
