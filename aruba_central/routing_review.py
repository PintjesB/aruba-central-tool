"""Read-only routed configuration evidence, not a routing table or forwarding proof."""
from collections import defaultdict
from .central_tool import PERSONAS, GATEWAY_PERSONAS, canonical, svi_vlan_id
from .group_review import device_profile_evidence
from .standard_evidence import collection_count_qualified

ROUTING_FUNCTIONS = PERSONAS | GATEWAY_PERSONAS
ROUTING_MODULES = ("vlan-interfaces", "loopback-interfaces", "mgmt-interfaces", "ethernet-interfaces",
                   "portchannels", "vrfs", "static-route", "ospfv2", "ospfv3", "bgp")


def routing_review(bundle, persona, device):
    if persona not in ROUTING_FUNCTIONS or persona not in bundle["results"]:
        raise ValueError("Select a captured routing-capable function")
    entry = bundle["results"][persona]
    if not any(s["kind"] == "device" and s["id"] == device for s in entry["scopes"]):
        raise ValueError("Select a captured device")
    keyed = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {}).get(device, {})
    rows, coverage = [], []
    effective_svis = defaultdict(list)
    for module in ROUTING_MODULES:
        records = [r for r in entry["modules"].get(module, {}).get("scope_results", []) if r["scope"] == device]
        direct = keyed.get(module, {})
        identities = set()
        for record in records:
            for side in ("local", "effective"):
                capture = record.get(side + "_view", {})
                if capture.get("status") == "list_parsed":
                    identities.update(capture.get("profiles", {}))
        identities.update(identity for identity, sides in direct.items()
                          if any(sides.get(side, {}).get("status") == "identity_observed"
                                 and isinstance(sides[side].get("profile"), dict) for side in ("local", "effective")))
        coverage.append({"module": module, "collection_records": len(records),
                         "views": {side: {"state": "ambiguous_collection" if len(records) > 1 else
                                          records[0].get(side + "_view", {}).get("status", "not_collected") if records else "not_collected",
                                          "count_confirmed": len(records) == 1 and collection_count_qualified(records[0].get(side + "_view", {}))}
                                   for side in ("local", "effective")}})
        observations = device_profile_evidence(bundle, persona, module, device, records, identities)
        for identity, sides in observations.items():
            # Include interface profiles only when a positive explicit routed
            # setting is observed. Unknown interfaces are not classified L2.
            if module in ("ethernet-interfaces", "portchannels"):
                bodies = [side[key] for side in sides.values() for key in ("collection_body", "individual_body")]
                if not any(isinstance(body, dict) and (body.get("routing") is True or
                           any(field in body for field in ("ipv4", "ipv6", "vrf-forwarding", "vrrp")))
                           for body in bodies):
                    continue
            local, effective = sides["local"], sides["effective"]
            comparison = "unqualified"
            if local["state"] == effective["state"] == "observed":
                comparison = "matching_body" if canonical(local["collection_body"]) == canonical(effective["collection_body"]) else "different_body"
            elif local["state"] == "count_confirmed_absent" and effective["state"] == "observed":
                comparison = "effective_only_count_confirmed"
            row = {"module": module, "identity": identity, "evidence": sides, "comparison": comparison,
                   "vlan_associations": []}
            if module == "vlan-interfaces":
                for side, evidence in sides.items():
                    for source in ("collection_body", "individual_body"):
                        body = evidence[source]
                        if not isinstance(body, dict):
                            continue
                        try:
                            vid = svi_vlan_id(body)
                        except (ValueError, TypeError, AttributeError):
                            continue
                        row["vlan_associations"].append({"vlan": vid, "view": side, "source": source})
                        if side == "effective" and source == "collection_body" and evidence["state"] == "observed":
                            effective_svis[vid].append(identity)
            rows.append(row)
    # Compare only literal positively identified SVI VLAN IDs to the exact
    # device VLAN collection. Never infer a default VRF, route or next hop.
    vlan_records = [r for r in entry["modules"].get("layer2-vlan", {}).get("scope_results", []) if r["scope"] == device]
    ids = {association["vlan"] for row in rows for association in row["vlan_associations"]}
    vlan_evidence = device_profile_evidence(bundle, persona, "layer2-vlan", device, vlan_records, ids)
    for row in rows:
        for association in row["vlan_associations"]:
            observation = vlan_evidence[association["vlan"]][association["view"]]
            association["vlan_state"] = observation["state"]
            association["duplicate_effective_svi"] = len(effective_svis[association["vlan"]]) > 1
    return {"rows": rows, "coverage": coverage, "complete": False,
            "forwarding_verified": False, "adjacencies_verified": False, "safe_to_apply": False}
