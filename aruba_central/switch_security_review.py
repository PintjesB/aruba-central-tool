"""Read-only switch first-hop/security evidence. No inferred defaults or protection verdict."""
from .central_tool import PERSONAS, canonical

# Explicit fields documented in the switch-system, VLAN and interface schemas.
# https://developer.arubanetworks.com/new-central-config/reference/replaceswitchsystemprofilebyid
# https://developer.arubanetworks.com/new-central-config/reference/createlayer2vlanl2vlanbyid
# https://developer.arubanetworks.com/new-central-config/reference/updateethernetinterfacesinterfacebyid
# https://developer.arubanetworks.com/new-central-config/reference/replaceswportprofilesprofilebyid
FIELDS = {
    "switch-system": ("dynamic-arp-inspection", "port-security"),
    "layer2-vlan": ("dhcpv4-snooping", "dhcpv6-snooping", "nd-snooping", "dynamic-arp-inspection", "destination-guard"),
    "ethernet-interfaces": ("dhcpv4-snooping", "dhcpv6-snooping", "ip-source-lockdown", "dynamic-arp-inspection", "port-security"),
    "sw-port-profiles": ("dhcpv4-snooping", "dhcpv6-snooping", "ip-source-lockdown", "dynamic-arp-inspection"),
}


def field_observation(profile, field):
    if not isinstance(profile, dict):
        return {"state": "profile_unavailable"}
    if field not in profile:
        return {"state": "not_returned"}
    value = profile[field]
    if value is None:
        state = "null_returned"
    elif isinstance(value, dict):
        state = "settings_observed" if value else "empty_object"
    else:
        state = "shape_unqualified"
    return {"state": state, "value": value}


def switch_security_review(bundle, persona, device):
    if persona not in PERSONAS or persona not in bundle["results"]:
        raise ValueError("Select a captured switch function")
    entry = bundle["results"][persona]
    if not any(s["kind"] == "device" and s["id"] == device for s in entry["scopes"]):
        raise ValueError("Select a captured switch")
    keyed = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {}).get(device, {})
    rows, modules = [], []
    for module, fields in FIELDS.items():
        records = [r for r in entry["modules"].get(module, {}).get("scope_results", []) if r["scope"] == device]
        capture = records[0] if len(records) == 1 else {}
        views = [capture.get(side + "_view", {}) for side in ("local", "effective")]
        profiles = [v.get("profiles", {}) if v.get("status") == "list_parsed" else {} for v in views]
        module_keyed = keyed.get(module, {})
        identities = set(profiles[0]) | set(profiles[1]) | set(module_keyed)
        modules.append({"module": module, "identities": len(identities),
                        "local_status": views[0].get("status", "not_collected"),
                        "effective_status": views[1].get("status", "not_collected"),
                        "local_count_confirmed": views[0].get("count_confirmed") is True,
                        "effective_count_confirmed": views[1].get("count_confirmed") is True})
        for identity in sorted(identities):
            saved, applied = [v.get(identity) for v in profiles]
            detail = module_keyed.get(identity, {})
            for field in fields:
                observations = {}
                conflict = False
                for side, profile in (("local", saved), ("effective", applied)):
                    collection = field_observation(profile, field)
                    direct_read = detail.get(side, {})
                    direct_status = direct_read.get("status", "not_collected")
                    direct = field_observation(direct_read.get("profile") if direct_status == "identity_observed" else None, field)
                    if (isinstance(profile, dict) and direct_status == "identity_observed"
                            and isinstance(direct_read.get("profile"), dict)
                            and canonical(collection) != canonical(direct)):
                        conflict = True
                    observations[side] = {"collection": collection, "individual": direct, "individual_status": direct_status}
                rows.append({"module": module, "identity": identity, "field": field,
                             "observations": observations, "conflict": conflict})
    return {"modules": modules, "rows": rows, "complete": False,
            "operational_protection_verified": False, "safe_to_apply": False}
