"""Private scope relationship explorer; no physical topology or precedence inference."""
from collections import Counter, defaultdict
from .consolidation import scope_memberships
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
    for row in (bundle.get("library") or {}).get("assignments",{}).get("rows",[]):
        key=assignment_identity(row)
        if key and key[1]==persona and key[0] in nodes:
            nodes[key[0]]["assignments"]+=1
    edges=[]
    membership=scope_memberships(entry["scopes"])
    for sid,links in sorted(membership.items()):
        for kind,target in sorted(links.items()):
            edges.append({"device":sid,"kind":kind,"target":target,
                          "status":"observed_membership" if target is not None else "unverified"})
    if selected:
        if selected not in nodes:
            raise ValueError("Unknown scope")
        edges=[r for r in edges if r["device"]==selected or r["target"]==selected]
        retained={selected}|{r["device"] for r in edges}|{r["target"] for r in edges if r["target"] is not None}
        nodes={key:value for key,value in nodes.items() if key in retained}
    return {"nodes":list(nodes.values()),"edges":edges,"counts":dict(Counter(r["status"] for r in edges)),
            "complete":False,"safe_to_apply":False}
