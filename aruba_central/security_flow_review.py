"""Read-only hypothetical flow evidence, never an enforcement decision."""
import argparse
from collections import Counter
from pathlib import Path
from .destination_review import DestinationEvidence
from .policy_rule_review import simple_match,unsupported_security_reason,policy_schema_state
from .policy_predicate_review import explicit_predicate
from .policy_transport_review import port_clause
from .advanced_review import explicit_references
from .central_tool import write_private

def service_membership(body,protocol,port):
    allowed={"name","description","protocol","ports","port-range","http-proxy","https-proxy"}
    if not isinstance(body,dict) or set(body)-allowed or any(body.get(k,False) is not False for k in ("http-proxy","https-proxy")):
        return "unqualified_service_shape"
    raw=body.get("protocol")
    proto=raw if isinstance(raw,str) else {6:"IP_TCP",17:"IP_UDP"}.get(raw) if type(raw) is int else None
    if proto not in ("IP_TCP","IP_UDP"):return "unqualified_service_protocol"
    if ("ports" in body)==("port-range" in body):return "unqualified_service_ports"
    if "ports" in body:
        ports=body["ports"]
        if not isinstance(ports,list) or not ports or any(type(p) is not int or not 0<=p<=65535 for p in ports):return "unqualified_service_ports"
        contains=port in ports
    else:
        clause=port_clause(body["port-range"])
        if clause is None:return "unqualified_service_ports"
        contains=clause["min"]<=port<=clause.get("max",clause["min"])
    return "literal_service_port_match" if proto==protocol and contains else "literal_service_criteria_differ"

def flow_review(bundle,persona,scope,identity,*,source_role,destination_role,protocol,source_port,destination_port,established=None):
    if protocol not in ("IP_TCP","IP_UDP") or not source_role or not destination_role or any(type(p) is not int or not 0<=p<=65535 for p in (source_port,destination_port)):
        raise ValueError("Select explicit roles, protocol and ports")
    if protocol=="IP_TCP" and type(established) is not bool or protocol=="IP_UDP" and established is not None:
        raise ValueError("TCP requires explicit established setting; UDP does not")
    index=DestinationEvidence(bundle)
    if len(index.scopes[persona,scope])!=1 or index.scopes[persona,scope][0]["kind"]!="device":raise ValueError("Select one captured device")
    evidence=index.target(persona,scope,"policies",identity)
    result={"schema":1,"kind":"private_effective_policy_flow_review","persona":persona,"scope":scope,"policy":identity,
            "definition_state":evidence["state"],"rows":[],"counts":{},"order_verified":False,
            "attachment_verified":False,"resultant_action_verified":False,"safe_to_apply":False}
    if evidence["state"]!="definition_observed":return result
    body=evidence["body"]
    result["schema_state"]=policy_schema_state("policies",body)
    if result["schema_state"]!="qualified":return result
    rules=body["security-policy"]["policy-rule"]
    positions=[r.get("position") if isinstance(r,dict) else None for r in rules]
    result["order_verified"]=all(type(p) is int and p>=0 for p in positions) and len(set(positions))==len(positions)
    ordered=sorted(enumerate(rules),key=lambda pair:pair[1]["position"]) if result["order_verified"] else enumerate(rules)
    def role_match(axis,role):return axis in (("any",),("role",role))
    def lookup(module,name):
        e=index.target(persona,scope,module,name)
        row={"module":module,"identity":name,"state":e["state"]}
        if e["state"]=="definition_observed":
            if module=="net-services":row["destination_port_membership"]=service_membership(e["body"],protocol,destination_port)
            if module=="net-groups":
                exclusion=e["body"].get("exclude")
                if isinstance(exclusion,str) and exclusion:
                    row["excluded_group"]={"identity":exclusion,"state":index.target(persona,scope,module,exclusion)["state"]}
                row["membership"]="not_evaluated"
        return row
    references={}
    for module,name,path in explicit_references(body,module="policies"):
        if len(path)>=4 and path[:2]==("security-policy","policy-rule") and type(path[2]) is int and module in ("net-services","net-groups","roles"):
            ref=lookup(module,name) if isinstance(name,str) else {"module":module,"identity":None,"state":"reference_unqualified"}
            references.setdefault(path[2],[]).append({**ref,"path":list(path)})
    for i,rule in ordered:
        p=explicit_predicate(rule)
        simple=simple_match(rule) if unsupported_security_reason(rule) is None else None
        state="predicate_unqualified"
        if p is not None:
            if not role_match(p["source"],source_role) or not role_match(p["destination"],destination_role):
                state="literal_role_criteria_differ"
            elif p["protocol"]!=protocol or p["established"]!=established or not p["source_ports"][0]<=source_port<=p["source_ports"][1] or not p["destination_ports"][0]<=destination_port<=p["destination_ports"][1]:
                state="literal_transport_criteria_differ"
            else:state="literal_candidate_match"
        elif simple is not None:
            state="literal_candidate_match" if role_match(simple[0],source_role) and role_match(simple[1],destination_role) else "literal_role_criteria_differ"
        result["rows"].append({"index":i,"position":positions[i],"state":state,"action":rule.get("action") if isinstance(rule,dict) else None,"references":references.get(i,[])})
    result["counts"]=dict(Counter(r["state"] for r in result["rows"]))
    result["role_evidence"]={role:index.target(persona,scope,"roles",role)["state"] for role in (source_role,destination_role)}
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--snapshot")
    for arg in ("persona","scope","policy","source-role","destination-role"):parser.add_argument("--"+arg,required=True)
    parser.add_argument("--protocol",choices=("IP_TCP","IP_UDP"),required=True)
    parser.add_argument("--source-port",type=int,required=True)
    parser.add_argument("--destination-port",type=int,required=True)
    parser.add_argument("--established",choices=("true","false"))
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
                           established=None if args.established is None else args.established=="true")
        if snapshot_binding(w,name,bundle)!=binding:raise ValueError("Capture changed")
        write_private(args.output,report)
        print("Private policy flow evidence saved; no enforcement decision inferred.")
        return 0 if report["definition_state"]=="definition_observed" and report.get("schema_state")=="qualified" else 1
    except (ValueError,KeyError,TypeError,RuntimeError,OSError):
        parser.exit(1,"Policy review blocked; check captured context and selectors.\n")

if __name__=="__main__":raise SystemExit(main())
