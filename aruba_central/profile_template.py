"""Explicitly selected captured fields become reusable literal audit checks."""
import json,re

SENSITIVE_SEGMENTS={"password","passwd","passphrase","psk","secret","clientsecret","sharedsecret","privatekey","apikey","accesstoken","refreshtoken","token","communitystring","presharedkey"}
def sensitive_key(key):
    normalized=re.sub(r"[^a-z0-9]","",key.lower())
    return normalized in SENSITIVE_SEGMENTS or any(normalized.endswith(s) for s in ("password","passphrase","privatekey","sharedsecret","presharedkey","apikey","accesstoken","refreshtoken"))

def sensitive_value(value):
    if isinstance(value,dict):return any(sensitive_key(k) or sensitive_value(v) for k,v in value.items())
    if isinstance(value,list):return any(sensitive_value(v) for v in value)
    return False
from .destination_review import DestinationEvidence
from .config_audit_rules import parse_path,read_path,MISSING
from .audit_rule_collections import validate_collection

def profile_template(bundle,source_persona,source_scope,module,identity,fields,target_persona,*,cohort="",name="Profile field review",target_identity=None):
    if target_persona not in bundle["results"] or module not in bundle["results"][target_persona]["modules"]:
        raise ValueError("Choose a captured target function and family")
    if source_persona=="Library":
        if source_scope:raise ValueError("Library has no device scope")
    elif source_persona not in bundle["results"] or not source_scope:
        raise ValueError("Choose an exact source context")
    if not isinstance(fields,list) or not 1<=len(fields)<=30 or len(set(fields))!=len(fields):
        raise ValueError("Select one to thirty distinct field paths")
    if not isinstance(identity,str) or not identity or len(identity)>256:
        raise ValueError("Choose an exact profile identity")
    target_identity=identity if target_identity is None else target_identity
    if not isinstance(target_identity,str) or not target_identity.strip() or len(target_identity)>256:raise ValueError("Choose an exact target identity")
    entry=bundle["results"][target_persona]
    if cohort and sum(s["id"]==cohort for s in entry["scopes"])!=1:
        raise ValueError("Unknown or ambiguous target cohort")
    source=DestinationEvidence(bundle).target(source_persona,source_scope,module,identity)
    if source["state"]!="definition_observed":raise ValueError("Source definition is not qualified")
    rules=[]
    for i,path in enumerate(fields,1):
        parts=parse_path(path)
        if any(sensitive_key(p) for p in parts):raise ValueError("Credential fields cannot be reused")
        value=read_path(source["body"],parts)
        if value is not MISSING and sensitive_value(value):raise ValueError("Credential-bearing objects cannot be reused")
        if value is MISSING:raise ValueError("Selected source field was not returned: "+path)
        rule={"name":f"Field {i}: "+path[:85],"persona":target_persona,"module":module,"identity":target_identity,"field":path,"operator":"equals","expected":value}
        if cohort:rule["scope"]=cohort
        rules.append(rule)
    document=validate_collection({"schema":1,"kind":"configuration_audit_rules","name":name,"rules":rules})
    if len(json.dumps(document,ensure_ascii=False,allow_nan=False).encode("utf-8"))>16000:
        raise ValueError("Template exceeds reusable collection limit")
    return document


def template_field_choices(bundle,persona,scope,module,identity,*,limit=200):
    if type(limit) is not int or not 1<=limit<=500:raise ValueError("Invalid field limit")
    target=DestinationEvidence(bundle).target(persona,scope,module,identity)
    if target["state"]!="definition_observed":
        return {"state":target["state"],"paths":[],"truncated":False}
    paths=[];truncated=False
    def visit(value,parts):
        nonlocal truncated
        if len(paths)>=limit:
            truncated=True;return
        if len(parts)>20:return
        if parts and len("/".join(parts))>512:return
        if isinstance(value,dict) and value:
            for key,child in sorted(value.items()):
                if not isinstance(key,str) or not key or "/" in key or any(ord(c)<32 for c in key):continue
                if sensitive_key(key):continue
                visit(child,parts+[key])
                if truncated:break
        elif parts and not sensitive_value(value):
            paths.append("/".join(parts))
    visit(target["body"],[])
    return {"state":target["state"],"paths":paths,"truncated":truncated}
