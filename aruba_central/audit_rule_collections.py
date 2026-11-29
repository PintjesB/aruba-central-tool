"""Portable, declarative rule collections; no executable expressions."""
import json
from collections import Counter
from .config_audit_rules import audit_rule,parse_path,OPERATORS,NUMERIC_OPERATORS,finite_number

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
        try:encoded=json.dumps(rule["expected"],allow_nan=False)
        except (TypeError,ValueError):raise ValueError("Expected value must be finite JSON") from None
        if len(encoded)>4096:raise ValueError("Expected value too large")
        if rule["operator"] in NUMERIC_OPERATORS and not finite_number(rule["expected"]):raise ValueError("Expected a finite numeric threshold")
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
