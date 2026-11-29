"""Bounded dependency review starting from proposed-body direct references."""
from collections import defaultdict,deque,Counter
from .central_tool import canonical,parse_reference_ids
from .advanced_review import profile_reference_observations

def transitive_destination_review(index,roots,*,limit=1000):
    """Traverse observed named definitions in each exact destination context.

    Never cross scope boundaries, infer membership, expand compact sets,
    or replace missing bodies with Library or other-function observations.
    """
    contexts=defaultdict(list)
    for row in roots:
        if row["status"]=="definition_observed" and row.get("target") is not None:
            contexts[row["persona"],row["scope"]].append(row)
    rows=[]
    truncated=False
    examined=0
    def result():
        return {"rows":rows,"counts":dict(Counter(r["status"] for r in rows)),
                "examined":examined,"truncated":truncated,"complete":False,"safe_to_apply":False}
    for (persona,scope),direct in sorted(contexts.items()):
        view=index.view(persona,scope,"layer2-vlan")
        vlans={k:v for k,v in view.get("profiles",{}).items() if isinstance(v,dict) and parse_reference_ids(k)=={k}} if view.get("status")=="list_parsed" else {}
        queue=deque()
        seen=set()
        for root in direct:
            key=(root["target_module"],root["target"])
            if key not in seen:
                seen.add(key)
                queue.append((key,root["target_evidence"]["body"],1))
        while queue:
            (module,identity),body,depth=queue.popleft()
            for target_module,target,path in profile_reference_observations(module,identity,body,vlans,known_ids=set(vlans)):
                if examined>=limit:
                    truncated=True
                    return result()
                examined+=1
                row={"persona":persona,"scope":scope,"source_module":module,"source":identity,
                     "target_module":target_module,"target":target if isinstance(target,str) else None,
                     "path":list(path),"depth":depth+1}
                if isinstance(target,tuple):
                    row["status"]="set_members_require_review"
                    row["target_member_ranges"]=[list(r) for r in target]
                elif target is None:
                    row["status"]="reference_unqualified"
                else:
                    evidence=index.target(persona,scope,target_module,target)
                    row["target_evidence"]=evidence
                    row["status"]=evidence["state"]
                    key=(target_module,target)
                    if evidence["state"]=="definition_observed" and key not in seen:
                        seen.add(key)
                        queue.append((key,evidence["body"],depth+1))
                rows.append(row)
    return result()
