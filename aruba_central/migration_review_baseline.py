"""Private, read-only baseline for phased migration and restoration review.

This is evidence from the original captured snapshot, not an executable plan,
approval, live rollback journal or prediction of resultant configuration.
"""
from collections import Counter
from .central_tool import canonical, CONFIG_MODULES
from .remediation_review import captured_observation, scoped_view
from .standard_evidence import collection_count_qualified
from .scope_evidence import assignment_identity
from .migration_review_sequence import review_order


def migration_baseline(bundle, plan):
    by_id, order=review_order(plan)
    rows=[]
    assignments=(bundle.get("library") or {}).get("assignments") or {}
    from .live_plan_evidence import assignment_collection_state
    assignment_state=assignment_collection_state(assignments)
    for fid in order:
        p=by_id[fid]
        persona,module,identity=(p[k] for k in ("persona","module","identity"))
        if module not in CONFIG_MODULES or persona not in bundle["results"]:
            raise ValueError("Unsupported captured review family")
        scopes=bundle["results"][persona]["scopes"]
        contexts={}
        def add(function,sid,side,purpose):
            key=function,str(sid),side
            contexts.setdefault(key,set()).add(purpose)
        for source in p["sources"]:
            add(persona,source["scope"],"local","original_source")
            add(persona,source["scope"],"effective","original_source")
        destination=p.get("selected_destination") or {}
        if destination.get("kind")=="library":
            add("Library","","library","destination")
        elif destination.get("scope") is not None:
            add(persona,destination["scope"],"local","destination")
            add(persona,destination["scope"],"effective","destination")
        for role,records in (("known_recipient",p["recipient_evidence"].get("known",[])),
                             ("uncertain_recipient",p["recipient_evidence"].get("unknown",[])),
                             ("additional_recipient",destination.get("additional_devices",[])),
                             ("uncertain_recipient",destination.get("unknown_membership",[]))):
            for record in records:
                add(persona,record["scope"],"effective",role)
        evidence=[]
        for (function,sid,side),purposes in sorted(contexts.items()):
            if function=="Library":
                view=(bundle.get("library") or {}).get("modules",{}).get(module,{})
                observed=captured_observation(bundle,function,module,sid,side,identity)
            elif sum(str(s["id"])==sid for s in scopes)==1:
                view=scoped_view(bundle,function,module,sid,side)
                observed=captured_observation(bundle,function,module,sid,side,identity)
            else:
                view={}
                observed={"state":"scope_identity_unverified"}
            evidence.append({"persona":function,"scope":sid,"view":side,"purposes":sorted(purposes),
                             "observation":observed,"count_confirmed":collection_count_qualified(view),
                             "restoration_goal":"compare_original_literal_observation",
                             "rollback_qualified":False})
        matched=[]
        invalid=0
        for record in assignments.get("rows",[]):
            key=assignment_identity(record)
            if key is None:
                invalid+=1
                continue
            if key[2:]==(module,identity):
                matched.append(record)
        counts=Counter(r["observation"]["state"] for r in evidence)
        variants={}
        for record in matched:
            variants.setdefault(assignment_identity(record),set()).add(canonical(record))
        conflicts=sum(len(bodies)>1 for bodies in variants.values())
        expected_goals=[
            "verify_destination_definition_and_assignments_before_source_review",
            "verify_preserved_effective_and_operational_state_for_every_affected_device",
            "verify_original_sources_before_removing_prepared_destination_during_recovery",
            "verify_original_assignments_and_compare_collateral_after_recovery",
        ]
        rows.append({"proposal":fid,"module":module,"identity":identity,"persona":persona,
                     "action":p["action"],"captured_contexts":evidence,"states":dict(counts),
                     "assignment_collection_state":assignment_state,"observed_assignment_rows":matched,
                     "conflicting_assignment_identities":conflicts,"invalid_assignment_records":invalid,
                     "verification_goals":expected_goals,"live_evidence_required":True,
                     "executable_operations_generated":False,"rollback_qualified":False})
    return {"schema":1,"kind":"private_migration_review_baseline",
            "selection_manifest":plan["selection_manifest"],"rows":rows,
            "execution_authorized":False,"rollback_qualified":False,
            "complete":False,"safe_to_apply":False}
