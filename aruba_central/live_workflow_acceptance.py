"""One read-only qualification of selected engineering workflows.

Outputs fixed categories and counts only. Never export client identities,
profile bodies, names, paths, event text, credentials or exact scope IDs.
"""
import argparse,getpass,json,os
from collections import Counter
from pathlib import Path
from .central_tool import Central,PERSONAS,CONFIG_MODULES,health_serial,write_private
from .targeted_device_review import targeted_review,ReadBudget
from .live_collection_probe import qualified_scopes
from .client_authorization_review import investigate_client
from .live_plan_evidence import live_preflight
from .review_manifest import reconstruct_selection
from .review_dispositions import snapshot_binding

def anonymous_target(result):
    states=("list_parsed","empty_object","count_mismatch","schema_unresolved","read_failed",
            "permission_denied","request_rejected","not_collected","ambiguous_collection")
    def fixed(value,allowed):return value if isinstance(value,str) and value in allowed else "other"
    summaries=[]
    for row in result["records"]:
        sides={}
        for side in ("local","effective"):
            read=row[side]
            sides[side]={"status":fixed(read["after_status"],states),"count_confirmed":read["count_confirmed"] is True,
                         "observed_profiles":int(read["observed_profiles"])}
        summaries.append({"module":fixed(row["module"],tuple(CONFIG_MODULES)),**sides})
    monitor=result.get("switch_monitoring") or {}
    health=result.get("deployment_issue_evidence") or {}
    return {"collections":summaries,
        "deployment_health":{"status":fixed(health.get("status"),("response_received","request_rejected","read_failed","response_identity_conflict","unqualified")),
                             "response_identity_verified":health.get("response_identity_verified") is True,
                             "comparison":fixed(health.get("comparison"),("literal_response_unchanged","literal_response_changed","unqualified"))},
        "interfaces":{"state":fixed(monitor.get("interfaces",{}).get("state"),("observed","observed_count_unqualified","partial_observation","count_conflict","ambiguous_identity","page_limit_reached","unqualified")),
                      "rows":len(monitor.get("interfaces",{}).get("rows",[]))},
        "lags":{"state":fixed(monitor.get("lags",{}).get("state"),("observed_count_unqualified","schema_unqualified")),
                "rows":len(monitor.get("lags",{}).get("rows",[]))},
        "correlation":dict(Counter(fixed(r["state"],("exact_literal_identity","ambiguous_identity","configuration_unqualified")) for r in monitor.get("correlation",[]))),
        "budget_exhausted":result["budget_exhausted"] is True}

def anonymous_client(result):
    selected_detail=result.get("selected_detail",{})
    detail_shape=selected_detail.get("response_shape",{})
    detail_comparison=result.get("detail_comparison",{})
    detail_state=selected_detail.get("status","not_requested")
    state=result["monitoring"]["status"]
    fields=result["monitoring"]["fields"]
    context=result.get("fresh_device_context",{})
    monitoring=result["monitoring"]
    attempts=[{"encoding":a["encoding"],"http_status":a["http_status"]} for a in monitoring.get("attempts",[]) if a.get("encoding") in ("literal_colons","encoded_colons") and type(a.get("http_status")) is int and 100<=a["http_status"]<=599]
    shape=monitoring.get("response_shape",{})
    lookup=result.get("scoped_lookup",{})
    events=result.get("events",{})
    event_shape=events.get("response_shape",{})
    event_status=events.get("status","not_requested")
    extra=events.get("extra_attributes")
    event_http=events.get("http_error")
    policy=result.get("policy_attribute_evidence",{})
    policy_status=policy.get("status","not_requested")
    capture_status=policy.get("capture_status","not_collected")
    evidence_states=("definition_observed","count_confirmed_absence","selector_not_observed","unqualified")
    context_states={k:context.get(k,{}).get("state","not_requested") for k in ("role","vlan","port","wlan")}
    return {"monitoring_state":state if state in ("exact_client_observed","response_identity_unqualified","request_rejected","read_failed") else "other",
            "http_attempts":attempts,"scoped_lookup":{"status":lookup.get("status","not_requested"),"http_status":lookup.get("http_status"),"pages":lookup.get("pages",0),"rows_examined":lookup.get("rows_examined",0),"mac_field_rows":lookup.get("mac_field_rows",0),"valid_mac_rows":lookup.get("valid_mac_rows",0),"selectable_clients":lookup.get("selectable_clients",0)},"response_shape":{"object":shape.get("object") is True,"mac_field_returned":shape.get("mac_field_returned") is True,"known_field_count":shape.get("known_field_count",0)},
            "selected_detail":{"status":detail_state if detail_state in ("not_requested","exact_client_observed","response_identity_unqualified","request_rejected","read_failed") else "other",
                "http_attempts":[{"encoding":a["encoding"],"http_status":a["http_status"]} for a in selected_detail.get("attempts",[]) if a.get("encoding") in ("literal_colons","encoded_colons") and type(a.get("http_status")) is int and 100<=a["http_status"]<=599],
                "response_object":detail_shape.get("object") is True,"mac_field_returned":detail_shape.get("mac_field_returned") is True,
                "known_field_count":detail_shape.get("known_field_count",0),
                **{k:detail_comparison[k] if type(detail_comparison.get(k)) is int and detail_comparison[k]>=0 else 0 for k in ("shared_fields","matching_fields","different_fields")},
                "device_identity_matches":detail_comparison.get("device_identity_matches") is True},
            "role_returned":"role" in fields,"vlan_returned":"vlanId" in fields,"port_returned":"port" in fields,
            "device_context_matched":result.get("captured_device_context") is not None,
            "captured_registrations":len(result.get("registrations",[])),
            "candidate_policy_occurrences":len(result.get("matching_policy_attributes",[])),
            "policy_attribute_evidence":{
                "status":policy_status if policy_status in ("no_observed_client_attributes","literal_candidates_observed","partial_literal_candidates_observed","policy_capture_unqualified","enforcement_coverage_incomplete","no_literal_candidate_in_captured_attributes","not_requested") else "other",
                "capture_status":capture_status if capture_status in ("list_parsed","empty_object","not_collected","count_mismatch","schema_unresolved","request_rejected","read_failed") else "other",
                "policy_count_confirmed":policy.get("policy_count_confirmed") is True,
                "counts":{k:policy.get("counts",{}).get(k,0) for k in ("policies","occurrences","qualified_occurrences","unqualified_occurrences","role_attribute_occurrences","vlan_attribute_occurrences","policies_without_rule_list","partial_attribute_occurrences","partial_literal_matches")}},
            "fresh_context_states":{k:v if v in evidence_states else "not_requested" for k,v in context_states.items()},
            "fresh_device_context_collected":context.get("status")=="fresh_effective_context_collected",
            "fresh_device_context_requested":context.get("status","not_requested")!="not_requested",
            "event_rows":len(events.get("rows",[])),
            "event_evidence":{
                "status":event_status if event_status in ("not_requested","site_identity_unqualified","client_connection_type_unqualified","client_scoped_request_observations","request_rejected","read_failed","unqualified") else "other",
                "http_status":event_http if type(event_http) is int and 100<=event_http<=599 else None,
                "cursor_present":events.get("cursor_present") is True,
                "window_hours":events["window_hours"] if type(events.get("window_hours")) is int and 1<=events["window_hours"]<=24 else None,
                "response_event_identity_verified":False,
                "response_shape":{"object":event_shape.get("object") is True,
                    "list_field":event_shape.get("list_field") if event_shape.get("list_field") in ("items","events") else "unqualified",
                    "cursor_state":event_shape.get("cursor_state") if event_shape.get("cursor_state") in ("not_observed","present","unqualified") else "not_observed",
                    **{k:event_shape[k] if type(event_shape.get(k)) is int and event_shape[k]>=0 else 0
                       for k in ("row_count","object_rows","event_id_rows","distinct_event_ids","timestamp_rows","category_rows",
                                 "event_identifier_rows","distinct_event_identifiers","client_mac_match_rows","client_mac_conflict_rows")}},
                "extra_attributes":None if not isinstance(extra,dict) else {
                    **{k:extra[k] if type(extra.get(k)) is int and extra[k]>=0 else 0
                       for k in ("eligible_events","attempts","response_objects","qualified_envelopes","attribute_rows","label_value_rows","read_failures")},
                    "http_status_counts":{k:v for k,v in extra.get("http_status_counts",{}).items()
                        if isinstance(k,str) and len(k)==3 and k.isascii() and k.isdigit() and 100<=int(k)<=599 and type(v) is int and v>=0},
                    "response_event_identity_verified":False,"authorization_decision_verified":False}},
            "authorization_decision_verified":False}

def qualification(client,bundle,*,persona,scope,mac=None,site=None,plan=None,budget=500,client_only=False,scoped_client_lookup=False,choose_client=None,auto_events=False,event_hours=4,skip_fresh_config=False,probe_selected_detail=False,probe_operational_gaps=False,probe_saved_gaps=False):
    if type(event_hours) is not int or not 1<=event_hours<=24:
        raise ValueError("Choose an event window from 1 to 24 hours")
    if skip_fresh_config and not (client_only and auto_events):
        raise ValueError("Skipping fresh configuration requires client-only event qualification")
    if probe_selected_detail and not (client_only and scoped_client_lookup and choose_client is not None and not auto_events and site is None):
        raise ValueError("Selected detail qualification requires client-only picker and no event lookup")
    if probe_operational_gaps and not (probe_selected_detail and persona in PERSONAS):
        raise ValueError("Operational gaps require a selected switch in focused detail mode")
    if probe_saved_gaps and not probe_operational_gaps:
        raise ValueError("Saved gap mode requires focused operational mode")
    reader=ReadBudget(client,budget)
    current=qualified_scopes(reader,bundle)
    choices=["layer2-vlan","ethernet-interfaces","portchannels","roles","aaa-profile"]
    modules=[m for m in choices if persona in CONFIG_MODULES[m][1]]
    if not client_only and persona not in PERSONAS:raise ValueError("Choose a captured switch function")
    if scoped_client_lookup and ((not mac and choose_client is None) or not persona or not scope):raise ValueError("Scoped lookup requires an explicit device and MAC")
    if client_only and not mac and choose_client is None:raise ValueError("Client-only qualification requires one MAC")
    report={"schema":1,"kind":"anonymous_live_workflow_acceptance","central_mutations":0,"production_qualified":False,
            "targeted_device":{"status":"not_run"},"client":{"status":"not_requested"},"migration":{"status":"not_requested"}}
    if client_only:
        report["targeted_device"]={"status":"not_requested"}
    else:
      try:
        target=targeted_review(reader,bundle,persona,scope,modules,operational=True,deployment_health=True,budget=min(budget,150),discover=lambda *_:current)
        report["targeted_device"]={"status":"observations_collected",**anonymous_target(target)}
      except (ValueError,KeyError,TypeError,OSError,RuntimeError):
        report["targeted_device"]={"status":"qualification_blocked"}
    if mac or choose_client is not None:
        try:
            result=investigate_client(reader,bundle,mac,site=site,discover=lambda *_:current,fresh_config=not (skip_fresh_config or probe_selected_detail),probe_selected_detail=probe_selected_detail,lookup_scope=(persona,scope) if scoped_client_lookup else None,choose_client=choose_client,auto_events=auto_events,hours=event_hours)
            report["client"]={"status":"observations_collected",**anonymous_client(result)}
        except (ValueError,KeyError,TypeError,OSError,RuntimeError):
            report["client"]={"status":"qualification_blocked"}
    if probe_operational_gaps:
        from .operational_gap_qualification import operational_gap_probe
        try:
            report["operational_gaps"]=operational_gap_probe(reader,bundle,current,persona,scope)
        except (ValueError,KeyError,TypeError,OSError,RuntimeError):
            report["operational_gaps"]={"status":"qualification_blocked"}
    if probe_saved_gaps:
        from .remaining_gap_qualification import saved_gap_evidence,local_empty_followup
        try:
            report["saved_gaps"]=saved_gap_evidence(bundle)
        except (ValueError,KeyError,TypeError,OSError,RuntimeError):
            report["saved_gaps"]={"status":"qualification_blocked"}
        try:
            report["local_empty_followup"]=local_empty_followup(reader,bundle,current,persona,scope)
        except (ValueError,KeyError,TypeError,OSError,RuntimeError):
            report["local_empty_followup"]={"status":"qualification_blocked"}
    if plan is not None:
        try:
            evidence=live_preflight(reader,bundle,plan,budget=budget)
            states=("observed_unchanged","observed_drift","collection_unqualified","baseline_individual_conflict","adapter_unqualified","budget_exhausted")
            report["migration"]={"status":evidence["status"],"counts":{k:evidence["counts"].get(k,0) for k in states},
                "assignment_state":evidence["assignment_state"],"budget_exhausted":evidence["budget_exhausted"]}
        except (ValueError,KeyError,TypeError,OSError,RuntimeError):
            report["migration"]={"status":"qualification_blocked"}
    report["logical_get_attempts"]=reader.attempted
    report["budget_exhausted"]=reader.exhausted
    return report

def local_client_picker(choices):
    print("Select one connected client (local display only):")
    for i,row in enumerate(choices,1):
        mac=":".join(row["mac"][j:j+2] for j in range(0,12,2))
        print(f"{i}: {mac} / {ascii(row['name'][:100])}")
    try:
        choice=int(input("Client number (0 to cancel): "))
    except (ValueError,EOFError):
        return None
    return choice-1 if 1<=choice<=len(choices) else None

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--snapshot")
    parser.add_argument("--persona")
    parser.add_argument("--scope")
    parser.add_argument("--client",action="store_true",help="Prompt privately for one client MAC")
    parser.add_argument("--scoped-client-lookup",action="store_true",help="After detail 404, look up the MAC on one explicitly selected device")
    parser.add_argument("--pick-client",action="store_true",help="Select a connected client returned by the selected device, without entering a MAC")
    parser.add_argument("--probe-saved-gaps",action="store_true",help="Inspect saved metadata and prospective blockers; at most two new unfiltered committed reads")
    parser.add_argument("--review-exports",type=Path,help="Write local HTML and XLSX for operator review in a new directory")
    parser.add_argument("--probe-operational-gaps",action="store_true",help="Also inspect only selected switch LAG and deployment issue evidence")
    parser.add_argument("--probe-selected-detail",action="store_true",help="Qualify direct details for one observed connected client; skip config and events")
    parser.add_argument("--client-only",action="store_true",help="Skip already qualified switch collection and prompt for one client MAC")
    parser.add_argument("--client-events",action="store_true",help="Read recent events using the selected client device verified site entity")
    parser.add_argument("--event-hours",type=int,choices=range(1,25),default=4,metavar="1-24",help="Recent event window in hours (default 4)")
    parser.add_argument("--skip-fresh-config",action="store_true",help="Skip previously qualified configuration refresh in client-only automatic event mode")
    parser.add_argument("--site",help="Optional site ID for client events")
    parser.add_argument("--preview",type=Path,help="Optional exported selection for live preflight")
    parser.add_argument("--get-budget",type=int,default=500,choices=range(50,1001),metavar="50-1000")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():parser.error("Choose a new output filename")
    if args.client_events and (args.site or not (args.client or args.client_only)):parser.error("Automatic client events require a client and no explicit site")
    if args.skip_fresh_config and not (args.client_only and args.client_events):parser.error("Skipping fresh configuration requires --client-only and --client-events")
    if args.event_hours!=4 and not (args.client_events or args.site):parser.error("Event window requires event lookup")
    if args.pick_client and not (args.client_only and args.scoped_client_lookup):parser.error("Picker requires --client-only and --scoped-client-lookup")
    if args.scoped_client_lookup and not (args.client or args.client_only):parser.error("Scoped lookup requires --client-only or --client")
    if args.probe_saved_gaps and not args.probe_operational_gaps:parser.error("Saved gap mode requires operational gap mode")
    if args.review_exports is not None and (args.review_exports.exists() or args.review_exports.is_symlink()):parser.error("Choose a new review export directory")
    if args.probe_operational_gaps and not args.probe_selected_detail:parser.error("Operational gap mode requires selected detail mode")
    if args.probe_selected_detail and not (args.pick_client and not args.client_events and not args.site):parser.error("Selected detail requires picker without event lookup")
    if args.client_only and args.preview:parser.error("Client-only and migration preview are separate checks")
    if bool(args.persona)!=bool(args.scope):parser.error("Specify both persona and scope, or neither")
    from .config_app import Workspace,audit_files
    client=None
    try:
        w=Workspace(args.directory);files=audit_files(args.directory)
        if not files:raise ValueError("No saved capture")
        manifest=None
        if args.preview:
            payload=json.loads(args.preview.read_text(encoding="utf-8"));manifest=payload.get("selection_manifest",payload)
        name=args.snapshot or (manifest["snapshot"] if manifest else files[0].name)
        if manifest and manifest["snapshot"]!=name:raise ValueError("Manifest capture mismatch")
        bundle=w.reviewed_snapshot(name);binding=snapshot_binding(w,name,bundle)
        plan=reconstruct_selection(w,manifest) if manifest else None
        persona,scope=args.persona,args.scope
        if args.scoped_client_lookup and not persona:
            from .targeted_device_review import target_scope
            candidates=[]
            for p,entry in sorted(bundle["results"].items()):
                if args.probe_operational_gaps and p not in PERSONAS:continue
                for s in entry["scopes"]:
                    if s["kind"]!="device":continue
                    try:target_scope(bundle["results"],p,str(s["id"]))
                    except ValueError:continue
                    candidates.append((p,str(s["id"]),s.get("name") or str(s["id"])))
            if not candidates:raise ValueError("No qualified captured device")
            print("Select the device to which the client is connected (local display only):")
            for i,(p,sid,label) in enumerate(candidates,1):print(f"{i}: {p} / {label}")
            choice=int(input("Device number: "))
            if not 1<=choice<=len(candidates):raise ValueError("Invalid device selection")
            persona,scope,_=candidates[choice-1]
        if not persona and not args.client_only:
            candidates=[(p,str(s["id"])) for p,e in sorted(bundle["results"].items()) if p in PERSONAS
                        for s in e["scopes"] if s["kind"]=="device" and health_serial(s.get("metadata"))]
            if not candidates:raise ValueError("No qualified switch candidate")
            persona,scope=candidates[0]
        mac=getpass.getpass("Client MAC address: ") if (args.client or args.client_only) and not args.pick_client else None
        token=os.getenv("CENTRAL_ACCESS_TOKEN")
        cid=os.getenv("CENTRAL_CLIENT_ID") or (None if token else getpass.getpass("Central client ID: "))
        secret=os.getenv("CENTRAL_CLIENT_SECRET") or (None if token else getpass.getpass("Central client secret: "))
        client=Central(bundle["region"],token,cid,secret)
        report=qualification(client,bundle,persona=persona,scope=scope,mac=mac,site=args.site,plan=plan,budget=args.get_budget,client_only=args.client_only,scoped_client_lookup=args.scoped_client_lookup,choose_client=local_client_picker if args.pick_client else None,auto_events=args.client_events,event_hours=args.event_hours,skip_fresh_config=args.skip_fresh_config,probe_selected_detail=args.probe_selected_detail,probe_operational_gaps=args.probe_operational_gaps,probe_saved_gaps=args.probe_saved_gaps)
        if args.review_exports is not None:
            from .remaining_gap_qualification import write_operator_exports
            try:
                report["operator_exports"]=write_operator_exports(w,name,bundle,args.review_exports)
            except (ValueError,KeyError,TypeError,OSError,RuntimeError):
                report["operator_exports"]={"status":"export_failed","operator_usability_verified":False}
        if snapshot_binding(w,name,bundle)!=binding:raise ValueError("Capture changed")
        write_private(args.output,report)
        print("Anonymous live workflow diagnostic saved. No Central changes.")
        client_ok=not (args.client or args.client_only) or report["client"].get("monitoring_state")=="exact_client_observed"
        target_ok=args.client_only or report["targeted_device"]["status"]=="observations_collected"
        return 0 if not report["budget_exhausted"] and target_ok and client_ok else 1
    except (ValueError,KeyError,TypeError,OSError,RuntimeError):
        parser.exit(1,"Qualification blocked; check saved capture and Central access.\n")
    finally:
        if client is not None:client.client_id=client.client_secret=client.token=None

if __name__=="__main__":raise SystemExit(main())
