"""Read-only readiness for direct device-scope Library VLAN migration.

Library assignment and local override coexistence is not qualified.
Do not generate an executable plan or infer safe ordering for these writes.
"""
from .vlan_change import writable,direct_local,direct_assignment,exact,inherited_reference,LabEvidenceError

def library_source_review(state,sources,body,*,reuse):
    writable(body)
    vid=state["vlan"]
    if str(body["vlan"])!=vid or not sources or len(sources)!=len(set(sources)):
        raise ValueError("Invalid source selection")
    existing=state["library"].get(vid)
    assignments=[a for a in state["assignments"] if a[2:]==["layer2-vlan",vid]]
    reasons=[]
    if reuse and not exact(existing,body):reasons.append("saved_library_reuse_not_observed")
    if existing is not None and not exact(existing,body):reasons.append("different_library_body")
    if existing is None and assignments:reasons.append("dangling_assignment_observed")
    if len({tuple(a) for a in assignments})!=len(assignments):reasons.append("duplicate_assignment")
    rows=[]
    for sid in sorted(sources):
        blockers=[]
        if state["kinds"].get(sid)!="device":
            blockers.append("source_not_device")
        else:
            if not direct_local(state,sid,vid,body):blockers.append("local_or_effective_body_unqualified")
            if direct_assignment(state,sid,vid) in state["assignments"]:blockers.append("existing_direct_assignment")
            if not state["memberships"].get(sid,{}).get("complete"):blockers.append("membership_unqualified")
            else:
                try:inherited_reference(state,sid,vid,body)
                except LabEvidenceError:blockers.append("ancestor_body_conflict")
            if sid not in state["svis"] or vid in state["svis"][sid]:blockers.append("svi_dependency")
            if sid not in state["operational"]:blockers.append("operational_baseline_unqualified")
        rows.append({"scope":sid,"reasons":blockers,"state":"blocked" if blockers else "literal_baseline_qualified"})
    ready=not reasons and all(not row["reasons"] for row in rows)
    return {"status":"baseline_qualified_lab_required" if ready else "review_required",
            "library_definition":"matching_existing" if existing is not None and exact(existing,body) else "not_observed" if existing is None else "different",
            "existing_assignments":assignments,"sources":rows,"reasons":reasons,
            "coexistence_verified":False,"safe_to_apply":False,"production_qualified":False,"central_mutations":0}
