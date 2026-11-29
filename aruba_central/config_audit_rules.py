"""Evaluate explicit customer-defined rules against captured effective bodies."""
import json
from collections import Counter
from .destination_review import DestinationEvidence
from .central_tool import canonical

MISSING=object()
OPERATORS=("equals","not_equals","present","absent")
def parse_path(value):
    if not isinstance(value,str) or len(value)>512:raise ValueError("Invalid path")
    parts=value.split("/")
    if not parts or len(parts)>20 or any(not p for p in parts):raise ValueError("Use slash-separated exact fields")
    return parts

def read_path(body,path):
    for part in path:
        if isinstance(body,dict) and part in body:body=body[part]
        elif isinstance(body,list) and part.isascii() and part.isdigit() and len(part)<=6 and int(part)<len(body):body=body[int(part)]
        else:return MISSING
    return body

def audit_rule(bundle,persona,module,path,operator,value=None,*,limit=5000,scope="",identity=""):
    if persona not in bundle["results"] or operator not in OPERATORS:raise ValueError("Unknown rule selection")
    if not 1<=limit<=10000:raise ValueError("Invalid limit")
    parts=parse_path(path)
    index=DestinationEvidence(bundle)
    entry=bundle["results"][persona]
    devices={s["id"] for s in entry["scopes"] if s["kind"]=="device"}
    uncertain=set()
    if scope:
        from .consolidation import placement_index
        _,scopes,_,recipients=placement_index(entry["scopes"])
        if scope not in scopes:raise ValueError("Unknown audit cohort")
        known,unknown=recipients[scope]
        devices=set(known)
        uncertain=set(unknown)-devices
    rows=[];coverage=Counter();truncated=False
    for sid in sorted(devices):
        view=index.view(persona,sid,module)
        coverage[view.get("status","not_collected")]+=1
        if view.get("status")!="list_parsed":continue
        if identity and identity not in view.get("profiles",{}):
            if len(rows)>=limit:
                truncated=True;break
            target=index.target(persona,sid,module,identity)
            rows.append({"scope":sid,"identity":identity,"status":"profile_count_confirmed_absent" if target["state"]=="count_confirmed_absence" else "unqualified"})
            continue
        for profile_id in ([identity] if identity else sorted(view.get("profiles",{}))):
            if len(rows)>=limit:
                truncated=True
                break
            target=index.target(persona,sid,module,profile_id)
            if target["state"]!="definition_observed":
                rows.append({"scope":sid,"identity":profile_id,"status":"unqualified"})
                continue
            actual=read_path(target["body"],parts)
            if operator=="present":state="matches_rule" if actual is not MISSING else "literal_field_not_present"
            elif operator=="absent":state="matches_literal_absence" if actual is MISSING else "does_not_match_rule"
            elif actual is MISSING:state="field_unavailable"
            else:
                equal=canonical(actual)==canonical(value)
                state="matches_rule" if equal==(operator=="equals") else "does_not_match_rule"
            row={"scope":sid,"identity":profile_id,"status":state}
            if actual is not MISSING:row["value"]=actual
            rows.append(row)
        if truncated:break
    return {"rows":rows,"coverage":dict(coverage),"counts":dict(Counter(r["status"] for r in rows)),
            "truncated":truncated,"selected_devices":len(devices),"uncertain_membership":len(uncertain),"complete":False,"safe_to_apply":False}
