"""Literal VLAN membership evidence, without inferring forwarding or port state."""
from .advanced_review import profile_reference_observations
from .destination_review import DestinationEvidence
from .central_tool import parse_reference_ids

FAMILIES=("ethernet-interfaces","portchannels","sw-port-profiles","roles","aaa-profile","vlan-interfaces")

def correlate_members(bundle,persona,scope,vlan,monitoring):
    if parse_reference_ids(vlan)!={vlan}:raise ValueError("Invalid VLAN")
    index=DestinationEvidence(bundle)
    fields=monitoring.get("fields",{})
    reported={}
    quality={}
    for key in ("taggedPorts","untaggedPorts"):
        values=fields.get(key)
        qualified=monitoring.get("status")=="observed" and isinstance(values,list) and all(isinstance(v,str) and v.strip() for v in values)
        quality[key]="literal_names_observed" if qualified else "unqualified"
        if qualified:
            for name in values:reported.setdefault(name,[]).append(key)
    configured=[]
    collections={}
    objects={}
    for module in FAMILIES:
        view=index.view(persona,scope,module)
        collections[module]={"status":view.get("status","not_collected"),"count_confirmed":view.get("count_confirmed") is True}
        if view.get("status")!="list_parsed":continue
        for identity in view.get("profiles",{}):
            evidence=index.target(persona,scope,module,identity)
            if evidence["state"]!="definition_observed":continue
            refs=list(profile_reference_observations(module,identity,evidence["body"],{},known_ids={vlan}))
            paths=[p for target,value,p in refs if target=="layer2-vlan" and (value==vlan or isinstance(value,tuple) and any(lo<=int(vlan)<=hi for lo,hi in value))]
            links=[{"module":target,"identity":value,"path":p,"state":index.target(persona,scope,target,value)["state"]}
                   for target,value,p in refs if target in ("sw-port-profiles","portchannels","aaa-profile","roles") and isinstance(value,str)]
            row={"module":module,"identity":identity,"vlan_reference_paths":paths,"profile_links":links}
            if module in ("ethernet-interfaces","portchannels"):objects.setdefault(identity,[]).append(row)
            if paths:configured.append(row)
    rows=[]
    names=set(reported)|{r["identity"] for r in configured if r["module"] in ("ethernet-interfaces","portchannels")}
    for name in sorted(names):
        matches=objects.get(name,[])
        state=("ambiguous_identity" if len(matches)>1 else "reported_without_exact_config_identity" if not matches else
               "configured_reference_and_reported" if name in reported and matches[0]["vlan_reference_paths"] else
               "reported_without_literal_vlan_reference" if name in reported else
               "configured_reference_not_reported" if all(v=="literal_names_observed" for v in quality.values()) and monitoring.get("may_be_truncated") is False else
               "monitoring_unqualified")
        rows.append({"identity":name,"state":state,"reported_membership":reported.get(name,[]),"configuration":matches})
    return {"vlan":vlan,"monitoring_status":monitoring.get("status"),"monitoring_field_quality":quality,
            "monitoring_may_be_truncated":monitoring.get("may_be_truncated"),"collections":collections,
            "interface_evidence":rows,"configured_references":configured,"forwarding_verified":False,"safe_to_apply":False}

def fresh_correlation(persona,scope,vlan,records,monitoring):
    # Deliberately never combine older captured profiles with new monitoring.
    modules={r["module"]:{"scope_results":[{"scope":scope,"effective_view":{
        "status":r["effective"]["after_status"],"count_confirmed":r["effective"]["count_confirmed"],
        "profiles":r["effective"]["fresh_profiles"]}}]} for r in records}
    bundle={"results":{persona:{"scopes":[{"id":scope,"kind":"device"}],"modules":modules}}}
    return correlate_members(bundle,persona,scope,vlan,monitoring)
