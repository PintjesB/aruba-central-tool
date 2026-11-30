"""Staged operator review goals, not API payloads or execution instructions."""
from collections import Counter

def migration_review_sequence(plan,live):
    if live["selection_manifest"]!=plan["selection_manifest"]:raise ValueError("Selection mismatch")
    by_id={p["id"]:p for p in plan["recommendations"]}
    order=plan["review_order"]
    if len(by_id)!=len(plan["recommendations"]) or len(order)!=len(by_id) or set(order)!=set(by_id) or plan["cleanup_review_order"]!=list(reversed(order)):
        raise ValueError("Invalid reconstructed review order")
    stages=[]
    global_reasons=[]
    if live["status"]!="selected_collections_unchanged":global_reasons.append("fresh_collection_evidence_not_unchanged")
    if live["budget_exhausted"]:global_reasons.append("read_budget_exhausted")
    if live.get("assignment_state")=="collection_unqualified":
        global_reasons.append("assignment_collection_completeness_unverified")
    if live.get("assignment_state")=="observed_drift":
        global_reasons.append("assignment_drift_observed")
    if any(r.get("collection_gap_reason")=="both_empty_uncounted" for r in live.get("observations",[])):
        global_reasons.append("empty_collections_do_not_establish_absence")
    if any(r.get("positive_profile_comparison",{}).get("different_observations",0) for r in live.get("observations",[])):
        global_reasons.append("positive_profile_difference_observed")
    if live.get("keyed_assignment_evidence",{}).get("outcomes",{}).get("body_different",0):
        global_reasons.append("keyed_assignment_body_disagreement")
    if live.get("keyed_profile_evidence",{}).get("outcomes",{}).get("body_different",0):
        global_reasons.append("keyed_profile_body_disagreement")
    if any(r.get("status")=="baseline_individual_conflict" for r in live.get("observations",[])):
        global_reasons.append("baseline_collection_and_individual_evidence_conflict")
    validation=plan["validation"]
    if validation["uncertain_recipient_pairs"] or validation["possible_recipient_overlap_pairs"]:
        global_reasons.append("recipient_membership_or_overlap_unqualified")
    def goal(p):
        return {"proposal":p["id"],"persona":p["persona"],"module":p["module"],"identity":p["identity"],
                "destination":p["selected_destination"],"sources":p["sources"],"expected_body":p["local"]}
    for fid in order:
        p=by_id[fid];destination=p["selected_destination"] or {};prereq=p["destination_prerequisites"]
        reasons=list(global_reasons)
        if destination.get("additional_devices"):reasons.append("additional_recipients_require_review")
        if destination.get("unknown_membership") or p["recipient_evidence"]["unknown"]:reasons.append("recipient_membership_unqualified")
        if prereq["truncated"] or any(r["status"]!="definition_observed" for r in prereq["references"]):
            reasons.append("direct_prerequisites_unqualified")
        transitive=prereq.get("transitive_prerequisites",{})
        if transitive.get("truncated") or any(r["status"]!="definition_observed" for r in transitive.get("rows",[])):
            reasons.append("transitive_prerequisites_unqualified")
        if p.get("protected_svi_review"):reasons.append("protected_svi")
        stages.append({**goal(p),"stage":"destination_review","state":"blocked" if reasons else "operator_review_required",
            "goal":"confirm_retained_ancestor" if p["action"]=="remove_override" else
                   "confirm_matching_library_and_exact_assignments" if destination.get("kind")=="library" else
                   "confirm_exact_destination_definition_and_recipients",
            "reasons":reasons})
    for fid in plan["cleanup_review_order"]:
        p=by_id[fid]
        stages.append({**goal(p),"stage":"source_cleanup_review","state":"blocked_until_live_destination_and_behavior_review",
                       "goal":"confirm_source_specific_removal_and_preserved_effective_configuration",
                       "reasons":["destination_qualification_and_manual_approval_required"]})
    return {"stages":stages,"counts":dict(Counter(s["state"] for s in stages)),
            "execution_authorized":False,"rollback_qualified":False,"safe_to_apply":False}
