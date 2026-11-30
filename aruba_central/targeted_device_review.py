"""Private targeted device evidence, never a replacement full snapshot."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import getpass
import os
from pathlib import Path
from .central_tool import (Central,CONFIG_MODULES,PERSONAS,health_serial,read_module_view,
    recover_local_view,probe_operational_vlans,configuration_operational_vlan,write_private,parse_reference_ids)
from .configuration_history import view_changes
from .standard_evidence import collection_count_qualified
from .live_collection_probe import qualified_scopes

MODULES=("layer2-vlan","vlan-interfaces","ethernet-interfaces","portchannels","sw-port-profiles",
         "interface-profiles","roles","role-acls","policies","net-groups","net-services","aliases",
         "aaa-profile","named-vlan","vrfs","static-route","wlan-ssids","ap-port-profiles","gw-port-profiles",
         "auth-servers","server-groups","object-groups","role-gpids")
class ReadBudget:
    """Limit logical GET calls, including discovery and pagination."""
    def __init__(self,client,limit):
        self.client=client
        self.base=client.base
        self.limit=limit
        self.attempted=0
        self.exhausted=False
    def get(self,path,**params):
        if self.attempted>=self.limit:
            self.exhausted=True
            raise RuntimeError("Targeted review GET budget reached")
        self.attempted+=1
        return self.client.get(path,**params)

def target_scope(entries,persona,scope):
    scopes=entries.get(persona,{}).get("scopes",[])
    matches=[s for s in scopes if str(s["id"])==scope]
    if len(matches)!=1 or matches[0]["kind"]!="device":raise ValueError("Exact device scope unavailable")
    serial=health_serial(matches[0].get("metadata"))
    if not serial or sum(health_serial(s.get("metadata"))==serial for s in scopes if s["kind"]=="device")!=1:
        raise ValueError("Device identity ambiguous")
    return matches[0],serial

def targeted_review(client,bundle,persona,scope,modules,*,vlan=None,budget=150,discover=qualified_scopes,operational=False,deployment_health=False):
    if type(budget) is not int or not 20<=budget<=500 or not isinstance(scope,str) or not scope.isascii() or not scope.isdigit():
        raise ValueError("Invalid scope or GET budget")
    if not isinstance(modules,(tuple,list)) or not 1<=len(modules)<=12 or len(set(modules))!=len(modules):
        raise ValueError("Select one to twelve distinct configuration families")
    if persona not in bundle["results"] or any(m not in MODULES or persona not in CONFIG_MODULES[m][1] for m in modules):
        raise ValueError("Unknown or inapplicable configuration family")
    if operational and persona not in PERSONAS:raise ValueError("Operational switch review requires a switch")
    if vlan is not None and (persona not in PERSONAS or parse_reference_ids(vlan)!={vlan}):
        raise ValueError("Select a switch VLAN")
    if client.base!=bundle["region"]:raise ValueError("Region mismatch")
    old,serial=target_scope(bundle["results"],persona,scope)
    reader=ReadBudget(client,budget)
    current,current_serial=target_scope(discover(reader,bundle),persona,scope)
    if current_serial!=serial:raise ValueError("Selected device identity changed")
    started=datetime.now(timezone.utc).isoformat()
    records=[]
    params={"view-type":"LOCAL","scope-id":scope,"device-function":persona}
    for module in modules:
        identity=CONFIG_MODULES[module][0]
        previous=[row for row in bundle["results"][persona]["modules"].get(module,{}).get("scope_results",[]) if str(row["scope"])==scope]
        baseline=previous[0] if len(previous)==1 else {}
        local=read_module_view(reader,module,identity,{**params,"object-type":"LOCAL","effective":"false","detailed":"false"})
        effective=read_module_view(reader,module,identity,{**params,"effective":"true","detailed":"true"})
        local=recover_local_view(reader,module,identity,params,local,effective)
        def compare(side,view):
            old_view=baseline.get(side+"_view",{})
            changes=view_changes(old_view,view,include_source=side=="effective")
            return {"before_status":old_view.get("status","not_collected"),"after_status":view["status"],
                    "count_confirmed":collection_count_qualified(view),
                    "observed_profiles":len(view.get("profiles",{})),
                    "changes":changes,"counts":dict(Counter(r["status"] for r in changes)),
                    "fresh_profiles":view.get("profiles",{})}
        records.append({"module":module,"local":compare("local",local),"effective":compare("effective",effective)})
    monitoring=None
    membership=None
    if vlan is not None:
        try:evidence=probe_operational_vlans(reader,current.get("metadata") or {})
        except (RuntimeError,OSError,ValueError):evidence={"status":"read_failed"}
        monitoring=configuration_operational_vlan({"operational_vlans":{persona:{scope:evidence}}},persona,scope,vlan)
        from .vlan_member_correlation import fresh_correlation
        membership=fresh_correlation(persona,scope,vlan,records,monitoring)
    switch_monitoring=None
    if operational:
        if persona not in PERSONAS:raise ValueError("Operational switch review requires a switch")
        from .switch_operational_review import monitor_switch,correlate_switch
        switch_monitoring=monitor_switch(reader,current.get("metadata") or {})
        switch_monitoring["correlation"]=correlate_switch(records,switch_monitoring)
    issue_evidence=None
    if deployment_health:
        from .targeted_deployment_health import active_issue_review
        issue_evidence=active_issue_review(reader,bundle,current.get("metadata") or {})
    return {"schema":1,"kind":"private_targeted_device_review","persona":persona,"scope":scope,
            "started_at":started,"finished_at":datetime.now(timezone.utc).isoformat(),"baseline_capture_time":bundle.get("captured_at"),
            "records":records,"vlan":vlan,"monitoring":monitoring,"membership_correlation":membership,"switch_monitoring":switch_monitoring,"deployment_issue_evidence":issue_evidence,"logical_get_attempts":reader.attempted,
            "get_budget":budget,"budget_exhausted":reader.exhausted,
            "tenant_identity_authoritative":False,"complete_snapshot":False,"central_mutations":0,"safe_to_apply":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--snapshot")
    parser.add_argument("--persona",required=True)
    parser.add_argument("--scope",required=True)
    parser.add_argument("--module",choices=MODULES,action="append",required=True)
    parser.add_argument("--vlan")
    parser.add_argument("--deployment-health",action="store_true",help="Read active configuration deployment issues for the selected serial")
    parser.add_argument("--operational",action="store_true",help="Collect bounded switch interface and LAG monitoring")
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
        w=Workspace(args.directory)
        name=args.snapshot or files[0].name
        bundle=w.reviewed_snapshot(name)
        binding=snapshot_binding(w,name,bundle)
        token=os.getenv("CENTRAL_ACCESS_TOKEN")
        client_id=os.getenv("CENTRAL_CLIENT_ID") or (None if token else getpass.getpass("Central client ID: "))
        secret=os.getenv("CENTRAL_CLIENT_SECRET") or (None if token else getpass.getpass("Central client secret: "))
        client=Central(bundle["region"],token,client_id,secret)
        report=targeted_review(client,bundle,args.persona,args.scope,args.module,vlan=args.vlan,budget=args.get_budget,operational=args.operational,deployment_health=args.deployment_health)
        if snapshot_binding(w,name,bundle)!=binding:raise ValueError("Saved capture changed")
        report["baseline_snapshot_binding"] = binding
        write_private(args.output,report)
        print("Private targeted device review saved; no full snapshot or production changes.")
        return 1 if report["budget_exhausted"] else 0
    except (ValueError,KeyError,TypeError,RuntimeError,OSError):
        parser.exit(1,"Targeted review blocked; check captured scope identity and Central access.\n")
    finally:
        if client is not None:client.client_id=client.client_secret=client.token=None

if __name__=="__main__":
    raise SystemExit(main())
