"""Greedy bounded scenario selection using the existing review-manifest gates."""
from .placement_optimizer import placement_optimizer
from .review_manifest import validate_selection,reconstruct_selection
from .review_dispositions import snapshot_binding

def scenario_findings(bundle,findings,persona="",module=""):
    if persona and persona not in bundle["results"]:raise ValueError("Unknown configuration function")
    modules={m for p,entry in bundle["results"].items() if not persona or p==persona for m in entry["modules"]}
    if module and module not in modules:raise ValueError("Unknown configuration family")
    return [f for f in findings if (not persona or f["persona"]==persona) and (not module or f["module"]==module)]


def combined_optimization(workspace,name,bundle,*,objective="minimize_propagation",limit=20,allow_additional=False,persona="",module="",alternative_limit=3):
    if type(limit) is not int or not 1<=limit<=30:raise ValueError("Invalid scenario limit")
    if type(alternative_limit) is not int or not 1<=alternative_limit<=10:raise ValueError("Invalid alternative limit")
    if type(allow_additional) is not bool:raise ValueError("Invalid propagation choice")
    findings=workspace.consolidation_snapshot(bundle)
    if persona or module:findings=scenario_findings(bundle,findings,persona,module)
    ranked=placement_optimizer(bundle,findings,objective=objective,limit=limit)
    manifest={"schema":1,"kind":"consolidation_selection","snapshot":name,
              "snapshot_binding":snapshot_binding(workspace,name,bundle),"selections":[]}
    skipped=[];accepted=[];attempts=0
    for row in ranked["rows"]:
        reason="no_qualified_alternative"
        omitted=max(0,len(row["options"])-alternative_limit)
        search_limited=bool(omitted or row.get("options_truncated"))
        for option in row["options"][:alternative_limit]:
            if option["truncated"] or option["unknown"] or option["reference_gaps"]:
                reason="unqualified_prerequisite_or_membership";continue
            if not allow_additional and option.get("additional",0):
                reason="additional_recipients_excluded";continue
            destination=("library" if option["kind"]=="library" else option["scope"]) if row["action"]=="promote_local" else None
            selection={"id":row["id"],"destination":destination}
            proposal={**manifest,"selections":[*manifest["selections"],selection]}
            attempts+=1
            result=validate_selection(workspace,proposal)
            if not result["review_export_gates_passed"] or result["possible_recipient_overlap_pairs"]:
                reason="combined_review_overlap_or_order";continue
            manifest=proposal
            accepted.append({"id":row["id"],"module":row["module"],"identity":row["identity"],"persona":row["persona"],
                             "placement":option["label"],"additional":option.get("additional",0),"additional_not_confirmed_matching":option.get("additional_not_confirmed_matching",0),"conditional_reduction":option["conditional_reduction"]})
            break
        else:skipped.append({"id":row["id"],"module":row["module"],"identity":row["identity"],"reason":reason,
                             "unexamined_ranked_alternatives":omitted,"alternative_search_limited":search_limited})
    plan=reconstruct_selection(workspace,manifest) if accepted else None
    return {"selected":accepted,"skipped":skipped,"attempts":attempts,"eligible":ranked["eligible"],
            "truncated":ranked["truncated"],"manifest":manifest if accepted else None,
            "validation":plan["validation"] if plan else None,"conditional_reduction":sum(r["conditional_reduction"] for r in accepted),
            "allow_additional":allow_additional,"proposal_limit":limit,"alternative_limit":alternative_limit,
            "excluded_with_unexamined_alternatives":sum(r["alternative_search_limited"] for r in skipped),
            "global_optimum_verified":False,"complete":False,"safe_to_apply":False}


def compare_objectives(workspace,name,bundle,*,allow_additional=False,limit=20,persona="",module="",alternative_limit=3):
    from .placement_optimizer import OBJECTIVES
    binding=snapshot_binding(workspace,name,bundle)
    scenarios={objective:combined_optimization(workspace,name,bundle,objective=objective,limit=limit,allow_additional=allow_additional,persona=persona,module=module,alternative_limit=alternative_limit) for objective in OBJECTIVES}
    if snapshot_binding(workspace,name,bundle)!=binding or any(s["manifest"] is not None and s["manifest"]["snapshot_binding"]!=binding for s in scenarios.values()):
        raise ValueError("Snapshot changed during comparison")
    return scenarios
