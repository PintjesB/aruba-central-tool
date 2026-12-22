"""Private captured architecture inventory, without exporting configuration secrets."""
from collections import Counter,defaultdict
from .consolidation import reported_scope_memberships, scope_selector_counts, scope_selector_key
from .standard_evidence import collection_count_qualified
from .scope_evidence import assignment_identity
from .destination_review import DestinationEvidence

FAMILIES=("layer2-vlan","vlan-interfaces","vrfs","wlan-ssids","roles","policies","sw-port-profiles","auth-servers","server-groups")
def architecture_report(bundle):
    index=DestinationEvidence(bundle)
    functions=[]
    for persona,entry in sorted(bundle["results"].items()):
        counts=scope_selector_counts(entry["scopes"])
        unique={key:s for s in entry["scopes"] if counts[key:=scope_selector_key(s.get("id"))]==1}
        membership=reported_scope_memberships(entry["scopes"])
        devices=[]
        for sid,parents in sorted(membership.items()):
            scope=unique.get(sid,{})
            devices.append({"scope":sid,"name":scope.get("name") or sid,"identity_state":"observed" if sid in unique else "ambiguous",
                            "membership":{kind:{"scope":target,"name":unique[target].get("name") or target} if target in unique else None for kind,target in parents.items()}})
        families=[]
        for module in FAMILIES:
            observations=defaultdict(set)
            coverage=Counter()
            for device in devices:
                sid=device["scope"]
                view=index.view(persona,sid,module)
                coverage[view.get("status","not_collected")]+=1
                coverage["count_confirmed"]+=collection_count_qualified(view)
                if view.get("status")!="list_parsed":continue
                for identity in view.get("profiles",{}):
                    if index.target(persona,sid,module,identity)["state"]=="definition_observed":
                        observations[identity].add(sid)
            families.append({"module":module,"coverage":dict(coverage),"profiles":[{"identity":k,"device_count":len(v)} for k,v in sorted(observations.items())]})
        function={"persona":persona,"scope_counts":dict(sorted(Counter(s["kind"] for s in unique.values()).items())),
                  "ambiguous_scopes":sum(n>1 for n in counts.values()),"devices":devices,"families":families}
        unverified=len(entry["scopes"])-sum(counts.values())
        if unverified:
            function["unverified_scope_records"]=unverified
        functions.append(function)
    assignments=Counter()
    view=(bundle.get("library") or {}).get("assignments",{})
    for row in view.get("rows",[]):
        key=assignment_identity(row)
        if key:assignments[key[1],key[2]]+=1
    return {"captured_at":bundle.get("captured_at"),"functions":functions,
            "assignments":[{"persona":p,"module":m,"observations":n} for (p,m),n in sorted(assignments.items())],
            "assignment_status":view.get("status","not_collected"),
            "mixed_capture_times":bool(bundle.get("collection_checkpoint",{}).get("mixed_capture_times")),
            "complete":False,"safe_to_apply":False}
