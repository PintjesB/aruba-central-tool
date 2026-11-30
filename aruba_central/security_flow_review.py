"""Private command-line access to the existing policy flow analyzer."""
import argparse,getpass,os
from pathlib import Path
from .destination_review import DestinationEvidence
from .policy_flow_review import flow_review as analyze_flow,service_membership
from .central_tool import Central,CONFIG_MODULES,write_private

def flow_review(bundle,persona,scope,identity,**criteria):
    index=DestinationEvidence(bundle)
    if len(index.scopes[persona,scope])!=1 or index.scopes[persona,scope][0]["kind"]!="device":raise ValueError("Select one captured device")
    report=analyze_flow(bundle,persona,scope,identity,**criteria)
    return {**report,"kind":"private_effective_policy_flow_review","persona":persona,"scope":scope,"policy":identity,"attachment_verified":False}

def fresh_flow_review(client,bundle,persona,scope,identity,*,budget=150,**criteria):
    """Use exact fresh effective definitions, never mix in stale profile bodies."""
    from .targeted_device_review import targeted_review,target_scope
    selected=["policies","roles","net-groups","net-services","role-acls","vlan-interfaces"]
    modules=[m for m in selected if persona in CONFIG_MODULES[m][1]]
    if "policies" not in modules:raise ValueError("Policy adapter unavailable for device function")
    metadata,_=target_scope(bundle["results"],persona,scope)
    refresh=targeted_review(client,bundle,persona,scope,modules,budget=budget)
    fresh={"results":{persona:{"scopes":[metadata],"modules":{}}}}
    collection_status={}
    for record in refresh["records"]:
        module=record["module"];view=record["effective"]
        collection_status[module]={"status":view["after_status"],"count_confirmed":view["count_confirmed"]}
        fresh["results"][persona]["modules"][module]={"scope_results":[{"scope":scope,
            "effective_view":{"status":view["after_status"],"count_confirmed":view["count_confirmed"],
                              "profiles":view["fresh_profiles"]}}]}
    result=flow_review(fresh,persona,scope,identity,**criteria)
    return {**result,"evidence_mode":"fresh_selected_device_collections",
            "collection_status":collection_status,"get_attempts":refresh["logical_get_attempts"],
            "budget_exhausted":refresh["budget_exhausted"],"started_at":refresh["started_at"],
            "finished_at":refresh["finished_at"],"complete_snapshot":False,"central_mutations":0}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--snapshot")
    for arg in ("persona","scope","policy","source-role","destination-role"):parser.add_argument("--"+arg,required=True)
    parser.add_argument("--protocol",choices=("IP_TCP","IP_UDP"),required=True)
    parser.add_argument("--source-port",type=int,required=True)
    parser.add_argument("--destination-port",type=int,required=True)
    parser.add_argument("--established",choices=("true","false"))
    parser.add_argument("--source-ip")
    parser.add_argument("--destination-ip")
    parser.add_argument("--live",action="store_true",help="Refresh the selected device before analyzing the flow")
    parser.add_argument("--get-budget",type=int,default=150)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():parser.error("Choose a new private output filename")
    from .config_app import Workspace,audit_files
    from .review_dispositions import snapshot_binding
    client=None
    try:
        files=audit_files(args.directory)
        if not files:raise ValueError("No saved capture")
        w=Workspace(args.directory);name=args.snapshot or files[0].name;bundle=w.reviewed_snapshot(name)
        binding=snapshot_binding(w,name,bundle)
        if args.live:
            token=os.getenv("CENTRAL_ACCESS_TOKEN")
            cid=os.getenv("CENTRAL_CLIENT_ID") or (None if token else getpass.getpass("Central client ID: "))
            secret=os.getenv("CENTRAL_CLIENT_SECRET") or (None if token else getpass.getpass("Central client secret: "))
            client=Central(bundle["region"],token,cid,secret)
        analyzer=(lambda *a,**kw:fresh_flow_review(client,*a,budget=args.get_budget,**kw)) if args.live else flow_review
        report=analyzer(bundle,args.persona,args.scope,args.policy,source_role=args.source_role,destination_role=args.destination_role,
                           protocol=args.protocol,source_port=args.source_port,destination_port=args.destination_port,
                           established=None if args.established is None else args.established=="true",source_ip=args.source_ip,destination_ip=args.destination_ip)
        if snapshot_binding(w,name,bundle)!=binding:raise ValueError("Capture changed")
        write_private(args.output,report)
        print("Private policy flow evidence saved; no enforcement decision inferred.")
        return 0 if not report.get("budget_exhausted") and report["definition_state"]=="definition_observed" and report.get("schema")=="qualified" else 1
    except (ValueError,KeyError,TypeError,RuntimeError,OSError):
        parser.exit(1,"Policy review blocked; check captured context and selectors.\n")
    finally:
        if client is not None:client.client_id=client.client_secret=client.token=None

if __name__=="__main__":raise SystemExit(main())
