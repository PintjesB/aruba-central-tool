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
    ambiguous=sum(s["id"]==device for s in entry["scopes"])!=1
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
                         "views": {side: {"state": "ambiguous_scope" if ambiguous else "ambiguous_collection" if len(records) > 1 else
                                          records[0].get(side + "_view", {}).get("status", "not_collected") if records else "not_collected",
                                          "count_confirmed": not ambiguous and len(records) == 1 and collection_count_qualified(records[0].get(side + "_view", {}))}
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
    vrf_review = vrf_compatibility_review(bundle, persona, device, rows)
    policy_review = svi_policy_review(bundle, persona, device, rows)
    return {"rows": rows, "coverage": coverage, "vrf_review": vrf_review, "policy_review": policy_review, "complete": False,
            "forwarding_verified": False, "adjacencies_verified": False, "safe_to_apply": False}


# The reference extractor owns the schema-qualified paths. Service and
# policy consumers are included without adding them to routed interface counts.
VRF_CONSUMER_MODULES = ("ethernet-interfaces", "portchannels", "vlan-interfaces",
                        "loopback-interfaces", "dns", "ntp", "snmp", "role-acls")


def vrf_compatibility_review(bundle, persona, device, routing_rows):
    """Review observed VRF references against same-device, same-view evidence.

    Saved reference observations do not imply local VRF definitions are
    required. An inherited effective VRF is a separate observation. No
    default VRF, route installation, or supported hardware is inferred.
    """
    from .advanced_review import explicit_references
    from collections import Counter
    entry = bundle["results"][persona]
    consumers = [row for row in routing_rows if row["module"] in VRF_CONSUMER_MODULES]
    extra = set(VRF_CONSUMER_MODULES) - set(ROUTING_MODULES)
    keyed = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {}).get(device, {})
    for module in sorted(extra):
        records = [r for r in entry["modules"].get(module, {}).get("scope_results", []) if r["scope"] == device]
        identities = {identity for record in records for side in ("local", "effective")
                      for identity in record.get(side+"_view", {}).get("profiles", {})
                      if record.get(side+"_view", {}).get("status") == "list_parsed"}
        identities.update(identity for identity,sides in keyed.get(module, {}).items()
                          if any(sides.get(side, {}).get("status") == "identity_observed" for side in ("local","effective")))
        for identity, evidence in device_profile_evidence(bundle,persona,module,device,records,identities).items():
            consumers.append({"module":module,"identity":identity,"evidence":evidence})
    refs = []
    target_ids = set()
    for row in consumers:
        row["vrf_associations"] = []
        for side, evidence in row["evidence"].items():
            # Ambiguous collection observations have no selected body.
            # Conflicting individual bodies are retained but cannot qualify.
            for field in ("collection_body", "individual_body"):
                body = evidence[field]
                if not isinstance(body,dict):
                    continue
                for module,target,path in explicit_references(body,module=row["module"]):
                    if module != "vrfs":
                        continue
                    association={"module":row["module"],"identity":row["identity"],
                        "view":side,"source":field,"path":list(path),"vrf":target,
                        "source_state":evidence["state"]}
                    row["vrf_associations"].append(association)
                    refs.append(association)
                    if target is not None:
                        target_ids.add(target)
    vrf_records = [r for r in entry["modules"].get("vrfs", {}).get("scope_results", []) if r["scope"] == device]
    targets = device_profile_evidence(bundle,persona,"vrfs",device,vrf_records,target_ids)
    for ref in refs:
        if ref["vrf"] is None:
            ref.update(target_state="identity_unqualified",status="reference_unqualified")
            continue
        target=targets[ref["vrf"]][ref["view"]]
        ref["target_state"]=target["state"]
        ref["status"]=("source_unqualified" if ref["source_state"] != "observed" else
                       "same_view_definition_observed" if target["state"] == "observed" else
                       "saved_definition_not_observed" if ref["view"] == "local" and target["state"] == "count_confirmed_absent" else
                       "effective_vrf_not_observed" if ref["view"] == "effective" and target["state"] == "count_confirmed_absent" else
                       "target_unqualified")
    # Count distinct effective configured references; a matching keyed read
    # must not inflate the reported number of discrepancies.
    effective = {(r["module"],r["identity"],tuple(r["path"]),r["vrf"],r["status"])
                 for r in refs if r["view"]=="effective" and r["source"]=="collection_body"}
    return {"references":refs,"effective_counts":dict(Counter(key[-1] for key in effective)),
            "complete":False,"forwarding_verified":False,"safe_to_apply":False}


def svi_policy_review(bundle, persona, device, routing_rows):
    """Compare explicitly configured inbound policy names to captured definitions.

    The SVI schema documents ip-access-group-in. The policy schema documents
    association at security-policy.association and type at the profile root.
    Neither omitted association nor ACL family is inferred. This is not
    policy installation, packet matching or platform applicability evidence.
    """
    from collections import Counter
    from .advanced_review import explicit_references
    entry=bundle["results"][persona]
    refs=[]
    targets=set()
    for row in routing_rows:
        if row["module"]!="vlan-interfaces":
            continue
        for side,evidence in row["evidence"].items():
            for field in ("collection_body","individual_body"):
                body=evidence[field]
                if not isinstance(body,dict):
                    continue
                for module,target,path in explicit_references(body,module="vlan-interfaces"):
                    if module!="policies" or path!=("ip-access-group-in",):
                        continue
                    refs.append({"interface":row["identity"],"view":side,"source":field,
                        "source_state":evidence["state"],"policy":target,"path":list(path)})
                    if target is not None:
                        targets.add(target)
    records=[r for r in entry["modules"].get("policies",{}).get("scope_results",[]) if r["scope"]==device]
    definitions=device_profile_evidence(bundle,persona,"policies",device,records,targets)
    for row in refs:
        target=row["policy"]
        if target is None:
            row.update(target_state="identity_unqualified",status="reference_unqualified")
            continue
        definition=definitions[target][row["view"]]
        row["target_state"]=definition["state"]
        body=definition["collection_body"]
        if definition["state"]=="observed" and isinstance(body,dict):
            security=body.get("security-policy")
            association=security.get("association") if isinstance(security,dict) else None
            policy_type=body.get("type")
            row["policy_type"]=policy_type if isinstance(policy_type,str) else None
            row["association"]=association if isinstance(association,str) else None
        else:
            association=None
        if row["source_state"]!="observed":
            status="source_unqualified"
        elif definition["state"]=="count_confirmed_absent":
            status="effective_policy_not_observed" if row["view"]=="effective" else "saved_definition_not_observed"
        elif definition["state"]!="observed":
            status="target_unqualified"
        elif association=="ASSOCIATION_INTERFACE":
            status="explicit_interface_association"
        elif association=="ASSOCIATION_ROLE":
            status="explicit_role_association_review"
        else:
            status="association_unqualified"
        row["status"]=status
    effective={(r["interface"],r["policy"],r["status"]) for r in refs
               if r["view"]=="effective" and r["source"]=="collection_body"}
    return {"references":refs,"effective_counts":dict(Counter(key[-1] for key in effective)),
            "complete":False,"enforcement_verified":False,"safe_to_apply":False}
