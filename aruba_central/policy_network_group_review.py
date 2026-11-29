"""Review documented netdestination fields without interpreting packet match sets.

https://developer.arubanetworks.com/new-central-config/reference/updatenetgroupsnetgroupbyid
https://developer.arubanetworks.com/new-central-config/reference/readnetgroups
"""
from .advanced_review import explicit_references, target_reference_evidence
from .central_tool import canonical, profile_body
from .standard_evidence import conflicting_profiles

NETWORK_GROUP_STATES = ("chain_observed", "exclusion_cycle", "reference_unqualified",
                        "target_not_observed", "target_unqualified", "individual_evidence_conflict",
                        "exclusion_unqualified", "chain_limit")


def group_components(body):
    family = body.get("netdestination-type")
    items = body.get("items")
    return {"family": family if family in ("IPV4_ONLY", "IPV6_ONLY", "IPV4_IPV6_MIXED") else "unqualified",
            "invert": body["invert"] if type(body.get("invert")) is bool else None,
            "invert_returned": "invert" in body,
            "item_count": len(items) if isinstance(items, list) else None,
            "items_are_objects": isinstance(items, list) and all(isinstance(item, dict) for item in items),
            "preemptive_failover": body["preemptive-failover"] if type(body.get("preemptive-failover")) is bool else None,
            "additional_fields": sorted(set(body) - {"name", "description", "netdestination-type",
                                                     "invert", "exclude", "items", "preemptive-failover"})}


def network_group_evidence(bundle, persona, scope, body, view, *, limit=100):
    """Trace literal exclude identities only, in one collection context."""
    if view.get("pagination_status") not in (None, "complete", "pagination_exhausted"):
        view = {**view, "count_confirmed": False}
    profiles = view.get("profiles", {}) if view.get("status") == "list_parsed" else {}
    side = "library" if persona == "Library" else "effective"
    conflicts = conflicting_profiles(bundle, persona, "net-groups", scope, view, side=side)
    refs = []
    for module, identity, path in explicit_references(body, module="policies"):
        if module != "net-groups":
            continue
        row = {"path": list(path), "group": identity, "chain": [], "safe_to_apply": False}
        current = identity
        seen = set()
        state = "chain_limit"
        for _ in range(limit):
            if current is None:
                state = "reference_unqualified"
                break
            if current in seen:
                state = "exclusion_cycle"
                row["cycle_at"] = current
                break
            if current in conflicts:
                state = "individual_evidence_conflict"
                row["conflicting_identity"] = current
                break
            status, reason = target_reference_evidence(view, current, definition=persona == "Library")
            profile = profiles.get(current)
            if not isinstance(profile, dict):
                state = "target_not_observed" if status == "not_observed" else "target_unqualified"
                row["unresolved_identity"] = current
                row["target_evidence"] = reason
                break
            seen.add(current)
            group = profile_body(profile)
            row["chain"].append({"identity": current, "components": group_components(group), "definition": group})
            if "exclude" not in group:
                state = "chain_observed"
                break
            if not isinstance(group["exclude"], str) or not group["exclude"].strip():
                state = "exclusion_unqualified"
                break
            current = group["exclude"]
        row.update(status=state, context="library_definition" if persona == "Library" else "same_effective_scope",
                   match_set_verified=False)
        refs.append(row)
    return refs


def grouped_network_group_evidence(evidence):
    """Deduplicate exact evidence, retain all location associations."""
    groups = {}
    for row in evidence:
        key = canonical(row["references"])
        group = groups.setdefault(key, {"references": row["references"], "locations": []})
        group["locations"].append(row["location"])
    return sorted(groups.values(), key=lambda group: -len(group["locations"]))


# The published collection documents type HOST/address and NETWORK/prefix.
# https://www.postman.com/hpe-aruba-networking/new-hpe-aruba-networking-central/documentation/32717089-1d8b9f9e-2137-4a7d-b735-1b3c06f87e70?entity=request-32717089-95d190d5-edef-4414-ad62-f54e3bf9097c
def literal_ip_components(body, *, limit=2000):
    """Parse only literal address components, never the effective group set.

    Do not supply an omitted family, interpret default-host, VLAN overrides,
    inversion, exclusion or unrecognized fields. Explicit mixed-family lists
    retain the address family of each literal item separately. Ordered
    occurrences and original values are retained. A partial component list
    cannot establish absence or containment of the effective match set.
    """
    import ipaddress
    from collections import Counter
    items=body.get("items")
    family_value=body.get("netdestination-type")
    family={"IPV4_ONLY":4,"IPV6_ONLY":6,"IPV4_IPV6_MIXED":0}.get(family_value) if isinstance(family_value,str) else None
    result={"items":[],"unqualified":0,"truncated":False,"match_set_verified":False}
    if not isinstance(items,list):
        result["item_list_unqualified"]=True
        return result
    if family is None:
        result["unqualified"]=len(items)
        return result
    counts=Counter(item["index"] for item in items if isinstance(item,dict) and type(item.get("index")) is int)
    for occurrence,item in enumerate(items):
        if occurrence>=limit:
            result["truncated"]=True
            break
        if not isinstance(item,dict) or type(item.get("index")) is not int or item["index"]<0 or counts[item["index"]]!=1:
            result["unqualified"]+=1
            continue
        kind=item.get("type")
        field="address" if kind=="HOST" else "prefix" if kind=="NETWORK" else None
        if field is None or set(item)-{"index","type",field} or not isinstance(item.get(field),str) or "%" in item[field]:
            result["unqualified"]+=1
            continue
        try:
            value=ipaddress.ip_address(item[field]) if kind=="HOST" else ipaddress.ip_network(item[field],strict=True)
            if kind=="NETWORK" and "/" not in item[field]:
                raise ValueError("Explicit prefix required")
            if family and value.version!=family:
                raise ValueError("Address family mismatch")
        except ValueError:
            result["unqualified"]+=1
            continue
        low=high=int(value) if kind=="HOST" else None
        if kind=="NETWORK":
            low,high=int(value.network_address),int(value.broadcast_address)
        result["items"].append({"occurrence":occurrence,"index":item["index"],"kind":kind,
            "value":item[field],"version":value.version,"low":low,"high":high})
    return result


def literal_group_relationships(references, *, limit=1000, comparison_limit=50000):
    """Intersect literal components of distinct observed reference-chain definitions.

    No expansion of exclusions or inversion, no policy equivalence claim.
    Conflicting/unresolved chain definitions are not substituted from Library.
    """
    import ipaddress
    definitions, ambiguous, exclusion_edges = observed_group_definitions(references)
    parsed=[(identity,literal_ip_components(body)) for identity,(_,body) in sorted(definitions.items()) if identity not in ambiguous]
    pairs=[]
    comparisons=0
    truncated=any(report["truncated"] for _,report in parsed)
    for i,(left,a) in enumerate(parsed):
        for right,b in parsed[i+1:]:
            for x in a["items"]:
                for y in b["items"]:
                    if comparisons>=comparison_limit:
                        return {"pairs":pairs,"truncated":True,"match_set_verified":False}
                    comparisons+=1
                    if x["version"]!=y["version"]:
                        continue
                    low,high=max(x["low"],y["low"]),min(x["high"],y["high"])
                    if low>high:
                        continue
                    if len(pairs)>=limit:
                        return {"pairs":pairs,"truncated":True,"match_set_verified":False}
                    ip=ipaddress.IPv4Address if x["version"]==4 else ipaddress.IPv6Address
                    relation=("equal_component" if (x["low"],x["high"])==(y["low"],y["high"]) else
                              "left_contains_component" if (low,high)==(y["low"],y["high"]) else
                              "right_contains_component" if (low,high)==(x["low"],x["high"]) else "partial_overlap")
                    pairs.append({"left":left,"right":right,"left_item":x,"right_item":y,
                                  "intersection":[str(ip(low)),str(ip(high))],"relationship":relation,
                                  "left_excludes_right":(left,right) in exclusion_edges,
                                  "right_excludes_left":(right,left) in exclusion_edges})
    return {"pairs":pairs,"truncated":truncated,"match_set_verified":False}


def observed_group_definitions(references):
    """Index only definitions within one captured reference context."""
    definitions={}
    ambiguous=set()
    # Include observed exclusion targets, not just directly referenced roots.
    # Never substitute an ambiguous identity from another observation.
    exclusion_edges=set()
    for ref in references:
        chain=ref.get("chain", [])
        for node in chain:
            identity=node["identity"]
            signature=canonical(node["definition"])
            if identity in definitions and definitions[identity][0]!=signature:
                ambiguous.add(identity)
            definitions[identity]=(signature,node["definition"])
        if ref.get("status")=="individual_evidence_conflict":
            ambiguous.add(ref.get("conflicting_identity"))
        for parent, child in zip(chain, chain[1:]):
            if parent["definition"].get("exclude")==child["identity"]:
                exclusion_edges.add((parent["identity"],child["identity"]))
    return definitions, ambiguous, exclusion_edges


def literal_group_unions(references, *, limit=1000, comparison_limit=50000):
    """Compare unions of fully parsed explicit address items only.

    These are unions of captured literal components, not the effective
    group match sets. Inversion, exclusion, failover and rule context are
    not evaluated. Partial lists never qualify an aggregate comparison.
    """
    from ipaddress import IPv4Address, IPv6Address
    from .service_overlap_review import port_intersection
    definitions, ambiguous, _ = observed_group_definitions(references)
    groups = []
    incomplete = 0
    truncated = False
    for identity, (_, body) in sorted(definitions.items()):
        if identity in ambiguous:
            incomplete += 1
            continue
        report = literal_ip_components(body)
        if report["truncated"]:
            truncated = True
        if report["unqualified"] or report.get("item_list_unqualified") or report["truncated"] or not report["items"]:
            incomplete += 1
            continue
        families={r["version"] for r in report["items"]}
        # Mixed lists are not compared as a single numeric address space.
        # Keep whole-list comparisons restricted to one explicitly declared family.
        if len(families)!=1 or body.get("netdestination-type")=="IPV4_IPV6_MIXED":
            incomplete+=1
            continue
        family=next(iter(families))
        merged = []
        for low, high in sorted((r["low"],r["high"]) for r in report["items"]):
            if merged and low <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], high)
            else:
                merged.append([low, high])
        groups.append((identity,family,merged,len(report["items"])))
    pairs = []
    comparisons = 0
    def result():
        return {"pairs":pairs,"qualified_component_lists":len(groups),"unqualified_component_lists":incomplete,
                "comparisons":comparisons,"truncated":truncated,"match_set_verified":False,"safe_to_apply":False}
    for i,(left,family,a,count_a) in enumerate(groups):
        for right,other_family,b,count_b in groups[i+1:]:
            if comparisons >= comparison_limit:
                truncated = True
                return result()
            comparisons += 1
            if family != other_family:
                continue
            common = port_intersection(a,b)
            if not common:
                continue
            if len(pairs) >= limit:
                truncated = True
                return result()
            relationship = ("equal_literal_unions" if a == b else
                            "left_contains_literal_union" if common == b else
                            "right_contains_literal_union" if common == a else "partial_overlap")
            address = IPv4Address if family == 4 else IPv6Address
            size = sum(high-low+1 for low,high in common)
            pairs.append({"left":left,"right":right,"version":family,"left_items":count_a,"right_items":count_b,
                          "relationship":relationship,"intersection":[[str(address(low)),str(address(high))] for low,high in common],
                          "intersection_address_count":str(size),"match_set_verified":False})
    return result()


def subtract_intervals(left,right):
    """Subtract sorted disjoint inclusive integer intervals without enumeration."""
    result=[]
    j=0
    for low,high in left:
        while j<len(right) and right[j][1]<low:
            j+=1
        cursor=low
        k=j
        while k<len(right) and right[k][0]<=high:
            a,b=right[k]
            if cursor<a:
                result.append([cursor,min(high,a-1)])
            cursor=max(cursor,b+1)
            if cursor>high:
                break
            k+=1
        if cursor<=high:
            result.append([cursor,high])
        j=k
    return result


def explicit_exclusion_review(references,*,limit=1000):
    """Compute literal subtraction only for a complete single-level exclusion.

    HPE documents exclude as subtraction of another netdestination:
    https://developer.arubanetworks.com/new-central-config/reference/createnetgroupsnetgroupbyid
    Both definitions must explicitly disable inversion/failover, have the
    same single address family, and contain only fully parsed HOST/NETWORK
    entries. Nested exclusions and missing settings are not interpreted.
    This is configuration arithmetic, not device match-set verification.
    """
    from ipaddress import IPv4Address,IPv6Address
    definitions,ambiguous,edges=observed_group_definitions(references)
    report={"rows":[],"qualified":0,"unqualified":0,"truncated":False,
            "match_set_verified":False,"safe_to_apply":False}
    def intervals(body):
        if (set(body)-{"name","description","netdestination-type","items","invert","preemptive-failover","exclude"}
                or body.get("invert") is not False or body.get("preemptive-failover") is not False
                or body.get("netdestination-type") not in ("IPV4_ONLY","IPV6_ONLY")):
            return None
        parsed=literal_ip_components(body)
        if parsed["unqualified"] or parsed["truncated"] or parsed.get("item_list_unqualified") or not parsed["items"]:
            return None
        merged=[]
        for low,high in sorted((item["low"],item["high"]) for item in parsed["items"]):
            if merged and low<=merged[-1][1]+1:
                merged[-1][1]=max(high,merged[-1][1])
            else:
                merged.append([low,high])
        return parsed["items"][0]["version"],merged
    for name,(_,body) in sorted(definitions.items()):
        if "exclude" not in body:
            continue
        target=body["exclude"]
        if (name in ambiguous or not isinstance(target,str) or target in ambiguous or
                (name,target) not in edges or target not in definitions):
            report["unqualified"]+=1
            continue
        other=definitions[target][1]
        if "exclude" in other:
            report["unqualified"]+=1
            continue
        a,b=intervals(body),intervals(other)
        if a is None or b is None or a[0]!=b[0]:
            report["unqualified"]+=1
            continue
        if len(report["rows"])>=limit:
            report["truncated"]=True
            break
        family,left=a
        right=b[1]
        remainder=subtract_intervals(left,right)
        total=lambda ranges:sum(high-low+1 for low,high in ranges)
        address=IPv4Address if family==4 else IPv6Address
        report["rows"].append({"group":name,"excluded_group":target,"version":family,
            "original_address_count":str(total(left)),"removed_address_count":str(total(left)-total(remainder)),
            "remaining_address_count":str(total(remainder)),
            "remaining_ranges":[[str(address(low)),str(address(high))] for low,high in remainder],
            "match_set_verified":False})
        report["qualified"]+=1
    return report
