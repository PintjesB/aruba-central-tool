"""Portable, declarative rule collections; no executable expressions."""
from collections import Counter
from .config_audit_rules import audit_rule,parse_path,OPERATORS,validate_expected

def validate_collection(document):
    if not isinstance(document,dict) or set(document)!={"schema","kind","name","rules"} or type(document["schema"]) is not int or document["schema"]!=1 or document["kind"]!="configuration_audit_rules":
        raise ValueError("Invalid audit rule collection")
    def text(value,limit):
        return isinstance(value,str) and 0<len(value.strip())<=limit and len(value)<=limit and not any(ord(c)<32 for c in value)
    if not text(document["name"],100) or not isinstance(document["rules"],list) or not 1<=len(document["rules"])<=50:
        raise ValueError("Choose a name and one to fifty rules")
    names=set()
    for rule in document["rules"]:
        required={"name","persona","module","field","operator","expected"}
        if not isinstance(rule,dict) or not required<=set(rule)<=required|{"scope","identity"}:
            raise ValueError("Invalid rule fields")
        if not all(text(rule[k],100) for k in ("name","persona","module")) or rule["name"] in names or rule["operator"] not in OPERATORS:
            raise ValueError("Invalid or repeated rule name or selector")
        for selector in ("scope","identity"):
            if selector in rule and not text(rule[selector],256):raise ValueError("Invalid exact rule selector")
        names.add(rule["name"])
        parse_path(rule["field"])
        validate_expected(rule["operator"],rule["expected"])
        if rule["operator"] in ("present","absent") and rule["expected"] is not None:
            raise ValueError("Presence checks require null expected value")
    return document

def evaluate_collection(bundle,document,*,row_limit=10000):
    validate_collection(document)
    if not 1<=row_limit<=50000:raise ValueError("Invalid result budget")
    remaining=row_limit
    results=[]
    for rule in document["rules"]:
        name=rule["name"]
        entry=bundle["results"].get(rule["persona"])
        scope=rule.get("scope","")
        identity=rule.get("identity","")
        if not entry or rule["module"] not in entry["modules"] or scope and not any(s["id"]==scope for s in entry["scopes"]):
            results.append({"name":name,"state":"context_unavailable","counts":{},"rows":[]})
        elif remaining<=0:
            results.append({"name":name,"state":"result_budget_exhausted","counts":{},"rows":[]})
        else:
            report=audit_rule(bundle,rule["persona"],rule["module"],rule["field"],rule["operator"],rule["expected"],limit=min(remaining,5000),scope=scope,identity=identity)
            remaining-=len(report["rows"])
            results.append({"name":name,"state":"truncated" if report["truncated"] else "reviewed",**report})
    return {"name":document["name"],"rules":results,"rule_states":dict(Counter(r["state"] for r in results)),
            "complete":False,"safe_to_apply":False}


def compose_collections(documents,name):
    """Copy exact rules; reject collisions instead of silently replacing them."""
    import json
    from copy import deepcopy
    if not isinstance(documents,list) or not 2<=len(documents)<=10:raise ValueError("Choose two to ten saved collections")
    rules=[]
    for document in documents:
        validate_collection(document)
        rules.extend(deepcopy(document["rules"]))
    result=validate_collection({"schema":1,"kind":"configuration_audit_rules","name":name,"rules":rules})
    if len(json.dumps(result,ensure_ascii=False,allow_nan=False).encode("utf-8"))>16000:raise ValueError("Combined collection too large")
    return result
