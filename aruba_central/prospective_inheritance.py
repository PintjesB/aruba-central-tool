"""Conditional source-path review using documented captured precedence.

Additive named profiles and count-qualified singleton DNS/NTP observations
are reviewed separately. Never infer effective behavior from an omitted
membership, conflicting read, implicit default or unknown source.
"""
from .consolidation import scope_memberships
from .inheritance_review import PRECEDENCE,ADDITIVE,ATOMIC,TOPOLOGY_REVIEW
from .standard_evidence import collection_count_qualified,conflicting_profiles

REVIEW_FAMILIES=ADDITIVE|(ATOMIC-TOPOLOGY_REVIEW)

def atomic_observation(index,persona,scope,module):
    view=index.view(persona,scope,module)
    if not collection_count_qualified(view) or len(view.get("profiles",{}))>1:
        return None,{"state":"atomic_cardinality_unverified"}
    conflicts=conflicting_profiles(index.bundle,persona,module,scope,view,side="effective")
    if conflicts:return None,{"state":"individual_evidence_conflict"}
    if not view["profiles"]:return None,{"state":"count_confirmed_absence"}
    identity=next(iter(view["profiles"]))
    return identity,index.target(persona,scope,module,identity)
from .destination_review import DestinationEvidence
from .central_tool import canonical,field_differences
from .svi_review import positive_svi_index

def prospective_inheritance(bundle,persona,device,module,identity,destination,*,_context=None):
    if persona not in bundle["results"] or module not in REVIEW_FAMILIES:raise ValueError("Choose a supported review family")
    entry=bundle["results"][persona]
    index,members,svis=_context if _context is not None else (
        DestinationEvidence(bundle),scope_memberships(entry["scopes"]),
        positive_svi_index(bundle,persona) if module=="layer2-vlan" else {})
    if device not in members or len(index.scopes[persona,device])!=1:raise ValueError("Unknown or ambiguous device")
    atomic=module in ATOMIC
    current_identity,current=atomic_observation(index,persona,device,module) if atomic else (identity,index.target(persona,device,module,identity))
    chain=[]
    result={"current":current,"chain":chain,"status":"unqualified","candidate":None,"differences":None,
            "behavior_verified":False,"complete":False,"safe_to_apply":False,
            "review_mode":"atomic_singleton" if atomic else "additive",
            "current_identity":current_identity,"candidate_identity":None,"setting_differences":None}
    if atomic and (current_identity!=identity or current["state"]!="definition_observed"):
        result["status"]="atomic_device_identity_or_cardinality_unverified";return result
    if module=="layer2-vlan" and (identity=="1" or current.get("body",{}).get("is-l3-vlan") is True or svis.get((device,identity))):
        result["status"]="protected_routing";return result
    target_records=index.scopes[persona,destination]
    if len(target_records)!=1 or target_records[0]["kind"] not in PRECEDENCE:raise ValueError("Choose an exact captured ancestor scope")
    kind=target_records[0]["kind"]
    if members[device][kind]!=destination:
        result["status"]="destination_membership_unverified";return result
    target_identity,target=atomic_observation(index,persona,destination,module) if atomic else (identity,index.target(persona,destination,module,identity))
    result["proposed_source"]=target
    result["candidate_identity"]=target_identity
    if current["state"]!="definition_observed" or target["state"]!="definition_observed":return result
    target_ann=target.get("collection_annotations")
    if not isinstance(target_ann,dict) or target_ann.get("aruba-annotation:inherited") is not False or target_ann.get("aruba-annotation:object_type") not in ("LOCAL","SHARED") or target_ann.get("aruba-annotation:is_default") is True:
        result["status"]="destination_source_unverified";return result
    current_ann=current.get("collection_annotations")
    if not isinstance(current_ann,dict) or current_ann.get("aruba-annotation:is_default") is True or current_ann.get("aruba-annotation:inherited") is not True:
        result["status"]="device_override_or_source_unverified";return result
    for parent in PRECEDENCE:
        sid=members[device][parent]
        if sid is None:
            chain.append({"kind":parent,"scope":None,"state":"membership_unverified"})
            result["status"]="higher_precedence_unverified";return result
        observed_identity,observation=atomic_observation(index,persona,sid,module) if atomic else (identity,index.target(persona,sid,module,identity))
        chain.append({"kind":parent,"scope":sid,"state":observation["state"],"identity":observed_identity})
        if sid==destination:
            result["candidate"]=target["body"]
            result["differences"]=field_differences(current["body"],target["body"])
            result["status"]="matching_literal_candidate" if canonical(current["body"])==canonical(target["body"]) else "different_literal_candidate"
            if atomic:
                result["setting_differences"]=field_differences({k:v for k,v in current["body"].items() if k!="name"},{k:v for k,v in target["body"].items() if k!="name"})
                if current_identity!=target_identity:
                    result["status"]="atomic_identity_changed"
            return result
        if observation["state"]=="count_confirmed_absence":continue
        ann=observation.get("collection_annotations")
        if observation["state"]=="definition_observed" and isinstance(ann,dict) and ann.get("aruba-annotation:inherited") is True and observed_identity==target_identity and canonical(observation["body"])==canonical(target["body"]):
            chain[-1]["state"]="matching_inherited_observation";continue
        result["status"]="higher_precedence_unverified";return result
    return result


def prospective_cohort(bundle,persona,module,identity,destination,*,offset=0,limit=50):
    from collections import Counter
    from .consolidation import placement_index
    if persona not in bundle["results"] or module not in REVIEW_FAMILIES or not identity or type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=100:
        raise ValueError("Invalid cohort review")
    captured_scopes=bundle["results"][persona]["scopes"]
    if sum(s["id"]==destination for s in captured_scopes)!=1:
        raise ValueError("Choose an exact unambiguous captured ancestor")
    membership,scopes,_,recipients=placement_index(captured_scopes)
    if scopes[destination]["kind"] not in PRECEDENCE:raise ValueError("Choose a captured ancestor")
    known,unknown=recipients[destination]
    devices=sorted(known)
    rows=[]
    context=(DestinationEvidence(bundle),membership,
             positive_svi_index(bundle,persona) if module=="layer2-vlan" else {})
    for device in devices[offset:offset+limit]:
        result=prospective_inheritance(bundle,persona,device,module,identity,destination,_context=context)
        rows.append({"device":device,"status":result["status"],"chain":result["chain"]})
    return {"rows":rows,"counts":dict(Counter(r["status"] for r in rows)),"total":len(devices),"uncertain_membership":len(unknown-known),"offset":offset,"limit":limit,"behavior_verified":False,"safe_to_apply":False}


def source_annotation_reason(observation, *, inherited):
    """Fixed evidence categories; never promote an omitted annotation."""
    ann=observation.get("collection_annotations")
    if not isinstance(ann,dict):
        return "annotation_missing_or_invalid"
    if ann.get("aruba-annotation:is_default") is True:
        return "explicit_default_source"
    value=ann.get("aruba-annotation:inherited")
    if type(value) is not bool:
        return "inheritance_annotation_unverified"
    if value is not inherited:
        return "inherited_source_not_direct" if not inherited else "device_source_not_inherited"
    if not inherited and ann.get("aruba-annotation:object_type") not in ("LOCAL","SHARED"):
        return "object_type_unverified"
    return "literal_source_annotation_observed"


def prospective_blocker(result):
    status=result["status"]
    if status=="unqualified":
        for key,prefix in (("current","device"),("proposed_source","destination")):
            observation=result.get(key,{})
            state=observation.get("state")
            if state!="definition_observed":
                known={"count_confirmed_absence","individual_only","individual_evidence_conflict",
                       "ambiguous_scope","ambiguous_collection","atomic_cardinality_unverified","unqualified"}
                return prefix+"_"+(state if state in known else "evidence_unavailable")
    if status=="destination_source_unverified":
        return source_annotation_reason(result.get("proposed_source",{}),inherited=False)
    if status=="device_override_or_source_unverified":
        return source_annotation_reason(result.get("current",{}),inherited=True)
    if status=="higher_precedence_unverified" and result["chain"]:
        state=result["chain"][-1]["state"]
        known={"membership_unverified","individual_only","individual_evidence_conflict",
               "ambiguous_scope","ambiguous_collection","atomic_cardinality_unverified","unqualified"}
        return "higher_"+(state if state in known else "definition_source_unverified")
    return status


def prospective_alternatives(bundle, persona, device, module, identity):
    """Compare every captured ancestor of one device using the same evidence index.

    This is a bounded comparison of existing literal definitions, not an
    optimization of proposed changes, assignments or resultant behavior.
    """
    if persona not in bundle["results"] or module not in REVIEW_FAMILIES or not identity:
        raise ValueError("Choose a supported review family and identity")
    entry = bundle["results"][persona]
    index = DestinationEvidence(bundle)
    members = scope_memberships(entry["scopes"])
    if device not in members or len(index.scopes[persona, device]) != 1:
        raise ValueError("Unknown or ambiguous device")
    context = (index, members, positive_svi_index(bundle, persona) if module == "layer2-vlan" else {})
    rows = []
    for kind in PRECEDENCE:
        sid = members[device][kind]
        if sid is None or len(index.scopes[persona, sid]) != 1:
            rows.append({"kind": kind, "scope": None, "status": "membership_unverified",
                         "candidate_identity": None, "field_difference_count": None, "blocker_reason": "membership_unverified"})
            continue
        if index.scopes[persona, sid][0]["kind"] != kind:
            rows.append({"kind": kind, "scope": sid, "status": "scope_kind_unqualified",
                         "candidate_identity": None, "field_difference_count": None})
            continue
        result = prospective_inheritance(bundle, persona, device, module, identity, sid, _context=context)
        rows.append({"kind": kind, "scope": sid, "status": result["status"],
                     "candidate_identity": result["candidate_identity"],
                     "blocker_reason": prospective_blocker(result),
                     "field_difference_count": len(result["differences"]) if result["differences"] is not None else None})
    return {"rows": rows, "behavior_verified": False, "global_optimum_verified": False,
            "complete": False, "safe_to_apply": False}
