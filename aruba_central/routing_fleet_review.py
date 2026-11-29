"""Cross-device literal routing profile review, never a topology verdict."""
from collections import defaultdict
from .central_tool import canonical
from .group_review import device_profile_evidence
from .routing_review import ROUTING_FUNCTIONS
from .fleet_cohorts import cohort_selection

# Device-local port identities are not fleet-wide routing profile identities.
FLEET_ROUTING_MODULES = ("vlan-interfaces", "loopback-interfaces", "mgmt-interfaces",
                         "vrfs", "static-route", "ospfv2", "ospfv3", "bgp")


def routing_fleet(bundle, persona, module, identity="", cohort=""):
    if persona not in ROUTING_FUNCTIONS or persona not in bundle["results"]:
        raise ValueError("Unknown routing function")
    if module not in FLEET_ROUTING_MODULES:
        raise ValueError("Unknown fleet routing family")
    entry = bundle["results"][persona]
    records = defaultdict(list)
    for row in entry["modules"].get(module, {}).get("scope_results", []):
        records[row["scope"]].append(row)
    keyed = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {})
    selection = cohort_selection(entry["scopes"], cohort)
    devices = cohort_selection(entry["scopes"])["devices"]
    identities = set()
    for scope in devices:
        sid = scope["id"]
        for record in records[sid]:
            for side in ("local", "effective"):
                view = record.get(side + "_view", {})
                if view.get("status") == "list_parsed":
                    identities.update(view.get("profiles", {}))
        for key, sides in keyed.get(sid, {}).get(module, {}).items():
            if any(sides.get(side, {}).get("status") == "identity_observed" and
                   isinstance(sides[side].get("profile"), dict) for side in ("local", "effective")):
                identities.add(key)
    if identity and identity not in identities:
        raise ValueError("Unknown observed routing identity")
    rows, variants = [], {}
    if identity:
        for scope in selection["devices"]:
            sid = scope["id"]
            evidence = device_profile_evidence(bundle, persona, module, sid, records[sid], {identity})[identity]
            effective = evidence["effective"]
            body = effective["collection_body"]
            number = None
            if effective["state"] == "observed" and isinstance(body, dict):
                key = canonical(body)
                if key not in variants:
                    variants[key] = {"number": len(variants) + 1, "body": body, "devices": 0}
                variants[key]["devices"] += 1
                number = variants[key]["number"]
            rows.append({"device": sid, "name": scope.get("name") or sid,
                         "saved": evidence["local"]["state"], "effective": effective["state"],
                         "variant": number,
                         "detail_observed": any(isinstance(v[k], dict) for v in evidence.values()
                                                for k in ("collection_body", "individual_body"))})
    return {"identities": sorted(identities), "rows": rows, "variants": list(variants.values()),
            "cohort": selection, "complete": False, "forwarding_verified": False, "safe_to_apply": False}
