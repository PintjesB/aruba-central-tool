"""Offline NAC enforcement response shape qualification.

No API calls, policy names, arbitrary field names, attribute values, identifiers
or registration rows are exported. Counts describe captured structure only.
"""
import argparse
from collections import Counter
from pathlib import Path
from .nac_authorization import nac_collection,enforcement_attributes
from .standard_evidence import collection_count_qualified
from .central_tool import write_private

MISSING=object()
PROFILE_KEYS=("radius-profile","enforcement-profile","enf-profile","action","name","id","profile-id","policy-id","type","enable","@")
RADIUS_KEYS=("defined-attr","custom-attr","radius-attr","attribute","attributes","vendor-attr","name","id","action","@")
ATTRIBUTE_KEYS=("attr-name","custom-attr-name","value","name","type","vendor-id","vendor-name","operator","@")
METADATA_KEYS=("total","count","offset","limit","count_objects_in_module","next")

def kind(value):
    if value is MISSING:return "missing"
    return {type(None):"null",dict:"object",list:"list",str:"string",int:"integer",float:"number",bool:"boolean"}.get(type(value),"other")

def key_counts(obj,known,counts,prefix):
    if not isinstance(obj,dict):return
    for key in known:
        if key in obj:counts[prefix+key+":"+kind(obj[key])]+=1
    counts[prefix+"other_fields"]+=len(set(obj)-set(known))

def shape(value,counts):
    counts["container:"+kind(value)]+=1
    if value is MISSING:
        counts["parser_unqualified"]+=1
        return
    # Inspect both single-object and list forms without qualifying alternatives.
    profiles=value if isinstance(value,list) else [value]
    for profile in profiles:
        counts["profile:"+kind(profile)]+=1
        key_counts(profile,PROFILE_KEYS,counts,"profile_field:")
        if not isinstance(profile,dict):continue
        radius=profile.get("radius-profile",MISSING)
        counts["radius:"+kind(radius)]+=1
        for r in radius if isinstance(radius,list) else [radius]:
            if not isinstance(r,dict):continue
            key_counts(r,RADIUS_KEYS,counts,"radius_field:")
            for attr in ("defined-attr","custom-attr"):
                values=r.get(attr,MISSING)
                counts[attr+":"+kind(values)]+=1
                for item in values if isinstance(values,list) else [values]:
                    if item is MISSING:continue
                    counts[attr+"_item:"+kind(item)]+=1
                    key_counts(item,ATTRIBUTE_KEYS,counts,attr+"_field:")
                    if isinstance(item,dict):
                        name=item.get("attr-name" if attr=="defined-attr" else "custom-attr-name")
                        if name in ("ATTR_SSID","ATTR_VLAN_ID","ATTR_ARUBA_ROLE","ATTR_VLAN_NAME","ATTR_POLICY_ACTION","ATTR_REAUTH_TIMER","Aruba-User-Role"):counts["known_attribute:"+name]+=1
    attributes,gaps=enforcement_attributes(value)
    counts["parser_qualified" if not gaps else "parser_unqualified"]+=1
    counts["extracted_attributes"]+=len(attributes)
    counts["partial_attribute_occurrences"]+=bool(attributes and gaps)
    counts["fully_qualified_attribute_occurrences"]+=bool(attributes and not gaps)

def anonymous_enforcement_shape(bundle):
    view=nac_collection(bundle,"authz-policies")
    profiles=view.get("profiles",{}) if view.get("status")=="list_parsed" else {}
    default,rule,metadata=Counter(),Counter(),Counter()
    rules=Counter()
    raw=view.get("raw")
    if isinstance(raw,dict):
        key_counts(raw.get("metadata"),METADATA_KEYS,metadata,"")
    for profile in profiles.values():
        if not isinstance(profile,dict):
            rules["invalid_policy"]+=1
            continue
        shape(profile.get("default-enf-profile",MISSING),default)
        items=profile.get("rule",MISSING)
        rules["container:"+kind(items)]+=1
        if isinstance(items,list):
            for item in items:
                rules["row:"+kind(item)]+=1
                if isinstance(item,dict):shape(item.get("enf-profile",MISSING),rule)
    status=view.get("status")
    return {"schema":1,"kind":"anonymous_nac_enforcement_shape","central_mutations":0,"logical_get_attempts":0,
            "capture_status":status if status in ("list_parsed","empty_object","not_collected","count_mismatch","schema_unresolved","request_rejected","read_failed","identity_unresolved") else "other",
            "count_confirmed":collection_count_qualified(view),"observed_policies":len(profiles),
            "raw_object_available":isinstance(raw,dict),"metadata_shapes":dict(metadata),
            "default_shapes":dict(default),"rule_shapes":dict(rule),"rule_containers":dict(rules),
            "authorization_decision_verified":False,"safe_to_apply":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--snapshot")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():parser.error("Choose a new output")
    from .config_app import Workspace,audit_files
    try:
        files=audit_files(args.directory)
        if not files:raise ValueError("No snapshot")
        workspace=Workspace(args.directory)
        bundle=workspace.reviewed_snapshot(args.snapshot or files[0].name)
        write_private(args.output,anonymous_enforcement_shape(bundle))
    except (ValueError,KeyError,TypeError,OSError,RuntimeError):
        parser.exit(1,"Offline NAC shape diagnostic blocked; check workspace and output.\n")
    print("Anonymous offline NAC shape diagnostic saved. No Central requests.")
    return 0

if __name__=="__main__":raise SystemExit(main())
