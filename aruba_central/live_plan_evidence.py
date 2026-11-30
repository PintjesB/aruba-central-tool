"""Read-only live migration evidence across supported collection adapters.

No write payloads or deployment authorization. Exact collection bodies and
counts are compared independently from device identity and scope membership.
"""
import argparse,getpass,json,os
from collections import Counter
from pathlib import Path
from .central_tool import (Central,APIError,CONFIG_MODULES,inventory,discover_scopes,health_serial,
    device_identity,read_module_view,recover_local_view,profile_body,canonical,write_private,
    profile_inventory_view)
from .standard_evidence import collection_count_qualified,conflicting_profiles
from .consolidation import scope_memberships
from .targeted_device_review import ReadBudget
from .vlan_membership import target_matches
from .review_manifest import reconstruct_selection
from .review_dispositions import snapshot_binding

class PreflightBlocked(ValueError):
    """Fixed reason and request evidence, never raw selector or response data."""
    def __init__(self, reason, reader=None, *, selection_counts=None):
        super().__init__(reason)
        self.reason=reason
        self.get_attempts=reader.attempted if reader is not None else 0
        self.budget_exhausted=reader.exhausted if reader is not None else False
        self.selection_counts=selection_counts


def scope_signature(scopes):
    ids=[str(s["id"]) for s in scopes]
    if len(ids)!=len(set(ids)):raise ValueError("Duplicate scope")
    serials=[health_serial(s.get("metadata")) for s in scopes if s["kind"]=="device"]
    if not serials or not all(serials) or len(serials)!=len(set(serials)):
        raise ValueError("Unqualified device identities")
    return {"scopes":sorted((str(s["id"]),s["kind"],health_serial(s.get("metadata")) if s["kind"]=="device" else None) for s in scopes),
            "membership":scope_memberships(scopes),
            "literal_scope_metadata": [
                (str(s["id"]), {k: (s.get("metadata") or {})[k] for k in
                    ("id","siteId","deviceGroupId","collectionId","deviceFunction","model","firmwareVersion","isProvisioned","deployment")
                    if k in (s.get("metadata") or {})})
                for s in sorted(scopes,key=lambda s:str(s["id"]))]}

def normalized_view(view):
    if not collection_count_qualified(view):
        return {"qualified":False,"status":view.get("status","not_collected")}
    profiles=view.get("profiles")
    if not isinstance(profiles,dict) or any(not isinstance(k,str) or not k or not isinstance(v,dict)
                                          for k,v in profiles.items()):
        return {"qualified":False,"status":"schema_unresolved"}
    return {"qualified":True,"profiles":{k:profile_body(v) for k,v in view["profiles"].items()},
            "sources":{k:{a:v["@"][a] for a in ("aruba-annotation:object_type","aruba-annotation:inherited","aruba-annotation:scope_id","aruba-annotation:device_function","aruba-annotation:is_default") if a in v["@"]} for k,v in view["profiles"].items() if isinstance(v.get("@"),dict)}}

def selected_families(plan):
    selected=set()
    for proposal in plan["recommendations"]:
        selected.add((proposal["persona"],proposal["module"]))
        for ref in proposal["destination_prerequisites"]["references"]:
            module=ref.get("target_module")
            if module in CONFIG_MODULES:
                selected.add((proposal["persona"],module))
        # Include observed downstream dependencies without inferring unsupported families.
        for row in proposal["destination_prerequisites"].get("transitive_prerequisites",{}).get("rows",[]):
            module=row.get("target_module")
            if module in CONFIG_MODULES:selected.add((proposal["persona"],module))
        # A captured consumer can change when its referenced profile moves.
        # Include its own device function, not just the selected source function.
        dependency=proposal.get("dependency_review",{})
        # Other-function consumers matter particularly for Library changes;
        # they are observations, not proof that the same definition is used.
        for ref in dependency.get("consumers",[])+dependency.get("other_function_consumers",[]):
            if not target_matches(ref,proposal["module"],proposal.get("identity")):
                continue
            if ref.get("source_view") not in ("effective","library"):
                continue
            module=ref.get("source_module")
            persona=ref.get("persona")
            if persona=="Library":persona=proposal["persona"]
            if module in CONFIG_MODULES and persona in CONFIG_MODULES[module][1]:
                selected.add((persona,module))
    return sorted(selected)

def collection_state(view):
    """Fixed evidence categories, never arbitrary response or error text."""
    if collection_count_qualified(view):return "count_qualified" if normalized_view(view)["qualified"] else "schema_unresolved"
    status=view.get("status","not_collected")
    if status=="list_parsed":
        return "pagination_unqualified" if view.get("pagination_status") not in (None,"complete","pagination_exhausted") else "count_unconfirmed"
    return status if status in ("not_collected","empty_object","count_mismatch","schema_unresolved",
        "identity_unresolved","permission_denied","request_rejected","read_failed") else "other"

def assignment_collection_state(view):
    status=view.get("status","not_collected")
    if status!="response_received":
        return status if status in ("not_collected","empty_response","partial_response","count_mismatch",
            "schema_unresolved","request_rejected","read_failed") else "other"
    if view.get("collection_count_verified") is not True:return "count_unconfirmed"
    if view.get("pagination_status") not in (None,"complete","pagination_exhausted"):return "pagination_unqualified"
    if view.get("additional_assignments",0)!=0:return "merged_scope_observations"
    records=view.get("rows")
    if not isinstance(records,list):return "schema_unresolved"
    if any(not isinstance(row,dict) or not isinstance(row.get("profile-type"),str)
           or not row["profile-type"] for row in records):return "schema_unresolved"
    return "count_qualified"

def positive_profile_comparison(old,new):
    """Compare shared positive profile identities without requiring complete lists.

    This deliberately does not count unmatched identities as additions/removals.
    Collection equality still requires both sides to be count-qualified.
    """
    if any(v.get("status")!="list_parsed" or not isinstance(v.get("profiles"),dict)
           for v in (old,new)):
        return {"shared_identities":0,"equal_observations":0,"different_observations":0,
                "invalid_observations":0,"baseline_only_observations":0,"fresh_only_observations":0}
    a,b=old["profiles"],new["profiles"]
    counts={"shared_identities":len(a.keys()&b.keys()),"equal_observations":0,
            "different_observations":0,"invalid_observations":0,
            "baseline_only_observations":len(a.keys()-b.keys()),
            "fresh_only_observations":len(b.keys()-a.keys())}
    def observed(body):
        annotations=body.get("@")
        return {"body":profile_body(body),"source":{k:annotations[k] for k in (
            "aruba-annotation:object_type","aruba-annotation:inherited","aruba-annotation:scope_id",
            "aruba-annotation:device_function","aruba-annotation:is_default") if k in annotations}
            if isinstance(annotations,dict) else {}}
    for identity in a.keys()&b.keys():
        if not isinstance(a[identity],dict) or not isinstance(b[identity],dict):
            counts["invalid_observations"]+=1
            continue
        state="equal_observations" if canonical(observed(a[identity]))==canonical(observed(b[identity])) else "different_observations"
        counts[state]+=1
    return counts

def collection_gap_reason(old,new):
    """Distinguish persistent response limitations from one-sided gaps."""
    a,b=collection_state(old),collection_state(new)
    if a==b=="count_qualified":return "none"
    if a==b=="empty_object":return "both_empty_uncounted"
    if a==b=="count_unconfirmed":return "both_counts_unconfirmed"
    if a=="count_qualified":return "fresh_only_unqualified"
    if b=="count_qualified":return "baseline_only_unqualified"
    if a==b:return "same_unqualified_category"
    return "different_unqualified_categories"

def compare_read(old,new):
    a,b=normalized_view(old),normalized_view(new)
    if not a["qualified"] or not b["qualified"]:return "collection_unqualified"
    return "observed_unchanged" if canonical(a)==canonical(b) else "observed_drift"

ASSIGNMENT_POSITIVE_COUNTS=("shared_identities","equal_bodies","different_bodies","conflicting_baseline_identities",
    "conflicting_fresh_identities","baseline_only_observations","fresh_only_observations","invalid_baseline_records","invalid_fresh_records")

def positive_assignment_comparison(baseline,fresh,families):
    """Compare exact positive assignment identities independent of collection counts."""
    from .scope_evidence import assignment_identity
    def index(view):
        rows={}
        invalid=0
        for row in view.get("rows",[]):
            key=assignment_identity(row)
            if key is None:
                invalid+=1
                continue
            if (key[1],key[2]) in families:
                rows.setdefault(key,set()).add(canonical(row))
        return rows,invalid
    old,invalid_old=index(baseline)
    new,invalid_new=index(fresh)
    shared=old.keys()&new.keys()
    comparable={key for key in shared if len(old[key])==len(new[key])==1}
    return {"shared_identities":len(shared),
            "equal_bodies":sum(old[key]==new[key] for key in comparable),
            "different_bodies":sum(old[key]!=new[key] for key in comparable),
            "conflicting_baseline_identities":sum(len(v)>1 for v in old.values()),
            "conflicting_fresh_identities":sum(len(v)>1 for v in new.values()),
            "baseline_only_observations":len(old.keys()-new.keys()),
            "fresh_only_observations":len(new.keys()-old.keys()),
            "invalid_baseline_records":invalid_old,"invalid_fresh_records":invalid_new,
            "absence_verified":False,"complete":False}

def bounded_keyed_assignment_evidence(reader,baseline,plan,limit):
    """Read only previously observed exact assignment identities.

    Positive keyed evidence cannot establish assignment collection completeness.
    Prefer the exact selected profile and device function; do not guess an
    assignment for a new destination or probe unobserved identities.
    """
    from .scope_evidence import assignment_identity,assignment_selector_rejection,keyed_assignment_capture
    if type(limit) is not int or not 0<=limit<=20:raise ValueError("Invalid keyed assignment limit")
    if not limit:return {"status":"not_requested","eligible":0,"attempted":0,"outcomes":{}}
    targets={(p["persona"],p["module"],p["identity"]) for p in plan["recommendations"]}
    candidates={}
    for row in baseline.get("rows",[]):
        if assignment_selector_rejection(row):continue
        identity=assignment_identity(row)
        if (identity[1],identity[2],identity[3]) not in targets:continue
        candidates.setdefault(identity,[]).append(row)
    unique=[rows[0] for key,rows in sorted(candidates.items()) if len({canonical(r) for r in rows})==1]
    selected=unique[:max(0,min(limit,reader.limit-reader.attempted))]
    if not selected:
        return {"status":"no_eligible_observed_assignment" if not unique else "budget_exhausted",
                "eligible":len(unique),"attempted":0,"conflicting_baseline_identities":len(candidates)-len(unique),"outcomes":{}}
    before=reader.attempted
    capture=keyed_assignment_capture(reader,{"rows":selected},workers=1)
    outcomes=Counter()
    for record in capture["records"]:
        state=record.get("status")
        if state=="identity_observed":
            state=("body_equal" if record.get("body_matches_inventory") is True else
                   "body_different" if record.get("body_matches_inventory") is False else "identity_only")
        elif state not in ("scope_only_observed","identity_unresolved","count_mismatch",
                           "schema_unresolved","request_rejected","read_failed","empty_response"):
            state="other_unqualified"
        outcomes[state]+=1
    return {"status":"observed","eligible":len(unique),"attempted":reader.attempted-before,
            "conflicting_baseline_identities":len(candidates)-len(unique),"outcomes":dict(outcomes)}

def bounded_keyed_profile_evidence(reader,bundle,plan,limit):
    """Read exact captured proposal source profiles using documented keyed GETs.

    Keep body equality independent from collection coverage and source authority.
    """
    from .central_tool import keyed_profile_contracts,keyed_profile_read
    if type(limit) is not int or not 0<=limit<=20:raise ValueError("Invalid keyed profile limit")
    if not limit:return {"status":"not_requested","eligible":0,"attempted":0,"outcomes":{}}
    contracts=keyed_profile_contracts(include_raw=True)
    tasks={}
    for p in plan["recommendations"]:
        persona,module,identity=p["persona"],p["module"],p["identity"]
        if module not in contracts or module not in CONFIG_MODULES or contracts[module]!=CONFIG_MODULES[module][0]:continue
        entry=bundle["results"][persona]
        rows=entry["modules"].get(module,{}).get("scope_results",[])
        for source in p["sources"]:
            sid=str(source["scope"])
            if not sid.isascii() or not sid.isdigit():continue
            matches=[r for r in rows if str(r["scope"])==sid]
            if len(matches)!=1:continue
            for side in ("local","effective"):
                view=matches[0].get(side+"_view",{})
                body=view.get("profiles",{}).get(identity) if view.get("status")=="list_parsed" else None
                if not isinstance(body,dict) or conflicting_profiles(bundle,persona,module,sid,view,{identity},side=side):continue
                params={"view-type":"LOCAL","scope-id":sid,"device-function":persona,
                        "effective":"true" if side=="effective" else "false","detailed":"true"}
                if side=="local":params["object-type"]="LOCAL"
                tasks[(persona,module,identity,sid,side)]=(contracts[module],params,body)
    selected=sorted(tasks)[:max(0,min(limit,reader.limit-reader.attempted))]
    outcomes=Counter()
    before=reader.attempted
    for persona,module,identity,sid,side in selected:
        key,params,body=tasks[(persona,module,identity,sid,side)]
        read=keyed_profile_read(reader,module,key,identity,params,body)
        state=read.get("status")
        if state=="identity_observed":
            state="body_equal" if isinstance(read.get("profile"),dict) and canonical(profile_body(body))==canonical(read["profile"]) else "body_different"
        elif state not in ("invalid_selector","request_rejected","read_failed","identity_unresolved","schema_unresolved","count_mismatch"):
            state="other_unqualified"
        outcomes[state]+=1
    return {"status":"observed" if selected else "no_eligible_observed_profile" if not tasks else "budget_exhausted",
            "eligible":len(tasks),"attempted":reader.attempted-before,"outcomes":dict(outcomes)}

def live_preflight(client,bundle,plan,*,budget=500,inventory_reader=inventory,scope_reader=discover_scopes,view_reader=read_module_view,assignment_reader=profile_inventory_view,keyed_assignment_limit=0,keyed_profile_limit=0):
    if type(budget) is not int or not 20<=budget<=2000 or client.base!=bundle["region"]:
        raise PreflightBlocked("invalid_budget_or_region")
    if bundle.get("collection_checkpoint",{}).get("mixed_capture_times"):raise PreflightBlocked("mixed_capture_baseline")
    reader=ReadBudget(client,budget)
    families=selected_families(plan)
    if not families or len(families)>30:raise PreflightBlocked("selection_unbounded",reader)
    devices=inventory_reader(reader)
    if any(device_identity(d)["persona"]=="UNKNOWN" for d in devices):
        raise PreflightBlocked("unknown_inventory_function",reader)
    scopes={}
    for persona in sorted({p for p,_ in families}):
        old=bundle["results"][persona]["scopes"]
        fresh,_=scope_reader(reader,persona,devices)
        try:
            old_signature,new_signature=scope_signature(old),scope_signature(fresh)
        except (ValueError,KeyError,TypeError):
            raise PreflightBlocked("scope_identity_unqualified",reader) from None
        if canonical(old_signature)!=canonical(new_signature):
            raise PreflightBlocked("scope_membership_or_identity_changed",reader)
        scopes[persona]=fresh
    observations=[]
    for persona,module in families:
        if module not in CONFIG_MODULES or persona not in CONFIG_MODULES[module][1]:
            observations.append({"persona":persona,"module":module,"status":"adapter_unqualified"})
            continue
        identity=CONFIG_MODULES[module][0]
        old=bundle["results"][persona]["modules"].get(module,{}).get("scope_results",[])
        for scope in scopes[persona]:
            if CONFIG_MODULES[module][2] and scope["kind"]!="device":
                continue
            sid=str(scope["id"])
            if not sid.isascii() or not sid.isdigit():raise PreflightBlocked("scope_selector_unqualified",reader)
            previous=[r for r in old if str(r["scope"])==sid]
            baseline=previous[0] if len(previous)==1 else {}
            params={"view-type":"LOCAL","scope-id":sid,"device-function":persona}
            if reader.exhausted:
                observations.append({"persona":persona,"module":module,"scope":sid,"status":"budget_exhausted"})
                continue
            effective=view_reader(reader,module,identity,{**params,"effective":"true","detailed":"true"})
            local=view_reader(reader,module,identity,{**params,"object-type":"LOCAL","effective":"false","detailed":"false"})
            local=recover_local_view(reader,module,identity,params,local,effective)
            for side,new in (("local",local),("effective",effective)):
                saved=baseline.get(side+"_view",{})
                state=compare_read(saved,new)
                if conflicting_profiles(bundle,persona,module,sid,saved,side=side):state="baseline_individual_conflict"
                observations.append({"persona":persona,"scope":sid,"module":module,"side":side,
                    "status":state,"fresh":normalized_view(new),
                    "baseline_collection_state":collection_state(saved),"fresh_collection_state":collection_state(new),
                    "positive_profile_comparison":positive_profile_comparison(saved,new),
                    "collection_gap_reason":collection_gap_reason(saved,new)})
    for module in sorted({m for _,m in families if m in CONFIG_MODULES and not CONFIG_MODULES[m][2]}):
        if reader.exhausted:
            observations.append({"persona":"Library","module":module,"status":"budget_exhausted"})
            continue
        fresh=view_reader(reader,module,CONFIG_MODULES[module][0],{"view-type":"LIBRARY","detailed":"false"})
        old=bundle.get("library",{}).get("modules",{}).get(module,{})
        state=compare_read(old,fresh)
        if conflicting_profiles(bundle,"Library",module,"",old,side="library"):state="baseline_individual_conflict"
        observations.append({"persona":"Library","module":module,"side":"library","status":state,"fresh":normalized_view(fresh),
            "baseline_collection_state":collection_state(old),"fresh_collection_state":collection_state(fresh),
            "positive_profile_comparison":positive_profile_comparison(old,fresh),
            "collection_gap_reason":collection_gap_reason(old,fresh)})
    assignments=assignment_reader(reader,"config-assignments","config-assignment") if not reader.exhausted else {}
    old=bundle.get("library",{}).get("assignments",{})
    modules={m for _,m in families}
    def rows(view):
        return sorted(canonical(r) for r in view.get("rows",[]) if isinstance(r,dict) and r.get("profile-type") in modules)
    assignment_states={"baseline":assignment_collection_state(old),"fresh":assignment_collection_state(assignments)}
    assignment_state=("collection_unqualified" if any(s!="count_qualified" for s in assignment_states.values())
                      else "observed_unchanged" if rows(old)==rows(assignments) else "observed_drift")
    positive_assignments=positive_assignment_comparison(old,assignments,set(families))
    keyed=bounded_keyed_assignment_evidence(reader,old,plan,keyed_assignment_limit)
    keyed_profiles=bounded_keyed_profile_evidence(reader,bundle,plan,keyed_profile_limit)
    counts=dict(Counter(r["status"] for r in observations))
    unchanged=bool(observations) and set(counts)=={"observed_unchanged"} and assignment_state=="observed_unchanged" and not reader.exhausted
    # An exact keyed contradiction cannot coexist with a successful unchanged
    # preflight even when both collection comparisons are count-qualified.
    if (keyed["outcomes"].get("body_different",0) or keyed_profiles["outcomes"].get("body_different",0)
        or any(positive_assignments[k] for k in ("different_bodies","conflicting_baseline_identities",
            "conflicting_fresh_identities","invalid_baseline_records","invalid_fresh_records"))):
        unchanged=False
    return {"schema":1,"kind":"private_live_plan_evidence","selection_manifest":plan["selection_manifest"],
            "status":"selected_collections_unchanged" if unchanged else "review_required",
            "observations":observations,"counts":counts,"assignment_state":assignment_state,
            "assignment_collection_states":assignment_states,
            "positive_assignment_comparison":positive_assignments,
            "keyed_assignment_evidence":keyed,
            "keyed_profile_evidence":keyed_profiles,
            "fresh_assignments":rows(assignments),"fresh_assignment_qualified":assignment_states["fresh"]=="count_qualified","scope_signatures":{p:scope_signature(s) for p,s in scopes.items()},
            "get_attempts":reader.attempted,"budget_exhausted":reader.exhausted,
            "complete_dependency_graph":False,"same_tenant_authoritative":False,"central_mutations":0,"safe_to_apply":False}

def postchange_review(bundle,plan,evidence):
    """Reuse captured verification with only newly collected, qualified views.

    Never fill gaps with old profile bodies or label the result a full capture.
    The caller obtained fresh scope continuity in live_preflight.
    """
    from copy import deepcopy
    from .remediation_review import _verify_override_candidate
    from .promotion_verification import _verify_promotion_candidate
    from .plan_verification import combined_collateral_review
    from .destination_review import DestinationEvidence,destination_prerequisite_review,destination_changes
    if evidence["selection_manifest"]!=plan["selection_manifest"]:raise ValueError("Selection mismatch")
    after={"results":{},"library":{"modules":{},"assignments":{
        "status":"response_received" if evidence["fresh_assignment_qualified"] else "unqualified",
        "collection_count_verified":evidence["fresh_assignment_qualified"],
        "rows":[json.loads(r) for r in evidence["fresh_assignments"]]}}}
    for persona,signature in evidence["scope_signatures"].items():
        if canonical(signature)!=canonical(scope_signature(bundle["results"][persona]["scopes"])):
            raise ValueError("Scope continuity changed")
        after["results"][persona]={"scopes":deepcopy(bundle["results"][persona]["scopes"]),"modules":{}}
    entries={}
    seen=set()
    for row in evidence["observations"]:
        if "fresh" not in row:continue
        persona,module,side=row["persona"],row["module"],row["side"]
        sid=row.get("scope","")
        key=(persona,module,sid,side)
        if key in seen:
            raise ValueError("Duplicate fresh collection observation")
        seen.add(key)
        if persona=="Library":
            if side!="library" or sid:
                raise ValueError("Invalid Library observation")
        elif (persona not in after["results"] or side not in ("local","effective")
              or sum(str(s["id"])==sid for s in after["results"][persona]["scopes"])!=1):
            raise ValueError("Unbound fresh scope observation")
        if module not in CONFIG_MODULES:
            raise ValueError("Unknown fresh configuration family")
        fresh=row["fresh"]
        view={"status":"not_collected","profiles":{},"count_confirmed":False}
        if fresh["qualified"] is True:
            if (not isinstance(fresh.get("profiles"),dict) or not isinstance(fresh.get("sources"),dict)
                    or any(not isinstance(body,dict) for body in fresh["profiles"].values())
                    or not set(fresh["sources"]) <= set(fresh["profiles"])
                    or any(not isinstance(ann,dict) for ann in fresh["sources"].values())):
                raise ValueError("Invalid qualified fresh collection")
            view={"status":"list_parsed","count_confirmed":True,"profiles":{
                identity:{**body,**({"@":fresh["sources"][identity]} if identity in fresh["sources"] else {})}
                for identity,body in fresh["profiles"].items()}}
        if persona=="Library":
            after["library"]["modules"][module]=view
        else:
            key=(persona,module,row["scope"])
            entry=entries.setdefault(key,{"scope":row["scope"]})
            entry[side+"_view"]=view
    for (persona,module,_),entry in entries.items():
        after["results"][persona]["modules"].setdefault(module,{"scope_results":[]})["scope_results"].append(entry)
    checks={"same_tenant_verified":False,"fresh_scope_signature_matched":True}
    reports=[]
    index=DestinationEvidence(after)
    for proposal in plan["recommendations"]:
        action=proposal["action"]
        candidate={k:v for k,v in proposal.items() if k not in ("selected_destination","recipient_evidence","dependency_review","destination_prerequisites")}
        if action=="remove_override":
            if any(s["kind"]!="device" for s in proposal["sources"]):raise ValueError("Unsupported override scope")
            result=_verify_override_candidate(bundle,after,candidate,checks)
        elif action in ("promote_local","reuse_library"):
            destination=proposal["selected_destination"]
            result=_verify_promotion_candidate(bundle,after,candidate,"library" if destination["kind"]=="library" else destination["scope"],checks)
        else:raise ValueError("Unsupported verification action")
        current=destination_prerequisite_review(after,proposal,proposal["selected_destination"],proposal["recipient_evidence"],index=index)
        reports.append({"id":proposal["id"],"action":action,"report":result,
            "prerequisite_changes":destination_changes(proposal["destination_prerequisites"],current)})
    collateral=combined_collateral_review(bundle,after,reports)
    from .remediation_collateral import collateral_review
    primary={r["module"] for r in collateral}
    for module in sorted({r["module"] for r in evidence["observations"] if r.get("side")=="effective"}-primary):
        collateral.append({"proposal_count":0,**collateral_review(bundle,after,module,{})})
    return {"reports":reports,"combined_collateral":collateral,
            "coverage":"selected_collection_families_only","individual_live_reads_verified":False,
            "fresh_assignments_count_qualified":evidence["fresh_assignment_qualified"],
            "budget_exhausted":evidence["budget_exhausted"],"complete":False,"safe_to_apply":False}

def anonymous_preflight(report):
    """Fixed migration evidence categories; no selection or profile identities."""
    states=("observed_unchanged","observed_drift","collection_unqualified","baseline_individual_conflict","adapter_unqualified","budget_exhausted")
    counts=report.get("counts",{})
    rows=report.get("observations",[])
    allowed=("count_qualified","count_unconfirmed","pagination_unqualified","not_collected","empty_object",
             "empty_response","partial_response","count_mismatch","schema_unresolved","identity_unresolved",
             "permission_denied","request_rejected","read_failed","merged_scope_observations","other")
    def safe_state(value):return value if value in allowed else "other"
    coverage={}
    for side in ("local","effective","library"):
        observed=[r for r in rows if r.get("side")==side]
        if observed:
            coverage[side]={"baseline":dict(Counter(safe_state(r.get("baseline_collection_state")) for r in observed)),
                            "fresh":dict(Counter(safe_state(r.get("fresh_collection_state")) for r in observed))}
    positive_keys=("shared_identities","equal_observations","different_observations","invalid_observations",
                   "baseline_only_observations","fresh_only_observations")
    positive={}
    for side in ("local","effective","library"):
        observed=[r["positive_profile_comparison"] for r in rows if r.get("side")==side
                  and r.get("status")=="collection_unqualified" and isinstance(r.get("positive_profile_comparison"),dict)]
        if observed:
            positive[side]={k:sum(v[k] for v in observed if type(v.get(k)) is int and v[k]>=0)
                            for k in positive_keys}
    gap_keys=("both_empty_uncounted","both_counts_unconfirmed","fresh_only_unqualified",
              "baseline_only_unqualified","same_unqualified_category","different_unqualified_categories")
    gaps=Counter()
    for row in rows:
        if row.get("status")=="collection_unqualified":
            reason=row.get("collection_gap_reason")
            gaps[reason if reason in gap_keys else "other"]+=1
    assignment_states=report.get("assignment_collection_states",{})
    keyed=report.get("keyed_assignment_evidence",{})
    profile=report.get("keyed_profile_evidence",{})
    profile_status=profile.get("status")
    profile_safe={"status":profile_status if profile_status in ("not_requested","observed","no_eligible_observed_profile","budget_exhausted") else "unqualified",
                  **{k:profile[k] for k in ("eligible","attempted") if type(profile.get(k)) is int and profile[k]>=0},
                  "outcomes":{k:v for k,v in profile.get("outcomes",{}).items() if k in ("body_equal","body_different","invalid_selector","request_rejected","read_failed","identity_unresolved","schema_unresolved","count_mismatch","other_unqualified") and type(v) is int and v>=0}}
    keyed_status=keyed.get("status")
    keyed_safe={"status":keyed_status if keyed_status in ("not_requested","no_eligible_observed_assignment","budget_exhausted","observed") else "unqualified",
                **{k:keyed[k] for k in ("eligible","attempted","conflicting_baseline_identities") if type(keyed.get(k)) is int and keyed[k]>=0},
                "outcomes":{k:v for k,v in keyed.get("outcomes",{}).items() if k in ("body_equal","body_different","identity_only",
                    "scope_only_observed","identity_unresolved","count_mismatch","schema_unresolved","request_rejected","read_failed",
                    "empty_response","other_unqualified") and type(v) is int and v>=0}}
    return {"schema":1,"kind":"anonymous_live_migration_acceptance","central_mutations":0,
            "production_qualified":False,"status":report["status"] if report["status"] in ("selected_collections_unchanged","review_required") else "unqualified",
            "counts":{k:counts.get(k,0) for k in states},
            "collection_coverage":coverage,
            "keyed_assignment_evidence":keyed_safe,
            "keyed_profile_evidence":profile_safe,
            "collection_gap_reasons":dict(gaps),
            "partial_collection_positive_observations":positive,
            "positive_assignment_comparison":{k:report.get("positive_assignment_comparison",{})[k]
                for k in ASSIGNMENT_POSITIVE_COUNTS if type(report.get("positive_assignment_comparison",{}).get(k)) is int
                and report["positive_assignment_comparison"][k]>=0},
            "assignment_collection_states":{k:safe_state(assignment_states[k]) for k in ("baseline","fresh") if k in assignment_states},
            "configuration_families":len({r["module"] for r in rows}),
            "scope_pairs":len({(r["persona"],r["scope"]) for r in rows if "scope" in r}),
            "assignment_state":report["assignment_state"] if report["assignment_state"] in ("observed_unchanged","observed_drift","collection_unqualified") else "unqualified",
            "get_attempts":report["get_attempts"],"budget_exhausted":report["budget_exhausted"],
            "complete_dependency_graph":False,"safe_to_apply":False}


def anonymous_blocked(stage, exc):
    """Return useful failure diagnostics without exporting exception messages."""
    stages=("selection_load","workspace_open","selection_reconstruction","snapshot_binding",
            "central_connection","live_preflight","snapshot_revalidation","automatic_selection","operator_selection")
    reasons=("invalid_budget_or_region","mixed_capture_baseline","selection_unbounded",
             "unknown_inventory_function","scope_identity_unqualified",
             "scope_membership_or_identity_changed","scope_selector_unqualified",
             "no_supported_saved_candidate","automatic_selection_unqualified","operator_selection_cancelled")
    reason=exc.reason if isinstance(exc,PreflightBlocked) and exc.reason in reasons else "unqualified"
    http_status=exc.status if isinstance(exc,APIError) and type(exc.status) is int and 100<=exc.status<=599 else None
    output={"schema":1,"kind":"anonymous_live_migration_acceptance","status":"blocked",
            "stage":stage if stage in stages else "unqualified","reason":reason,
            "http_status":http_status,"get_attempts":exc.get_attempts if isinstance(exc,PreflightBlocked) else None,
            "budget_exhausted":exc.budget_exhausted if isinstance(exc,PreflightBlocked) else None,
            "central_mutations":0,"production_qualified":False,"complete_dependency_graph":False,"safe_to_apply":False}
    if isinstance(exc,PreflightBlocked) and isinstance(exc.selection_counts,dict):
        output["selection_counts"]={k:v for k,v in exc.selection_counts.items()
            if k in ("review_candidates","reconstruction_blocked","uncertain_recipients","unsupported_family",
                     "unsupported_action","blocked_destination","unbounded_families","eligible_candidates","preview_blocked",
                     "action_default_review","action_conflict","action_create_library","action_unassigned_library","action_other")
            and type(v) is int and v>=0}
    return output


def automatic_vlan_preflight_selection(directory,snapshot=None,*,any_family=False,choose=None):
    """Select one exportable, bounded configuration review proposal.

    Default to VLAN; optionally consider other supported families.

    Read-only preflight does not require writable VLAN bodies or restricted
    lab-planner mappings. Preserve independent manifest validation and exact
    recipient coverage; never generate a lab plan or authorize writes.
    """
    from .config_app import Workspace,audit_files
    workspace=Workspace(directory)
    files=audit_files(directory)
    if not files:raise PreflightBlocked("no_supported_saved_candidate")
    name=snapshot or files[0].name
    bundle=workspace.reviewed_snapshot(name)
    binding=snapshot_binding(workspace,name,bundle)
    counts=Counter()
    options=[]
    for proposal in workspace.consolidation_snapshot(bundle):
        module=proposal.get("module")
        if not any_family and module!="layer2-vlan":
            continue
        counts["review_candidates"]+=1
        persona=proposal.get("persona")
        if module not in CONFIG_MODULES or persona not in CONFIG_MODULES[module][1]:
            counts["unsupported_family"]+=1
            continue
        action=proposal.get("action")
        if action in ("remove_override","reuse_library"):
            destinations=[None]
        elif action=="promote_local":
            destinations=[p["scope"] for p in proposal.get("placement_options",[])
                if p.get("membership_status")=="exact_observed_recipient_set"
                and not p.get("unknown_membership") and not p.get("additional_devices")
                and isinstance(p.get("scope"),str)]
            destinations.append("library")
        else:
            counts["unsupported_action"]+=1
            counts["action_"+(action if action in ("default_review","conflict","create_library","unassigned_library") else "other")]+=1
            continue
        if proposal.get("preview_selectable") is not True:
            counts["preview_blocked"]+=1
            continue
        blocked={p["destination"] for p in proposal.get("blocked_destinations",[])}
        for target in dict.fromkeys(destinations):
            if target in blocked or (action=="reuse_library" and "library" in blocked):
                counts["blocked_destination"]+=1
                continue
            options.append((action!="remove_override",action=="promote_local",proposal["id"],target))
    eligible=[]
    ordered=sorted(options,key=lambda p:(p[0],p[1],p[2],p[3] or ""))
    for _,__,identity,target in (ordered[:100] if choose is not None else ordered):
        manifest={"schema":1,"kind":"consolidation_selection","snapshot":name,
                  "snapshot_binding":binding,"selections":[{"id":identity,"destination":target}]}
        try:
            plan=reconstruct_selection(workspace,manifest)
        except (ValueError,KeyError,TypeError):
            counts["reconstruction_blocked"]+=1
            continue
        if len(plan["recommendations"])!=1:
            counts["reconstruction_blocked"]+=1
            continue
        if plan["validation"]["uncertain_recipient_pairs"]:
            counts["uncertain_recipients"]+=1
            continue
        families=selected_families(plan)
        if not families or len(families)>30:
            counts["unbounded_families"]+=1
            continue
        if any(p not in bundle["results"] or m not in CONFIG_MODULES or p not in CONFIG_MODULES[m][1] for p,m in families):
            counts["unsupported_family"]+=1
            continue
        if snapshot_binding(workspace,name,bundle)!=binding:
            raise PreflightBlocked("automatic_selection_unqualified",selection_counts=dict(counts))
        if choose is None:
            return workspace,name,bundle,binding,plan
        eligible.append(plan)
        if len(eligible)>=20:break
    if eligible:
        counts["eligible_candidates"]=len(eligible)
        choice=choose(eligible)
        if type(choice) is not int or not 0<=choice<len(eligible):
            raise PreflightBlocked("operator_selection_cancelled",selection_counts=dict(counts))
        if snapshot_binding(workspace,name,bundle)!=binding:
            raise PreflightBlocked("automatic_selection_unqualified",selection_counts=dict(counts))
        return workspace,name,bundle,binding,eligible[choice]
    raise PreflightBlocked("no_supported_saved_candidate",selection_counts=dict(counts))


def local_review_picker(plans):
    """Display private proposal labels locally; never choose on the operator\'s behalf."""
    print("Select an exact saved proposal (read-only; maximum 20 candidates):")
    for i,plan in enumerate(plans,1):
        p=plan["recommendations"][0]
        dest=p.get("selected_destination") or {}
        print(f'{i}. {p["persona"]} / {p["module"]} / {p.get("identity","")} / {p.get("action","")} -> {dest.get("scope",dest.get("kind","existing inheritance"))}')
    try:
        return int(input("Number (0 cancels): ").strip())-1
    except (ValueError,EOFError,KeyboardInterrupt):
        return None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",required=True,type=Path)
    selection=parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--preview",type=Path)
    selection.add_argument("--auto-vlan",action="store_true",help="Select one bounded saved VLAN candidate for anonymous read-only qualification")
    selection.add_argument("--auto-review",action="store_true",help="Select one exportable review candidate across supported configuration families")
    selection.add_argument("--choose-review",action="store_true",help="Explicitly choose one independently reconstructed saved review candidate locally")
    parser.add_argument("--snapshot",help="Optional saved snapshot for automatic or operator selection")
    parser.add_argument("--get-budget",type=int,default=500)
    parser.add_argument("--keyed-profiles",type=int,choices=range(0,21),default=0,help="Optionally verify up to 20 exact previously observed source profile contexts")
    parser.add_argument("--keyed-assignments",type=int,choices=range(0,21),default=0,help="Optionally verify up to 20 previously observed exact selected-profile assignment identities")
    parser.add_argument("--anonymous",action="store_true",help="Export only fixed categories and counts for preflight acceptance")
    parser.add_argument("--postcheck",action="store_true",help="Review observed manual migration results, not an unchanged preflight")
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    if args.anonymous and args.postcheck:parser.error("Anonymous mode qualifies preflight only")
    automatic=args.auto_vlan or args.auto_review
    if automatic and not args.anonymous:parser.error("Automatic selection requires anonymous preflight")
    if args.choose_review and args.postcheck:parser.error("Operator selection qualifies preflight only")
    if args.snapshot and not (automatic or args.choose_review):parser.error("Snapshot selection requires automatic or operator selection")
    if args.output.exists() or args.output.is_symlink():parser.error("Choose a new private output")
    from .config_app import Workspace
    client=None
    stage="selection_load"
    try:
        if automatic or args.choose_review:
            stage="operator_selection" if args.choose_review else "automatic_selection"
            workspace,name,bundle,binding,plan=automatic_vlan_preflight_selection(args.directory,args.snapshot,any_family=args.auto_review or args.choose_review,choose=local_review_picker if args.choose_review else None)
        else:
            payload=json.loads(args.preview.read_text(encoding="utf-8"))
            manifest=payload.get("selection_manifest",payload)
            stage="workspace_open"
            workspace=Workspace(args.directory)
            stage="selection_reconstruction"
            plan=reconstruct_selection(workspace,manifest)
            stage="snapshot_binding"
            name=manifest["snapshot"];bundle=workspace.reviewed_snapshot(name)
            binding=snapshot_binding(workspace,name,bundle)
        stage="central_connection"
        token=os.getenv("CENTRAL_ACCESS_TOKEN")
        cid=os.getenv("CENTRAL_CLIENT_ID") or (None if token else getpass.getpass("Central client ID: "))
        secret=os.getenv("CENTRAL_CLIENT_SECRET") or (None if token else getpass.getpass("Central client secret: "))
        client=Central(bundle["region"],token,cid,secret)
        stage="live_preflight"
        report=live_preflight(client,bundle,plan,budget=args.get_budget,keyed_assignment_limit=args.keyed_assignments,keyed_profile_limit=args.keyed_profiles)
        stage="snapshot_revalidation"
        if snapshot_binding(workspace,name,bundle)!=binding:raise ValueError("Capture changed")
        if not args.postcheck and not args.anonymous:
            from .migration_review_sequence import migration_review_sequence
            report["manual_migration_review"]=migration_review_sequence(plan,report)
        if args.postcheck:
            report["postchange_review"]=postchange_review(bundle,plan,report)
            report["status"]="postchange_evidence_collected"
        output=anonymous_preflight(report) if args.anonymous else report
        if args.anonymous:output["selection_mode"]="automatic_review" if args.auto_review else "automatic_vlan" if args.auto_vlan else "operator_selected" if args.choose_review else "explicit_manifest"
        write_private(args.output,output)
        print("Anonymous live migration review:" if args.anonymous else "Private live migration review:",report["status"])
        return 0 if not report["budget_exhausted"] and report["status"] in ("selected_collections_unchanged","postchange_evidence_collected") else 1
    except (ValueError,KeyError,TypeError,OSError,RuntimeError,APIError) as exc:
        if args.anonymous and not args.output.exists() and not args.output.is_symlink():
            try:
                write_private(args.output,anonymous_blocked(stage,exc))
            except (ValueError,OSError):
                parser.exit(1,"Live migration review blocked; anonymous output could not be saved.\n")
            print("Anonymous live migration review: blocked")
            return 1
        parser.exit(1,"Live migration review blocked; check selection, scope continuity and Central access.\n")
    finally:
        if client is not None:client.client_id=client.client_secret=client.token=None

if __name__=="__main__":raise SystemExit(main())
