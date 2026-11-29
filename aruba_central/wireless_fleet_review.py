"""Compare literal SSID bodies across a selected captured AP function."""
from collections import defaultdict
from .central_tool import AP_PERSONAS, canonical
from .group_review import device_profile_evidence
from .fleet_cohorts import cohort_selection


def ssid_fleet(bundle, persona, identity="", cohort=""):
    if persona not in AP_PERSONAS or persona not in bundle["results"]:
        raise ValueError("Unknown AP function")
    entry = bundle["results"][persona]
    records = defaultdict(list)
    for row in entry["modules"].get("wlan-ssids", {}).get("scope_results", []):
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
        for key, sides in keyed.get(sid, {}).get("wlan-ssids", {}).items():
            if any(sides.get(side, {}).get("status") == "identity_observed" and
                   isinstance(sides[side].get("profile"), dict) for side in ("local", "effective")):
                identities.add(key)
    if identity and identity not in identities:
        raise ValueError("Unknown observed SSID identity")
    rows, groups = [], {}
    if identity:
        for scope in selection["devices"]:
            sid = scope["id"]
            evidence = device_profile_evidence(bundle, persona, "wlan-ssids", sid, records[sid], {identity})[identity]
            effective = evidence["effective"]
            body = effective["collection_body"]
            group = None
            if effective["state"] == "observed" and isinstance(body, dict):
                key = canonical(body)
                if key not in groups:
                    groups[key] = {"number": len(groups) + 1, "body": body, "devices": 0}
                groups[key]["devices"] += 1
                group = groups[key]["number"]
            rows.append({"device": sid, "name": scope.get("name") or sid,
                         "saved": evidence["local"]["state"], "effective": effective["state"],
                         "group": group,
                         "detail_observed": any(isinstance(v[k], dict) for v in evidence.values()
                                                for k in ("collection_body", "individual_body"))})
    return {"identities": sorted(identities), "rows": rows,
            "groups": list(groups.values()), "cohort": selection, "complete": False, "safe_to_apply": False}
