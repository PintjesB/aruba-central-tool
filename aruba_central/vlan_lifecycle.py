"""Consolidated VLAN lifecycle investigation, never a retirement approval."""
from collections import Counter,defaultdict
from .destination_review import DestinationEvidence
from .vlan_membership import target_matches
from .vlan_operational_review import vlan_operational_review
from .svi_review import positive_svi_index
from .central_tool import parse_reference_ids,canonical

def vlan_lifecycle(bundle,references,persona,identity,*,cohort=""):
    if persona not in bundle["results"] or parse_reference_ids(identity)!={identity}:raise ValueError("Select a captured function and numeric VLAN ID")
    entry=bundle["results"][persona]
    idx=DestinationEvidence(bundle)
    svi=positive_svi_index(bundle,persona)
    consumers=defaultdict(list)
    for ref in references:
        if ref["persona"]==persona and target_matches(ref,"layer2-vlan",identity):
            consumers[str(ref["scope"])].append(ref)
    devices={s["id"] for s in entry["scopes"] if s["kind"]=="device"}
    uncertain=set()
    if cohort:
        from .consolidation import placement_index
        _,scopes,_,recipients=placement_index(entry["scopes"])
        if cohort not in scopes:raise ValueError("Unknown scope cohort")
        known,unknown=recipients[cohort]
        devices&=known
        uncertain=unknown-known
    rows=[]
    for sid in sorted(devices):
        target=idx.target(persona,sid,"layer2-vlan",identity)
        refs=consumers[sid]
        effective=[r for r in refs if r.get("source_view")=="effective"]
        operational=vlan_operational_review(bundle,persona,sid,identity)
        protected=bool(svi.get((sid,identity))) or target.get("body",{}).get("is-l3-vlan") is True
        state=("protected_default_vlan" if identity=="1" else "protected_svi" if protected else "references_observed" if effective else
               "port_membership_observed" if operational["port_state"]=="reported_port_membership" else
               "empty_port_lists_review" if target["state"]=="definition_observed" and operational["port_state"]=="both_port_lists_reported_empty" and not operational["may_be_truncated"] else "unqualified_usage")
        rows.append({"scope":sid,"definition":target,"references":refs,"effective_reference_count":len(effective),
                     "operational":operational,"status":state})
    variants=Counter(canonical(r["definition"]["body"]) for r in rows if r["definition"]["state"]=="definition_observed")
    return {"rows":rows,"library":idx.target("Library","","layer2-vlan",identity),
            "effective_variants":len(variants),"uncertain_membership":len(uncertain),"counts":dict(Counter(r["status"] for r in rows)),
            "retirement_verified":False,"complete":False,"safe_to_apply":False}


def vlan_target_review(lifecycle,identity,expected_name):
    """Literal name and identity availability review, never a create decision."""
    if not isinstance(expected_name,str) or not expected_name.strip() or len(expected_name)>128 or any(ord(c)<32 for c in expected_name):
        raise ValueError("Choose a nonempty literal VLAN name")
    def state(observation,protected=False):
        if protected or identity=="1":return "protected_vlan_review"
        if observation["state"]=="count_confirmed_absence":return "definition_not_observed"
        if observation["state"]!="definition_observed":return "definition_unqualified"
        name=observation.get("body",{}).get("name")
        if not isinstance(name,str):return "name_unqualified"
        return "literal_name_match" if name==expected_name else "literal_name_difference"
    rows=[]
    for row in lifecycle["rows"]:
        observation=row["definition"]
        rows.append({"scope":row["scope"],"name":observation.get("body",{}).get("name"),"state":state(observation,row["status"] in ("protected_svi","protected_default_vlan"))})
    return {"rows":rows,"counts":dict(Counter(r["state"] for r in rows)),"library_state":state(lifecycle["library"],lifecycle["library"].get("body",{}).get("is-l3-vlan") is True),"expected_name":expected_name,"uncertain_membership":lifecycle["uncertain_membership"],"complete":False,"safe_to_apply":False}
