"""Rank captured candidate placements by explicit review objectives."""
from .bulk_review import source_recipient_evidence,source_recipient_index
from .destination_review import DestinationEvidence,destination_prerequisite_review

OBJECTIVES=("minimize_propagation","prefer_library","minimize_definitions")
def placement_optimizer(bundle,findings,*,objective="minimize_propagation",limit=100):
    if objective not in OBJECTIVES:raise ValueError("Unknown optimization objective")
    if not 1<=limit<=500:raise ValueError("Invalid optimization limit")
    index=DestinationEvidence(bundle)
    recipient_indexes={}
    eligible=[f for f in findings if f["preview_selectable"] and f["action"] in ("promote_local","reuse_library","remove_override")]
    eligible.sort(key=lambda f:(-len(f["sources"]),f["id"]))
    rows=[]
    for f in eligible[:limit]:
        persona=f["persona"]
        entry=bundle["results"][persona]
        if persona not in recipient_indexes:recipient_indexes[persona]=source_recipient_index(entry)
        recipients=source_recipient_evidence(entry,f["sources"],index=recipient_indexes[persona])
        choices=[]
        action=f["action"]
        if action=="remove_override":choices=[("Retain inherited settings",None)]
        elif action=="reuse_library":choices=[("Existing Library",{"kind":"library"})]
        else:
            if not any(b.get("destination")=="library" for b in f.get("blocked_destinations",[])):
                choices.append(("Library",{"kind":"library"}))
            choices.extend((r.get("name") or r["scope"],r) for r in f["placement_options"])
        options=[]
        for label,dest in choices[:20]:
            d=dest or {}
            review=destination_prerequisite_review(bundle,f,dest,recipients,index=index,limit=500)
            extra=len(d.get("additional_devices",[]))
            extra_matching=len(d.get("additional_already_matching",[]))
            extra_unverified=max(0,extra-extra_matching)
            unknown=len({r["scope"] for r in recipients["unknown"]+d.get("unknown_membership",[])})
            gaps=sum(v for k,v in review["counts"].items() if k!="definition_observed")+sum(v for k,v in review["transitive_prerequisites"]["counts"].items() if k!="definition_observed")
            reduction=len(f["sources"])-(1 if action=="promote_local" and not any(s["scope"]==d.get("scope") for s in f["sources"]) else 0)
            if action=="promote_local" and any(s["scope"]==d.get("scope") for s in f["sources"]):reduction-=1
            options.append({"label":label,"kind":d.get("kind","inheritance"),"scope":d.get("scope"),"additional":extra,"additional_already_matching":extra_matching,"additional_not_confirmed_matching":extra_unverified,
                            "unknown":unknown,"reference_gaps":gaps,"truncated":review["truncated"],
                            "conditional_reduction":max(0,reduction)})
        def rank(o):
            baseline=(o["truncated"],o["unknown"],o["reference_gaps"])
            preference=(o["additional"],o["kind"]!="library",-o["conditional_reduction"]) if objective=="minimize_propagation" else (
                o["kind"]!="library",o["additional"],-o["conditional_reduction"]) if objective=="prefer_library" else (
                -o["conditional_reduction"],o["additional"],o["kind"]!="library")
            return baseline+preference+(o["label"],)
        options.sort(key=rank)
        rows.append({"id":f["id"],"module":f["module"],"identity":f["identity"],"persona":persona,"action":action,
                     "sources":len(f["sources"]),"options":options,"options_truncated":len(choices)>20})
    return {"rows":rows,"eligible":len(eligible),"truncated":len(eligible)>limit,"objective":objective,
            "complete":False,"safe_to_apply":False}
