"""Conditional source-path review using documented captured precedence.

Only additive named profiles are modeled. Never infer effective behavior from
an omitted membership, conflicting read, implicit default or unknown source.
"""
from .consolidation import scope_memberships
from .inheritance_review import PRECEDENCE,ADDITIVE
from .destination_review import DestinationEvidence
from .central_tool import canonical,field_differences
from .svi_review import positive_svi_index

def prospective_inheritance(bundle,persona,device,module,identity,destination,*,_context=None):
    if persona not in bundle["results"] or module not in ADDITIVE:raise ValueError("Choose a supported additive profile family")
    entry=bundle["results"][persona]
    index,members,svis=_context if _context is not None else (
        DestinationEvidence(bundle),scope_memberships(entry["scopes"]),
        positive_svi_index(bundle,persona) if module=="layer2-vlan" else {})
    if device not in members:raise ValueError("Unknown device")
    current=index.target(persona,device,module,identity)
    chain=[]
    result={"current":current,"chain":chain,"status":"unqualified","candidate":None,"differences":None,
            "behavior_verified":False,"complete":False,"safe_to_apply":False}
    if module=="layer2-vlan" and (identity=="1" or current.get("body",{}).get("is-l3-vlan") is True or svis.get((device,identity))):
        result["status"]="protected_routing";return result
    target_records=index.scopes[persona,destination]
    if len(target_records)!=1 or target_records[0]["kind"] not in PRECEDENCE:raise ValueError("Choose an exact captured ancestor scope")
    kind=target_records[0]["kind"]
    if members[device][kind]!=destination:
        result["status"]="destination_membership_unverified";return result
    target=index.target(persona,destination,module,identity)
    result["proposed_source"]=target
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
        observation=index.target(persona,sid,module,identity)
        chain.append({"kind":parent,"scope":sid,"state":observation["state"]})
        if sid==destination:
            result["candidate"]=target["body"]
            result["differences"]=field_differences(current["body"],target["body"])
            result["status"]="matching_literal_candidate" if canonical(current["body"])==canonical(target["body"]) else "different_literal_candidate"
            return result
        if observation["state"]=="count_confirmed_absence":continue
        ann=observation.get("collection_annotations")
        if observation["state"]=="definition_observed" and isinstance(ann,dict) and ann.get("aruba-annotation:inherited") is True and canonical(observation["body"])==canonical(target["body"]):
            chain[-1]["state"]="matching_inherited_observation";continue
        result["status"]="higher_precedence_unverified";return result
    return result


def prospective_cohort(bundle,persona,module,identity,destination,*,offset=0,limit=50):
    from collections import Counter
    from .consolidation import placement_index
    if persona not in bundle["results"] or module not in ADDITIVE or not identity or type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=100:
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
