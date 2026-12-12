"""Matrix of exact shared profile visibility and assignment observations."""
from collections import defaultdict,Counter
from .assignment_review import assignment_review
from .destination_review import DestinationEvidence
from .central_tool import canonical,profile_body

def assignment_matrix(bundle,persona,module,*,offset=0,limit=20,device_offset=0,device_limit=20,profile_filter="",device_filter="",cohort=""):
    if persona not in bundle["results"]:raise ValueError("Unknown function")
    if offset<0 or device_offset<0 or not 1<=limit<=50 or not 1<=device_limit<=50:raise ValueError("Invalid matrix window")
    entry=bundle["results"][persona]
    library=(bundle.get("library") or {}).get("modules",{}).get(module,{})
    profiles=library.get("profiles",{}) if library.get("status")=="list_parsed" else {}
    counts=Counter(s["id"] for s in entry["scopes"])
    devices={s["id"]:s.get("name") or s["id"] if counts[s["id"]]==1 else s["id"] for s in entry["scopes"] if s["kind"]=="device"}
    unknown=set()
    if cohort:
        from .consolidation import placement_index
        _,scopes,_,recipients=placement_index(entry["scopes"])
        if cohort not in scopes:raise ValueError("Unknown cohort")
        known,unknown=recipients[cohort]
        devices={sid:label for sid,label in devices.items() if sid in known}
    profile_ids=sorted(key for key in profiles if profile_filter.casefold() in key.casefold())
    matching_devices=sorted(sid for sid,label in devices.items() if device_filter.casefold() in sid.casefold() or device_filter.casefold() in label.casefold())
    ids=profile_ids[offset:offset+limit]
    device_ids=matching_devices[device_offset:device_offset+device_limit]
    assignments=assignment_review(bundle,module,persona,
                                  profile_window=set(ids),device_window=set(device_ids))["rows"]
    by_pair=defaultdict(list)
    for a in assignments:
        for recipient in a["recipients"]:
            by_pair[a["identity"],recipient["scope"]].append({"scope":a["scope"],"state":recipient["status"]})
    index=DestinationEvidence(bundle)
    rows=[]
    for identity in ids:
        expected=index.target("Library","",module,identity)
        cells=[]
        for sid in device_ids:
            observed=index.target(persona,sid,module,identity)
            state=observed["state"]
            if state=="definition_observed" and expected["state"]=="definition_observed":
                state="matching_body" if canonical(observed["body"])==canonical(expected["body"]) else "different_body"
            elif expected["state"]!="definition_observed":
                state="library_unqualified"
            refs=by_pair[identity,sid]
            cells.append({"scope":sid,"state":state,"assignments":refs})
        rows.append({"identity":identity,"cells":cells,"states":dict(Counter(c["state"] for c in cells)),"devices_with_assignment_observations":sum(bool(c["assignments"]) for c in cells)})
    return {"rows":rows,"devices":[{"id":sid,"name":devices[sid]} for sid in device_ids],
            "profile_total":len(profile_ids),"device_total":len(matching_devices),"all_profiles":len(profiles),"all_devices":len(devices),"uncertain_membership":len(unknown-set(devices)),"offset":offset,"device_offset":device_offset,
            "complete":False,"safe_to_apply":False}
