"""Greedy bounded scenario selection using the existing review-manifest gates."""
from .placement_optimizer import placement_optimizer
from .review_manifest import validate_selection,reconstruct_selection
from .review_dispositions import snapshot_binding

def scenario_findings(bundle,findings,persona="",module=""):
    if persona and persona not in bundle["results"]:raise ValueError("Unknown configuration function")
    modules={m for p,entry in bundle["results"].items() if not persona or p==persona for m in entry["modules"]}
    if module and module not in modules:raise ValueError("Unknown configuration family")
    return [f for f in findings if (not persona or f["persona"]==persona) and (not module or f["module"]==module)]


def combined_optimization(workspace,name,bundle,*,objective="minimize_propagation",limit=20,allow_additional=False,persona="",module="",alternative_limit=3,search_width=1,validation_budget=200):
    if type(limit) is not int or not 1<=limit<=30:raise ValueError("Invalid scenario limit")
    if type(alternative_limit) is not int or not 1<=alternative_limit<=10:raise ValueError("Invalid alternative limit")
    if type(allow_additional) is not bool:raise ValueError("Invalid propagation choice")
    if type(search_width) is not int or not 1<=search_width<=5:raise ValueError("Invalid search width")
    if type(validation_budget) is not int or not 1<=validation_budget<=500:raise ValueError("Invalid validation budget")
    binding=snapshot_binding(workspace,name,bundle)
    findings=workspace.consolidation_snapshot(bundle)
    if persona or module:findings=scenario_findings(bundle,findings,persona,module)
    ranked=placement_optimizer(bundle,findings,objective=objective,limit=limit)
    manifest={"schema":1,"kind":"consolidation_selection","snapshot":name,
              "snapshot_binding":binding,"selections":[]}
    if search_width>1:
        return bounded_scenarios(workspace,name,bundle,ranked,manifest,objective=objective,limit=limit,
            alternative_limit=alternative_limit,allow_additional=allow_additional,search_width=search_width,validation_budget=validation_budget)
    skipped=[];accepted=[];attempts=0
    for row in ranked["rows"]:
        reason="no_qualified_alternative"
        omitted=max(0,len(row["options"])-alternative_limit)
        search_limited=bool(omitted or row.get("options_truncated"))
        options=row["options"][:alternative_limit]
        for position,option in enumerate(options):
            if option["truncated"] or option["unknown"] or option["reference_gaps"]:
                reason="unqualified_prerequisite_or_membership";continue
            if not allow_additional and option.get("additional",0):
                reason="additional_recipients_excluded";continue
            destination=("library" if option["kind"]=="library" else option["scope"]) if row["action"]=="promote_local" else None
            selection={"id":row["id"],"destination":destination}
            proposal={**manifest,"selections":[*manifest["selections"],selection]}
            if attempts>=validation_budget:
                reason="validation_budget_exhausted";search_limited=True
                omitted+=len(options)-position
                break
            attempts+=1
            result=validate_selection(workspace,proposal)
            if not result["review_export_gates_passed"] or result["possible_recipient_overlap_pairs"] or result.get("uncertain_recipient_pairs",0):
                reason="combined_review_overlap_or_order";continue
            manifest=proposal
            accepted.append({"id":row["id"],"module":row["module"],"identity":row["identity"],"persona":row["persona"],
                             "placement":option["label"],"additional":option.get("additional",0),"additional_not_confirmed_matching":option.get("additional_not_confirmed_matching",0),"conditional_reduction":option["conditional_reduction"]})
            break
        if not any(r["id"]==row["id"] for r in accepted):
            skipped.append({"id":row["id"],"module":row["module"],"identity":row["identity"],"reason":reason,
                             "unexamined_ranked_alternatives":omitted,"alternative_search_limited":search_limited})
    plan=reconstruct_selection(workspace,manifest) if accepted else None
    if snapshot_binding(workspace,name,bundle)!=binding:
        raise ValueError("Snapshot changed during scenario search")
    return {"selected":accepted,"skipped":skipped,"attempts":attempts,"eligible":ranked["eligible"],
            "truncated":ranked["truncated"],"manifest":manifest if accepted else None,
            "validation":plan["validation"] if plan else None,"conditional_reduction":sum(r["conditional_reduction"] for r in accepted),
            "allow_additional":allow_additional,"proposal_limit":limit,"alternative_limit":alternative_limit,
            "excluded_with_unexamined_alternatives":sum(r["alternative_search_limited"] for r in skipped),
            "search_width":1,"validation_budget":validation_budget,"validation_budget_exhausted":any(r["reason"]=="validation_budget_exhausted" for r in skipped),
            "pruned_paths":0,"global_optimum_verified":False,"complete":False,"safe_to_apply":False}


def compare_objectives(workspace,name,bundle,*,allow_additional=False,limit=20,persona="",module="",alternative_limit=3,search_width=1,validation_budget=200):
    from .placement_optimizer import OBJECTIVES
    binding=snapshot_binding(workspace,name,bundle)
    scenarios={objective:combined_optimization(workspace,name,bundle,objective=objective,limit=limit,allow_additional=allow_additional,persona=persona,module=module,alternative_limit=alternative_limit,search_width=search_width,validation_budget=validation_budget) for objective in OBJECTIVES}
    if snapshot_binding(workspace,name,bundle)!=binding or any(s["manifest"] is not None and s["manifest"]["snapshot_binding"]!=binding for s in scenarios.values()):
        raise ValueError("Snapshot changed during comparison")
    return scenarios


def objective_selection_differences(scenarios):
    """Compare exact proposal destinations, not human labels or global optimality."""
    from .placement_optimizer import OBJECTIVES
    selections = {}
    labels = {}
    for objective in OBJECTIVES:
        scenario = scenarios[objective]
        manifest = scenario.get("manifest")
        rows = manifest["selections"] if manifest is not None else []
        ids = [row["id"] for row in rows]
        if len(set(ids)) != len(ids):
            raise ValueError("Ambiguous objective selection")
        selections[objective] = {row["id"]: row["destination"] for row in rows}
        for row in scenario["selected"]:
            labels[row["id"]] = {"module":row["module"],"identity":row["identity"],"persona":row["persona"]}
    result = []
    for identity in sorted(set().union(*(set(s) for s in selections.values()))):
        cells = [{"objective":objective,"selected":identity in selections[objective],
                  "destination":selections[objective].get(identity)} for objective in OBJECTIVES]
        if all(c["selected"] for c in cells) and len({c["destination"] for c in cells})==1:
            state = "same_exact_selection"
        elif not all(c["selected"] for c in cells):
            state = "different_proposal_selection"
        else:
            state = "different_exact_destination"
        result.append({"id":identity,**labels[identity],"state":state,"objectives":cells})
    return {"rows":result,"global_optimum_verified":False,"safe_to_apply":False}


def bounded_scenarios(workspace,name,bundle,ranked,manifest,*,objective,limit,alternative_limit,allow_additional,search_width,validation_budget):
    """Keep multiple independently validated paths, including skip alternatives.

    Prefer more reviewed proposals, then the selected explicit objective.
    Retain strict bounds; a pruned path is not a rejected configuration.
    """
    attempts=0
    pruned=0
    exhausted=False
    def score(path):
        rows=path["selected"]
        additional=sum(r["additional"] for r in rows)
        reduction=sum(r["conditional_reduction"] for r in rows)
        nonlibrary=sum(r["placement_kind"]!="library" for r in rows)
        secondary=(additional,nonlibrary,-reduction) if objective=="minimize_propagation" else (
            nonlibrary,additional,-reduction) if objective=="prefer_library" else (-reduction,additional,nonlibrary)
        return (-len(rows),*secondary,tuple((r["id"],r["placement"]) for r in rows))
    paths=[{"selections":[],"selected":[],"skipped":[]}]
    for row in ranked["rows"]:
        next_paths=[]
        options=row["options"][:alternative_limit]
        omitted=max(0,len(row["options"])-alternative_limit)
        search_limited=bool(omitted or row.get("options_truncated"))
        for path in paths:
            reason="no_qualified_alternative"
            viable=False
            unexamined=omitted
            limited=search_limited
            for index,option in enumerate(options):
                if option["truncated"] or option["unknown"] or option["reference_gaps"]:
                    reason="unqualified_prerequisite_or_membership";continue
                if not allow_additional and option.get("additional",0):
                    reason="additional_recipients_excluded";continue
                if attempts>=validation_budget:
                    exhausted=True;limited=True
                    unexamined+=len(options)-index
                    reason="validation_budget_exhausted";break
                destination=("library" if option["kind"]=="library" else option["scope"]) if row["action"]=="promote_local" else None
                selection={"id":row["id"],"destination":destination}
                selections=[*path["selections"],selection]
                attempts+=1
                result=validate_selection(workspace,{**manifest,"selections":selections})
                if not result["review_export_gates_passed"] or result["possible_recipient_overlap_pairs"] or result.get("uncertain_recipient_pairs",0):
                    reason="combined_review_overlap_or_order";continue
                viable=True
                selected={"id":row["id"],"module":row["module"],"identity":row["identity"],"persona":row["persona"],
                    "placement":option["label"],"placement_kind":option["kind"],"additional":option.get("additional",0),
                    "additional_not_confirmed_matching":option.get("additional_not_confirmed_matching",0),
                    "conditional_reduction":option["conditional_reduction"]}
                next_paths.append({"selections":selections,"selected":[*path["selected"],selected],"skipped":path["skipped"]})
            skipped={"id":row["id"],"module":row["module"],"identity":row["identity"],
                     "reason":"alternative_scenario_selected" if viable else reason,
                     "unexamined_ranked_alternatives":unexamined,"alternative_search_limited":limited}
            next_paths.append({**path,"skipped":[*path["skipped"],skipped]})
        next_paths.sort(key=score)
        pruned+=max(0,len(next_paths)-search_width)
        paths=next_paths[:search_width]
    best=paths[0]
    chosen={**manifest,"selections":best["selections"]} if best["selections"] else None
    plan=reconstruct_selection(workspace,chosen) if chosen else None
    if snapshot_binding(workspace,name,bundle)!=manifest["snapshot_binding"]:
        raise ValueError("Snapshot changed during scenario search")
    return {"selected":best["selected"],"skipped":best["skipped"],"attempts":attempts,"eligible":ranked["eligible"],
        "truncated":ranked["truncated"],"manifest":chosen,"validation":plan["validation"] if plan else None,
        "conditional_reduction":sum(r["conditional_reduction"] for r in best["selected"]),
        "allow_additional":allow_additional,"proposal_limit":limit,"alternative_limit":alternative_limit,
        "excluded_with_unexamined_alternatives":sum(r["alternative_search_limited"] for r in best["skipped"]),
        "search_width":search_width,"validation_budget":validation_budget,"validation_budget_exhausted":exhausted,
        "pruned_paths":pruned,"global_optimum_verified":False,"complete":False,"safe_to_apply":False}
