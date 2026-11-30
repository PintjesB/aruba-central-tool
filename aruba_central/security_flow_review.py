"""Private command-line access to the existing policy flow analyzer."""
import argparse
from pathlib import Path
from .destination_review import DestinationEvidence
from .policy_flow_review import flow_review as analyze_flow,service_membership
from .central_tool import write_private

def flow_review(bundle,persona,scope,identity,**criteria):
    index=DestinationEvidence(bundle)
    if len(index.scopes[persona,scope])!=1 or index.scopes[persona,scope][0]["kind"]!="device":raise ValueError("Select one captured device")
    report=analyze_flow(bundle,persona,scope,identity,**criteria)
    return {**report,"kind":"private_effective_policy_flow_review","persona":persona,"scope":scope,"policy":identity,"attachment_verified":False}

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
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():parser.error("Choose a new private output filename")
    from .config_app import Workspace,audit_files
    from .review_dispositions import snapshot_binding
    try:
        files=audit_files(args.directory)
        if not files:raise ValueError("No saved capture")
        w=Workspace(args.directory);name=args.snapshot or files[0].name;bundle=w.reviewed_snapshot(name)
        binding=snapshot_binding(w,name,bundle)
        report=flow_review(bundle,args.persona,args.scope,args.policy,source_role=args.source_role,destination_role=args.destination_role,
                           protocol=args.protocol,source_port=args.source_port,destination_port=args.destination_port,
                           established=None if args.established is None else args.established=="true",source_ip=args.source_ip,destination_ip=args.destination_ip)
        if snapshot_binding(w,name,bundle)!=binding:raise ValueError("Capture changed")
        write_private(args.output,report)
        print("Private policy flow evidence saved; no enforcement decision inferred.")
        return 0 if report["definition_state"]=="definition_observed" and report.get("schema")=="qualified" else 1
    except (ValueError,KeyError,TypeError,RuntimeError,OSError):
        parser.exit(1,"Policy review blocked; check captured context and selectors.\n")

if __name__=="__main__":raise SystemExit(main())
