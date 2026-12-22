"""Private scope relationship explorer; no physical topology or precedence inference."""
from collections import Counter, defaultdict
from .consolidation import placement_index, reported_scope_memberships, review_scope_ids, scope_selector_key
from .scope_evidence import assignment_identity

def _scope_records(entry):
    records=defaultdict(list)
    for scope in entry["scopes"]:
        if (key:=scope_selector_key(scope.get("id"))) is not None:
            records[key].append(scope)
    return records


def scope_topology_options(entry):
    """Offer one linkable value per usable selector; never choose an alias name."""
    return [(sid, (items[0].get("name") or sid) if len(items)==1 else sid)
            for sid,items in _scope_records(entry).items()]


def scope_topology(bundle, persona, *, selected=""):
    entry=bundle["results"][persona]
    records=_scope_records(entry)
    nodes={}
    for sid,items in sorted(records.items()):
        valid=len(items)==1
        nodes[sid]={"id":sid,"kind":items[0]["kind"] if valid else "ambiguous",
                    "name":(items[0].get("name") or sid) if valid else sid,
                    "records":len(items),"assignments":0}
    from .central_tool import canonical
    assignment_variants=defaultdict(set)
    for row in (bundle.get("library") or {}).get("assignments",{}).get("rows",[]):
        key=assignment_identity(row)
        if key and key[1]==persona and key[0] in nodes:
            nodes[key[0]]["assignments"]+=1
            assignment_variants[key].add(canonical(row))
    identities=Counter(key[0] for key in assignment_variants)
    conflicts=Counter(key[0] for key,variants in assignment_variants.items() if len(variants)>1)
    for sid,node in nodes.items():
        node["assignment_identities"]=identities[sid]
        node["conflicting_assignment_identities"]=conflicts[sid]
    edges=[]
    membership=reported_scope_memberships(entry["scopes"])
    for sid,links in sorted(membership.items()):
        for kind,target in sorted(links.items()):
            edges.append({"device":sid,"kind":kind,"target":target,
                          "status":"observed_membership" if target is not None else "unverified"})
    cohort=None
    if selected:
        if selected not in nodes:
            raise ValueError("Unknown scope")
        _,_,names,recipients=placement_index(entry["scopes"])
        known,unknown=recipients[records[selected][0]["id"]]
        def describe(ids):
            return [{"id":scope_selector_key(sid),"name":names[sid] if len(records[scope_selector_key(sid)])==1 else scope_selector_key(sid)}
                    for sid in review_scope_ids(ids)]
        cohort={"scope_state":"unique_scope" if nodes[selected]["records"]==1 else "ambiguous_scope",
                "known":describe(known),"uncertain":describe(unknown-known)}
        edges=[r for r in edges if r["device"]==selected or r["target"]==selected]
        retained={selected}|{r["device"] for r in edges}|{r["target"] for r in edges if r["target"] is not None}
        nodes={key:value for key,value in nodes.items() if key in retained}
    result={"nodes":list(nodes.values()),"edges":edges,"counts":dict(Counter(r["status"] for r in edges)),
            "cohort":cohort,"complete":False,"safe_to_apply":False}
    unverified=len(entry["scopes"])-sum(map(len,records.values()))
    if unverified:
        result["unverified_scope_records"]=unverified
    return result
