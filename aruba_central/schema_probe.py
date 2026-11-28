"""Targeted private schema diagnostics. Review output before sharing.

No identities, scope IDs, addresses, credentials, service ports or arbitrary
profile bodies are exported. Unlike anonymous qualification, this deliberately
includes exact root field names and schema enum tokens for unresolved shapes.
It does not contact Central or run browser qualification.
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

from .config_app import audit_files, read_audit
from .central_tool import refresh_configuration_review, profile_body, write_private
from .policy_rule_review import policy_rule_groups
from .policy_service_review import service_shape


def enum_token(value):
    if isinstance(value,str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}",value):
        return value
    if type(value) is int and 0<=value<=255:
        return value
    return None


def port_shape(value):
    if not isinstance(value,dict):
        return {"shape":type(value).__name__}
    # Field names are schema information, but still private until reviewed.
    def bound(key):
        if key not in value:
            return "missing"
        number=value[key]
        return "valid_integer" if type(number) is int and 0<=number<=65535 else "invalid"
    low,high=value.get("min"),value.get("max")
    relationship="not_comparable"
    if bound("min")==bound("max")=="valid_integer":
        relationship="equal" if low==high else "ascending" if low<high else "descending"
    return {"fields":sorted(value),"operator_present":"operator" in value,
            "operator_token":enum_token(value.get("operator")),"min":bound("min"),
            "max":bound("max"),"bound_relationship":relationship}


def schema_probe(bundle,groups=None):
    from .keyed_qualification import server_count_relationship
    counters={k:Counter() for k in ("server_group_integer_fields","service_definition_shapes","transport_clause_shapes")}
    def record(category,shape):
        counters[category][json.dumps(shape,sort_keys=True)]+=1
    for scopes in (bundle.get("keyed_profile_details") or {}).get("profiles",{}).values():
        for modules in scopes.values():
            for views in modules.get("server-groups",{}).values():
                for view,read in views.items():
                    if read.get("status")!="identity_observed":
                        continue
                    for diff in read.get("differences",[]):
                        relation=server_count_relationship(read,diff)
                        if relation is not None:
                            record("server_group_integer_fields",{"field":diff["path"][0],
                                "view":view if view in ("effective","library","local","tenant") else "other",
                                "relationship":relation})
    if groups is None:
        groups=policy_rule_groups(refresh_configuration_review(bundle))
    for group in groups:
        for location in group.get("service_definition_evidence",[]):
            for ref in location["references"]:
                if ref.get("status")!="service_schema_unqualified":
                    continue
                raw=ref.get("definition")
                if not isinstance(raw,dict):
                    continue
                body=profile_body(raw)
                record("service_definition_shapes",{"fields":sorted(body),"shape":service_shape(body),
                    "protocol_present":"protocol" in body,"protocol_token":enum_token(body.get("protocol")),
                    "alg_token":enum_token(body.get("alg-service")),
                    "port_range":port_shape(body["port-range"]) if "port-range" in body else None})
        for row in group.get("transport_evidence",[]):
            for side,key in (("source_port","source-port"),("destination_port","destination-port")):
                if row[side]["state"]=="unqualified" and isinstance(row.get("transport"),dict):
                    record("transport_clause_shapes",{"side":side,**port_shape(row["transport"].get(key))})
    return {"schema":1,"kind":"private_vendor_schema_probe","central_api_requests":0,
            "safe_to_apply":False,"review_before_sharing":True,
            **{key:[{**json.loads(shape),"observations":n} for shape,n in sorted(counter.items(),key=lambda item:(-item[1],item[0]))]
               for key,counter in counters.items()}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",required=True,type=Path)
    parser.add_argument("--snapshot")
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Output exists; choose a new filename")
    try:
        files=audit_files(args.directory)
        path=next((p for p in files if p.name==args.snapshot),None) if args.snapshot else next(iter(files),None)
        if path is None or path.is_symlink():
            raise ValueError("Capture unavailable")
        def fingerprint():
            stat=path.stat()
            return stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns
        initial=fingerprint()
        result=schema_probe(read_audit(args.directory,path.name))
        if path.is_symlink() or fingerprint()!=initial:
            raise ValueError("Capture changed")
        result["same_capture_verified"]=True
        write_private(args.output,result)
    except Exception:
        parser.error("Schema probe failed; verify the unchanged saved capture and output path")
    print("Private vendor schema probe saved. Review field names and enum tokens before sharing.")


if __name__=="__main__":
    main()
