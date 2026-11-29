"""Review reusable literal field candidates from explicitly selected ports."""
from .advanced_review import PORT_FIELDS,PORT_TOPOLOGY,PORT_IDENTITY
from .central_tool import canonical
from .destination_review import DestinationEvidence,destination_prerequisite_review

def design_port_profile(bundle,persona,ports,fields):
    if persona not in bundle["results"] or not 2<=len(ports)<=50 or len(set(ports))!=len(ports):
        raise ValueError("Select two to fifty distinct captured ports")
    if not fields or set(fields)-PORT_FIELDS or "routing" in fields:
        raise ValueError("Select explicit supported shared field candidates")
    devices={s["id"] for s in bundle["results"][persona]["scopes"] if s["kind"]=="device"}
    evidence=DestinationEvidence(bundle)
    rows=[]
    for sid,identity in ports:
        if sid not in devices:raise ValueError("Unknown captured device")
        target=evidence.target(persona,sid,"ethernet-interfaces",identity)
        body=target.get("body",{})
        protected=body.get("routing") is True or bool(set(body)&PORT_TOPOLOGY)
        rows.append({"scope":sid,"port":identity,"state":"topology_review_required" if protected else target["state"],
                     "body":body,
                     "selected_fields":{k:body[k] for k in fields if k in body}})
    candidate={}
    reviews=[]
    for field in sorted(set(fields)):
        values=[r["selected_fields"][field] for r in rows if field in r["selected_fields"] and r["state"]=="definition_observed"]
        if len(values)!=len(rows):state="unqualified_or_missing"
        elif len({canonical(v) for v in values})!=1:state="different_values"
        else:
            state="identical_literal_field"
            candidate[field]=values[0]
        reviews.append({"field":field,"state":state,"observations":len(values)})
    for row in rows:
        row["retained_fields"]={k:v for k,v in row["body"].items() if k not in candidate}
    finding={"persona":persona,"module":"sw-port-profiles","identity":"review-candidate","local":candidate}
    recipient={"known":[{"scope":sid} for sid in sorted({p[0] for p in ports})],"unknown":[]}
    dependencies=destination_prerequisite_review(bundle,finding,{"kind":"library"},recipient,index=evidence,limit=500)
    return {"ports":rows,"fields":reviews,"candidate_fields":candidate,"dependencies":dependencies,
            "complete":False,"safe_to_apply":False}


def port_choices(bundle,persona,scope,*,keyword="",limit=100):
    if persona not in bundle["results"] or len(keyword)>128 or type(limit) is not int or not 1<=limit<=200:raise ValueError("Invalid port search")
    entry=bundle["results"][persona]
    scopes=[s for s in entry["scopes"] if s["id"]==scope]
    if len(scopes)!=1 or scopes[0]["kind"]!="device":raise ValueError("Choose a unique captured device")
    index=DestinationEvidence(bundle)
    view=index.view(persona,scope,"ethernet-interfaces")
    matches=[]
    if view.get("status")=="list_parsed":
        for identity in sorted(view.get("profiles",{})):
            if keyword.casefold() not in identity.casefold():continue
            observation=index.target(persona,scope,"ethernet-interfaces",identity)
            body=observation.get("body",{})
            state="topology_review_required" if body.get("routing") is True or bool(set(body)&PORT_TOPOLOGY) else observation["state"]
            matches.append({"identity":identity,"state":state})
    return {"rows":matches[:limit],"total":len(matches),"collection_state":view.get("status","not_collected"),"truncated":len(matches)>limit,"safe_to_apply":False}


def review_port_template(bundle,persona,ports,template):
    import json
    from collections import Counter
    if not isinstance(template,dict) or not template or set(template)-(PORT_FIELDS-{"routing"}):
        raise ValueError("Use explicit supported top-level port fields")
    try:payload=json.dumps(template,allow_nan=False,ensure_ascii=False)
    except (ValueError,TypeError):raise ValueError("Invalid literal template") from None
    if len(payload.encode("utf-8"))>4096:raise ValueError("Template too large")
    design=design_port_profile(bundle,persona,ports,template.keys())
    rows=[]
    for port in design["ports"]:
        for field,expected in sorted(template.items()):
            state=port["state"]
            actual=port["selected_fields"]
            if state=="definition_observed":
                state="field_unavailable" if field not in actual else "literal_match" if canonical(actual[field])==canonical(expected) else "literal_difference"
            row={"scope":port["scope"],"port":port["port"],"field":field,"expected":expected,"state":state}
            if field in actual:row["observed"]=actual[field]
            rows.append(row)
    finding={"persona":persona,"module":"sw-port-profiles","identity":"review-template","local":template}
    recipients={"known":[{"scope":sid} for sid in sorted({p[0] for p in ports})],"unknown":[]}
    dependencies=destination_prerequisite_review(bundle,finding,{"kind":"library"},recipients,limit=500)
    return {"template":template,"rows":rows,"counts":dict(Counter(row["state"] for row in rows)),"dependencies":dependencies,"complete":False,"safe_to_apply":False}
