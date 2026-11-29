"""Review captured WLAN access configuration, not actual client authorization."""
from collections import Counter, defaultdict
from .central_tool import AP_PERSONAS, canonical
from .group_review import device_profile_evidence
from .standard_evidence import collection_count_qualified

ACCESS_MODULES = ("roles", "aaa-profile", "auth-servers", "server-groups", "layer2-vlan",
                  "named-vlan", "aliases", "policies", "role-acls", "captive-portal",
                  "auth-survivability", "certificate-usage")


def wireless_review(bundle, persona, device, references):
    if persona not in AP_PERSONAS or persona not in bundle["results"]:
        raise ValueError("Select a captured AP function")
    entry = bundle["results"][persona]
    if not any(s["kind"] == "device" and s["id"] == device for s in entry["scopes"]):
        raise ValueError("Select a captured access point")
    ambiguous=sum(s["id"]==device for s in entry["scopes"])!=1
    module = "wlan-ssids"
    records = [row for row in entry["modules"].get(module, {}).get("scope_results", []) if row["scope"] == device]
    views = {side: records[0].get(side + "_view", {}) if len(records) == 1 else {}
             for side in ("local", "effective")}
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {}).get(device, {}).get(module, {})
    identities = {identity for record in records for side in ("local", "effective")
                  for view in (record.get(side + "_view", {}),) if view.get("status") == "list_parsed"
                  for identity in view.get("profiles", {})}
    identities.update(identity for identity, sides in direct.items()
                      if any(sides.get(side, {}).get("status") == "identity_observed"
                             and isinstance(sides[side].get("profile"), dict) for side in ("local", "effective")))
    evidence = device_profile_evidence(bundle, persona, module, device, records, identities)
    by_identity = defaultdict(list)
    for ref in references:
        if (ref.get("persona") == persona and str(ref.get("scope")) == device
                and ref.get("source_module") == module and ref.get("source_view", "effective") in ("effective", "saved")
                and ref.get("source") in identities and ref.get("source_evidence") != "nac_enforcement"):
            by_identity[ref["source"]].append(ref)
    rows = []
    for identity, sides in evidence.items():
        local, effective = sides["local"], sides["effective"]
        comparison = "unqualified"
        if local["state"] == effective["state"] == "observed":
            comparison = "matching_body" if canonical(local["collection_body"]) == canonical(effective["collection_body"]) else "different_body"
        elif local["state"] == "count_confirmed_absent" and effective["state"] == "observed":
            comparison = "effective_only_count_confirmed"
        refs = by_identity[identity]
        counts = Counter((ref.get("source_view", "effective"), ref.get("status", "unresolved")) for ref in refs)
        rows.append({"identity": identity, "evidence": sides, "comparison": comparison, "references": refs,
                     "reference_counts": [{"view": side, "status": state, "count": n}
                                          for (side, state), n in sorted(counts.items())]})
    coverage = []
    for family in ACCESS_MODULES:
        matches = [row.get("effective_view", {}) for row in entry["modules"].get(family, {}).get("scope_results", []) if row["scope"] == device]
        captured = matches[0] if len(matches) == 1 else {}
        coverage.append({"module": family, "state": "ambiguous_scope" if ambiguous else "ambiguous_collection" if len(matches) > 1 else captured.get("status", "not_collected"),
                         "count_confirmed": not ambiguous and collection_count_qualified(captured),
                         "observed_identities": len(captured.get("profiles", {})) if captured.get("status") == "list_parsed" else None})
    return {"rows": rows, "collection_records": len(records), "views": {
                side: {"state": "ambiguous_scope" if ambiguous else "ambiguous_collection" if len(records) > 1 else view.get("status", "not_collected"),
                       "count_confirmed": not ambiguous and len(records) == 1 and collection_count_qualified(view)}
                for side, view in views.items()}, "access_coverage": coverage,
            "complete": False, "client_authorization_verified": False, "safe_to_apply": False}


def wireless_access_chain(bundle,persona,device,identity,references,*,limit=200):
    """Review downstream dependencies in the selected AP's effective context.

    A missing target or conflicting edge terminates a path; Library and
    other-device definitions are never substituted. A qualified root is
    necessary even when the graph contains independently observed edges.
    """
    from .dependency_impact import dependency_impact
    report=wireless_review(bundle,persona,device,references)
    selected=next((row for row in report["rows"] if row["identity"]==identity),None)
    if selected is None:
        raise ValueError("Unknown observed SSID identity")
    root_state=selected["evidence"]["effective"]["state"]
    scoped=[ref for ref in references if ref.get("persona")==persona and
            str(ref.get("scope"))==device and ref.get("source_view")=="effective"
            and ref.get("source_evidence")!="nac_enforcement"]
    result={"root_state":root_state,"paths":[],"boundaries":[],"cycles":[],
            "truncated":False,"client_authorization_verified":False,"safe_to_apply":False}
    if root_state!="observed" or sum(str(s["id"])==device for s in bundle["results"][persona]["scopes"])!=1:
        return result
    # This graph contains only one exact scope; filter to outgoing evidence
    # after the bounded general traversal. Incoming paths are not access chains.
    graph=dependency_impact(scoped,"wlan-ssids",identity,persona=persona,scope=device,limit=limit)
    result["paths"]=[p for p in graph["paths"] if p["direction"]=="dependencies"]
    result["boundaries"]=[p for p in graph["unqualified_boundaries"] if p["direction"]=="dependencies"]
    result["cycles"]=[p for p in graph["cycles"] if p["direction"]=="dependencies"]
    result["truncated"]=any(graph[k] for k in ("truncated","boundary_truncated","cycle_truncated"))
    return result
