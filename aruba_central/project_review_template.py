"""Portable review intent, never a portable configuration body or executable plan."""
from .review_manifest import reconstruct_selection,ACTIONS
from .review_dispositions import snapshot_binding

def placement_kind(recommendation):
    destination=recommendation.get("selected_destination")
    if recommendation["action"]=="remove_override":
        return "inheritance"
    if recommendation["action"]=="reuse_library":
        return "library"
    if not isinstance(destination,dict) or destination.get("kind") not in ("library","global","collection","site","group"):
        raise ValueError("Unqualified review placement")
    return destination["kind"]

def project_template(workspace,manifest):
    """Export intent categories only, without customer IDs, names or settings."""
    plan=reconstruct_selection(workspace,manifest)
    rows=plan["recommendations"]
    if not 1<=len(rows)<=30:raise ValueError("Choose one to thirty proposals")
    return {"schema":1,"kind":"portable_review_template","slots":[
        {"slot":i,"persona":r["persona"],"module":r["module"],"action":r["action"],"placement":placement_kind(r)}
        for i,r in enumerate(rows,1)]}

def validate_template(template):
    if not isinstance(template,dict) or set(template)!={"schema","kind","slots"} or type(template["schema"]) is not int or template["schema"]!=1 or template["kind"]!="portable_review_template":
        raise ValueError("Invalid review template")
    slots=template["slots"]
    if not isinstance(slots,list) or not 1<=len(slots)<=30:raise ValueError("Invalid review slots")
    from .central_tool import CONFIG_MODULES,NETWORK_PERSONAS
    for i,slot in enumerate(slots,1):
        if not isinstance(slot,dict) or set(slot)!={"slot","persona","module","action","placement"} or type(slot["slot"]) is not int or slot["slot"]!=i:
            raise ValueError("Invalid review slot")
        if not all(isinstance(slot[k],str) for k in ("persona","module","action","placement")):
            raise ValueError("Invalid review slot")
        if slot["persona"] not in NETWORK_PERSONAS or slot["module"] not in CONFIG_MODULES or slot["action"] not in ACTIONS:
            raise ValueError("Unsupported review slot")
        allowed={"remove_override":{"inheritance"},"reuse_library":{"library"},"promote_local":{"library","global","collection","site","group"}}
        if slot["placement"] not in allowed[slot["action"]]:
            raise ValueError("Invalid review placement")
    return slots

def rebind_project_template(workspace,snapshot,template,mappings,*,expected_binding=None):
    """Require one explicit target proposal/destination per slot; reconstruct all gates."""
    slots=validate_template(template)
    if not isinstance(mappings,list) or len(mappings)!=len(slots):
        raise ValueError("Map every review slot explicitly")
    selections=[]
    for i,mapping in enumerate(mappings,1):
        if not isinstance(mapping,dict) or set(mapping)!={"slot","id","destination"} or type(mapping["slot"]) is not int or mapping["slot"]!=i or not isinstance(mapping["id"],str) or not mapping["id"] or (mapping["destination"] is not None and not isinstance(mapping["destination"],str)):
            raise ValueError("Invalid explicit proposal mapping")
        selections.append({"id":mapping["id"],"destination":mapping["destination"]})
    if len({s["id"] for s in selections})!=len(selections):raise ValueError("Duplicate target proposal")
    bundle=workspace.reviewed_snapshot(snapshot)
    binding=snapshot_binding(workspace,snapshot,bundle)
    if expected_binding is not None and binding!=expected_binding:
        raise ValueError("Target snapshot changed; reopen the template mapping")
    manifest={"schema":1,"kind":"consolidation_selection","snapshot":snapshot,
              "snapshot_binding":binding,"selections":selections}
    plan=reconstruct_selection(workspace,manifest)
    actual={r["id"]:r for r in plan["recommendations"]}
    for slot,selection in zip(slots,selections):
        target=actual[selection["id"]]
        if any(target[k]!=slot[k] for k in ("persona","module","action")) or placement_kind(target)!=slot["placement"]:
            raise ValueError("Target proposal does not match review intent")
    return {"selection_manifest":plan["selection_manifest"],"validation":plan["validation"],
            "configuration_equivalence_verified":False,"safe_to_apply":False}


def template_candidate_options(template,findings,*,limit=100):
    """Offer bounded exact proposal/placement pairs, without automatic mapping."""
    if type(limit) is not int or not 1<=limit<=100:raise ValueError("Invalid option limit")
    slots=validate_template(template)
    grouped={}
    for f in findings:
        if not f.get("preview_selectable"):continue
        key=(f["persona"],f["module"],f["action"])
        if f["action"] not in ACTIONS:continue
        blocked={r["destination"] for r in f.get("blocked_destinations",[])}
        options=[]
        if f["action"]=="promote_local":
            if "library" not in blocked:options.append(("library","library","Library"))
            for p in f.get("placement_options",[]):
                if p["scope"] not in blocked:options.append((p["scope"],p["kind"],p.get("name") or p["scope"]))
        elif f["action"]=="reuse_library":
            if "library" not in blocked:options.append((None,"library","Library"))
        elif f["action"]=="remove_override":
            options.append((None,"inheritance","Retain inherited source"))
        for destination,kind,label in options:
            grouped.setdefault((*key,kind),[]).append({"id":f["id"],"destination":destination,
                "label":str(f["identity"])+" / "+label+" / "+str(f["id"])[:12]})
    result=[]
    for slot in slots:
        options=grouped.get(tuple(slot[k] for k in ("persona","module","action","placement")),[])
        options=sorted(options,key=lambda o:(o["label"],o["id"],str(o["destination"])))
        result.append({"slot":slot["slot"],"options":options[:limit],"truncated":len(options)>limit})
    return result
