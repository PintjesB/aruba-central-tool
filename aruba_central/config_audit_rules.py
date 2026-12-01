"""Evaluate explicit customer-defined rules against captured effective bodies."""
import json
import math
import re
from collections import Counter
from .destination_review import DestinationEvidence
from .central_tool import canonical

SENSITIVE_SEGMENTS={"password","passwd","passphrase","psk","secret","clientsecret","sharedsecret","privatekey","apikey","accesstoken","refreshtoken","token","communitystring","presharedkey"}
def sensitive_key(key):
    normalized=re.sub(r"[^a-z0-9]","",key.lower())
    return normalized in SENSITIVE_SEGMENTS or any(normalized.endswith(s) for s in ("password","passphrase","privatekey","sharedsecret","presharedkey","apikey","accesstoken","refreshtoken"))

def sensitive_value(value):
    if isinstance(value,dict):return any((isinstance(k,str) and sensitive_key(k)) or sensitive_value(v) for k,v in value.items())
    if isinstance(value,list):return any(sensitive_value(v) for v in value)
    return False

MISSING=object()
NUMERIC_OPERATORS=("less_than","at_most","greater_than","at_least")
SET_OPERATORS=("one_of","none_of")
ARRAY_OPERATORS=("contains_all","contains_any")
OPERATORS=("equals","not_equals","present","absent",*NUMERIC_OPERATORS,*SET_OPERATORS,*ARRAY_OPERATORS)

def finite_number(value):
    return type(value) is int or type(value) is float and math.isfinite(value)
def validate_expected(operator,value):
    if sensitive_value(value):raise ValueError("Credential-bearing objects cannot be reused")
    if operator in NUMERIC_OPERATORS and not finite_number(value):raise ValueError("Expected a finite numeric threshold")
    if operator in (*SET_OPERATORS,*ARRAY_OPERATORS):
        if not isinstance(value,list) or not 1<=len(value)<=50:raise ValueError("Expected one to fifty allowed or excluded JSON values")
    try:encoded=json.dumps(value,allow_nan=False)
    except (TypeError,ValueError):raise ValueError("Expected finite JSON") from None
    if len(encoded)>4096:raise ValueError("Expected value too large")

def parse_path(value):
    if not isinstance(value,str) or len(value)>512:raise ValueError("Invalid path")
    parts=value.split("/")
    if not parts or len(parts)>20 or any(not p for p in parts):raise ValueError("Use slash-separated exact fields")
    return parts

def validate_audit_path(value):
    parts=parse_path(value)
    if any(sensitive_key(part) for part in parts):raise ValueError("Credential fields cannot be reviewed as literal audit rules")
    return parts

def read_path(body,path):
    for part in path:
        if isinstance(body,dict) and part in body:body=body[part]
        elif isinstance(body,list) and part.isascii() and part.isdigit() and len(part)<=6 and int(part)<len(body):body=body[int(part)]
        else:return MISSING
    return body

def audit_rule(bundle,persona,module,path,operator,value=None,*,limit=5000,scope="",identity="",_index=None,_cohort_indexes=None):
    if persona not in bundle["results"] or operator not in OPERATORS:raise ValueError("Unknown rule selection")
    if not 1<=limit<=10000:raise ValueError("Invalid limit")
    validate_expected(operator,value)
    alternatives={canonical(item) for item in value} if operator in (*SET_OPERATORS,*ARRAY_OPERATORS) else set()
    parts=validate_audit_path(path)
    index=DestinationEvidence(bundle) if _index is None else _index
    entry=bundle["results"][persona]
    devices={s["id"] for s in entry["scopes"] if s["kind"]=="device"}
    uncertain=set()
    if scope:
        from .consolidation import placement_index
        if _cohort_indexes is None:
            membership_index=placement_index(entry["scopes"])
        else:
            if persona not in _cohort_indexes:
                _cohort_indexes[persona]=placement_index(entry["scopes"])
            membership_index=_cohort_indexes[persona]
        _,scopes,_,recipients=membership_index
        if scope not in scopes or sum(s["id"]==scope for s in entry["scopes"])!=1:
            raise ValueError("Unknown or ambiguous audit cohort")
        known,unknown=recipients[scope]
        devices=set(known)
        uncertain=set(unknown)-devices
    rows=[];coverage=Counter();truncated=False
    for sid in sorted(devices):
        view=index.view(persona,sid,module)
        coverage[view.get("status","not_collected")]+=1
        if view.get("status")!="list_parsed":
            if identity:
                if len(rows)>=limit:truncated=True;break
                target=index.target(persona,sid,module,identity)
                rows.append({"scope":sid,"identity":identity,"status":"unqualified","definition_state":target["state"],"collection_state":target["collection_status"]})
            continue
        if identity and identity not in view.get("profiles",{}):
            if len(rows)>=limit:
                truncated=True;break
            target=index.target(persona,sid,module,identity)
            rows.append({"scope":sid,"identity":identity,"status":"profile_count_confirmed_absent" if target["state"]=="count_confirmed_absence" else "unqualified","definition_state":target["state"],"collection_state":target["collection_status"]})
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
            if actual is not MISSING and sensitive_value(actual):
                rows.append({"scope":sid,"identity":profile_id,"status":"credential_value_excluded"})
                continue
            if operator=="present":state="matches_rule" if actual is not MISSING else "literal_field_not_present"
            elif operator=="absent":state="matches_literal_absence" if actual is MISSING else "does_not_match_rule"
            elif actual is MISSING:state="field_unavailable"
            elif operator in ARRAY_OPERATORS:
                if not isinstance(actual,list):state="array_value_unqualified"
                else:
                    members={canonical(item) for item in actual}
                    matches=alternatives<=members if operator=="contains_all" else bool(alternatives&members)
                    state="matches_rule" if matches else "does_not_match_rule"
            elif operator in SET_OPERATORS:
                matches=canonical(actual) in alternatives
                state="matches_rule" if matches==(operator=="one_of") else "does_not_match_rule"
            elif operator in NUMERIC_OPERATORS:
                if not finite_number(actual):state="numeric_value_unqualified"
                else:
                    matches={"less_than":actual<value,"at_most":actual<=value,"greater_than":actual>value,"at_least":actual>=value}[operator]
                    state="matches_rule" if matches else "does_not_match_rule"
            else:
                equal=canonical(actual)==canonical(value)
                state="matches_rule" if equal==(operator=="equals") else "does_not_match_rule"
            row={"scope":sid,"identity":profile_id,"status":state}
            if actual is not MISSING:row["value"]=actual
            rows.append(row)
        if truncated:break
    inspected = sum(coverage.values())
    with_rows = len({row["scope"] for row in rows})
    device_evidence = {
        "inspected_collections": inspected,
        "parsed_collections": coverage["list_parsed"],
        "unparsed_collections": inspected - coverage["list_parsed"],
        "inspected_without_result_rows": inspected - with_rows,
        "selected_not_inspected": len(devices) - inspected,
    }
    return {"rows":rows,"coverage":dict(coverage),"counts":dict(Counter(r["status"] for r in rows)),
            "truncated":truncated,"selected_devices":len(devices),"uncertain_membership":len(uncertain),
            "device_evidence":device_evidence,"complete":False,"safe_to_apply":False}
