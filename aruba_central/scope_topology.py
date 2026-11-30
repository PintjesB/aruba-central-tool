"""Private scope relationship explorer; no physical topology or precedence inference."""
from collections import Counter, defaultdict
from .consolidation import scope_memberships,placement_index
from .scope_evidence import assignment_identity

def scope_topology(bundle, persona, *, selected=""):
    entry=bundle["results"][persona]
    records=defaultdict(list)
    for scope in entry["scopes"]:
        records[scope["id"]].append(scope)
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
    membership=scope_memberships(entry["scopes"])
    for sid,links in sorted(membership.items()):
        for kind,target in sorted(links.items()):
            edges.append({"device":sid,"kind":kind,"target":target,
                          "status":"observed_membership" if target is not None else "unverified"})
    cohort=None
    if selected:
        if selected not in nodes:
            raise ValueError("Unknown scope")
        _,_,names,recipients=placement_index(entry["scopes"])
        known,unknown=recipients[selected]
        cohort={"scope_state":"unique_scope" if nodes[selected]["records"]==1 else "ambiguous_scope",
                "known":[{"id":sid,"name":names.get(sid,sid)} for sid in sorted(known)],
                "uncertain":[{"id":sid,"name":names.get(sid,sid)} for sid in sorted(unknown-known)]}
        edges=[r for r in edges if r["device"]==selected or r["target"]==selected]
        retained={selected}|{r["device"] for r in edges}|{r["target"] for r in edges if r["target"] is not None}
        nodes={key:value for key,value in nodes.items() if key in retained}
    return {"nodes":list(nodes.values()),"edges":edges,"counts":dict(Counter(r["status"] for r in edges)),
            "cohort":cohort,"complete":False,"safe_to_apply":False}
