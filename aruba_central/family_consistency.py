"""Bounded cross-device literal profile consistency, not compliance certification."""
from collections import Counter,defaultdict
from .central_tool import canonical
from .destination_review import DestinationEvidence
from .consolidation import placement_index

def family_consistency(bundle,persona,module,*,cohort="",keyword="",offset=0,limit=30):
    if persona not in bundle["results"] or module not in bundle["results"][persona]["modules"]:
        raise ValueError("Unknown captured configuration family")
    if not isinstance(keyword,str) or len(keyword)>256 or type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=50:
        raise ValueError("Invalid review window")
    entry=bundle["results"][persona]
    devices={s["id"] for s in entry["scopes"] if s["kind"]=="device"}
    uncertain=set()
    if cohort:
        _,scopes,_,recipients=placement_index(entry["scopes"])
        if cohort not in scopes:raise ValueError("Unknown cohort")
        known,unknown=recipients[cohort]
        devices&=known
        uncertain=unknown-known
    index=DestinationEvidence(bundle)
    identities=set();coverage=Counter()
    for sid in sorted(devices):
        view=index.view(persona,sid,module)
        coverage[view.get("status","not_collected")]+=1
        if view.get("status")=="list_parsed":
            identities.update(k for k in view.get("profiles",{}) if keyword.casefold() in k.casefold())
    selected=sorted(identities)[offset:offset+limit]
    rows=[]
    for identity in selected:
        groups=defaultdict(list)
        states=Counter();other=[]
        for sid in sorted(devices):
            target=index.target(persona,sid,module,identity)
            states[target["state"]]+=1
            if target["state"]=="definition_observed":
                groups[canonical(target["body"])].append(sid)
            else:other.append({"device":sid,"state":target["state"],"collection_status":target["collection_status"],"individual_status":target["individual_status"]})
        variants=[{"devices":members} for _,members in sorted(groups.items())]
        rows.append({"identity":identity,"variants":variants,"states":dict(states),"other_observations":other})
    return {"rows":rows,"total":len(identities),"offset":offset,"limit":limit,"devices":len(devices),"uncertain_membership":len(uncertain),"coverage":dict(coverage),"complete":False,"safe_to_apply":False}


def compare_variants(bundle,persona,module,report,identity,left,right):
    from .central_tool import field_differences
    row=next((row for row in report["rows"] if row["identity"]==identity),None)
    if row is None or left==right or not any(left in group["devices"] for group in row["variants"]) or not any(right in group["devices"] for group in row["variants"]):
        raise ValueError("Select two qualified devices from the current profile window")
    index=DestinationEvidence(bundle)
    a=index.target(persona,left,module,identity)
    b=index.target(persona,right,module,identity)
    if a["state"]!="definition_observed" or b["state"]!="definition_observed":
        raise ValueError("Variant evidence unavailable")
    return {"identity":identity,"left":left,"right":right,"fields":field_differences(a["body"],b["body"]),"complete":False,"safe_to_apply":False}
