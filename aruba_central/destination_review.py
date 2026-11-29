"""Captured destination compatibility, not migration execution or simulation."""
from collections import Counter, defaultdict
from .central_tool import canonical, parse_reference_ids
from .advanced_review import profile_reference_observations
from .dependency_evidence import reference_semantics
from .standard_evidence import collection_count_qualified, conflicting_profiles


class DestinationEvidence:
    """Index exact collection contexts once for a selected plan."""
    def __init__(self,bundle):
        self.bundle=bundle
        self.views=defaultdict(list)
        self.scopes=defaultdict(list)
        self.library=(bundle.get("library") or {}).get("modules",{})
        self.direct=(bundle.get("keyed_profile_details") or {}).get("profiles",{})
        self.cache={}
        for persona,entry in bundle["results"].items():
            for scope in entry["scopes"]:
                self.scopes[persona,str(scope["id"])].append(scope)
            for module,data in entry["modules"].items():
                for row in data.get("scope_results",[]):
                    self.views[persona,str(row["scope"]),module].append(row.get("effective_view",{}))

    def view(self,persona,scope,module):
        if persona=="Library":
            return self.library.get(module,{})
        if len(self.scopes[persona,scope])!=1:
            return {"status":"ambiguous_scope" if self.scopes[persona,scope] else "scope_unverified"}
        records=self.views[persona,scope,module]
        return records[0] if len(records)==1 else {"status":"ambiguous_collection"} if records else {}

    def target(self,persona,scope,module,identity):
        key=persona,scope,module,identity
        if key in self.cache:
            return self.cache[key]
        view=self.view(persona,scope,module)
        side="library" if persona=="Library" else "effective"
        raw=view.get("profiles",{}).get(identity) if view.get("status")=="list_parsed" else None
        conflict=conflicting_profiles(self.bundle,persona,module,scope,view,{identity},side=side)
        direct=self.direct.get(persona,{}).get(scope,{}).get(module,{}).get(identity,{}).get(side,{})
        if view.get("status") in ("ambiguous_scope","ambiguous_collection"):
            state=view["status"]
        elif identity in conflict:
            state="individual_evidence_conflict"
        elif isinstance(raw,dict):
            state="definition_observed"
        elif direct.get("status")=="identity_observed" and isinstance(direct.get("profile"),dict):
            state="individual_only"
        elif identity not in view.get("profiles",{}) and collection_count_qualified(view):
            state="count_confirmed_absence"
        else:
            state="unqualified"
        result={"state":state,"collection_status":view.get("status","not_collected"),
                "count_confirmed":collection_count_qualified(view),"individual_status":direct.get("status","not_collected")}
        from .central_tool import profile_body
        if isinstance(raw,dict):
            result["body"]=profile_body(raw)
            result["collection_annotations"]=raw.get("@")
        if direct.get("status")=="identity_observed" and isinstance(direct.get("profile"),dict):
            result["individual_body"]=profile_body(direct["profile"])
            result["individual_annotations"]=direct.get("annotations")
        result["collection_qualification"]={key:view[key] for key in ("pagination_status","http_error","rejected_rows") if key in view}
        result["individual_qualification"]={key:direct[key] for key in ("http_error","identity_format","missing_identity_fields") if key in direct}
        if identity in conflict:
            result["conflict"]=conflict[identity]
        self.cache[key]=result
        return result


def destination_prerequisite_review(bundle,finding,destination,recipients,*,index=None,limit=5000):
    """Review the proposed body, not every existing body with the same name.

    Scope and recipient observations are separate. VLAN selection/allowed
    sets are evidence, not a requirement that every member be provisioned.
    A missing definition in Library is not proof of missing device config.
    No observed identity establishes future applicability or safe deployment.
    """
    evidence=DestinationEvidence(bundle) if index is None else index
    body=finding.get("local")
    module,identity,persona=(finding[k] for k in ("module","identity","persona"))
    contexts={}
    def add(function,sid,kind,known=True):
        key=(function,str(sid))
        row=contexts.setdefault(key,{"persona":function,"scope":str(sid),"roles":set(),"membership_known":True})
        row["roles"].add(kind)
        row["membership_known"] &= known
    if destination and destination.get("kind")=="library":
        add("Library","","destination_definition")
    elif destination and destination.get("scope") is not None:
        add(persona,destination["scope"],"destination_scope")
    for kind,rows in (("source_recipient",recipients.get("known",[])),("uncertain_recipient",recipients.get("unknown",[]))):
        for row in rows:
            add(persona,row["scope"],kind,kind!="uncertain_recipient")
    if destination:
        for kind in ("intended_devices","additional_devices","unknown_membership"):
            for row in destination.get(kind,[]):
                add(persona,row["scope"],kind,kind!="unknown_membership")
    rows=[]
    truncated=False
    counts=Counter()
    if isinstance(body,dict):
        for (function,sid),context in sorted(contexts.items()):
            vlan_view=evidence.view(function,sid,"layer2-vlan")
            vlans={key:raw for key,raw in vlan_view.get("profiles",{}).items()
                   if isinstance(raw,dict) and parse_reference_ids(key)=={key}} if vlan_view.get("status")=="list_parsed" else {}
            # Keep large explicitly classified sets compact; named literal
            # targets and observed VLAN members remain independently reviewable.
            references=profile_reference_observations(module,identity,body,vlans,known_ids=set(vlans))
            seen=set()
            for target_module,target,path in references:
                key=canonical([target_module,target,path])
                if key in seen:
                    continue
                seen.add(key)
                if len(rows)>=limit:
                    truncated=True
                    break
                semantics=reference_semantics({"source_module":module,"target_module":target_module,"path":path})
                row={**context,"roles":sorted(context["roles"]),"target_module":target_module,
                     "target":target if isinstance(target,str) else None,"path":list(path),
                     "reference_semantics":semantics}
                if isinstance(target,tuple):
                    row["target_member_ranges"]=[list(pair) for pair in target]
                    row["target_member_count"]=sum(high-low+1 for low,high in target)
                    row["status"]="set_members_require_review"
                elif target is None:
                    row["status"]="reference_unqualified"
                else:
                    target_evidence=evidence.target(function,sid,target_module,target)
                    row["target_evidence"]=target_evidence
                    state=target_evidence["state"]
                    row["status"]=("membership_unverified" if not context["membership_known"] else
                                  "definition_observed" if state=="definition_observed" else
                                  "set_member_not_observed" if state=="count_confirmed_absence" and semantics!="direct_or_unclassified" else
                                  "destination_definition_not_observed" if state=="count_confirmed_absence" and function=="Library" else
                                  "configured_target_not_observed" if state=="count_confirmed_absence" else "target_unqualified")
                counts[row["status"]]+=1
                rows.append(row)
            if truncated:
                break
    from .destination_transitive import transitive_destination_review
    transitive=transitive_destination_review(evidence,rows,limit=limit)
    return {"references":rows,"counts":dict(counts),"contexts":len(contexts),
            "transitive_prerequisites":transitive,
            "context_observations":[{**context,"roles":sorted(context["roles"])} for _,context in sorted(contexts.items())],
            "proposed_body_observed":isinstance(body,dict),"truncated":truncated or transitive["truncated"],
            "complete":False,"safe_to_apply":False}


def destination_options_review(bundle,finding,*,option_limit=12,reference_limit=1000):
    """Bounded, lazy inspector summaries for available review destinations."""
    if not finding.get("preview_selectable"):
        return {"options":[],"truncated":False}
    action=finding["action"]
    candidates=[]
    if action in ("promote_local","reuse_library") and not any(
            row.get("destination")=="library" for row in finding.get("blocked_destinations",[])):
        candidates.append(("Library",{"kind":"library"}))
    if action=="promote_local":
        candidates.extend((row.get("name") or row["scope"],row) for row in finding.get("placement_options",[]))
    if action=="remove_override":
        candidates.append(("Retained effective configuration",None))
    index=DestinationEvidence(bundle)
    options=[]
    for label,destination in candidates[:option_limit]:
        review=destination_prerequisite_review(bundle,finding,destination,finding["recipient_evidence"],
                                               index=index,limit=reference_limit)
        problems=[row for row in review["references"] if row["status"]!="definition_observed"]
        options.append({"label":label,"destination":destination,"contexts":review["contexts"],
                        "counts":review["counts"],"examples":problems[:10],
                        "truncated":review["truncated"],"additional_examples":max(0,len(problems)-10)})
    return {"options":options,"truncated":len(candidates)>option_limit}


def destination_changes(before,after,*,limit=20):
    """Compare exact context/field/target keys; changed bodies remain visible
    even when both sides have the same positive qualification state."""
    def index(report):
        grouped=defaultdict(list)
        for row in report["references"]:
            key=canonical([row["persona"],row["scope"],row["target_module"],
                           row["path"],row.get("target"),row.get("target_member_ranges")])
            grouped[key].append(row)
        return grouped
    old,new=index(before),index(after)
    rows=[]
    total=0
    for key in sorted(old.keys()|new.keys()):
        a,b=old.get(key,[]),new.get(key,[])
        if sorted(map(canonical,a))==sorted(map(canonical,b)):
            continue
        total+=1
        if len(rows)>=limit:
            continue
        exemplar=(a or b)[0]
        def state(values):
            if not values:
                return "not_in_review"
            if len(values)!=1:
                return "ambiguous_observations"
            return values[0]["status"]
        left,right=state(a),state(b)
        rows.append({**{k:exemplar[k] for k in ("persona","scope","target_module","target","path")},
                     "before_status":left,"after_status":right if left!=right else right+" (evidence changed)",
                     "before":a,"after":b})
    def contexts(report):
        return {(r["persona"],r["scope"]):r for r in report.get("context_observations",[])}
    left,right=contexts(before),contexts(after)
    context_changes=[]
    context_total=0
    for key in sorted(left.keys()|right.keys()):
        a,b=left.get(key),right.get(key)
        if a==b:
            continue
        context_total+=1
        if len(context_changes)<limit:
            context_changes.append({"persona":key[0],"scope":key[1],"before":a,"after":b})
    def downstream(report):
        grouped=defaultdict(list)
        for row in report.get("transitive_prerequisites",{}).get("rows",[]):
            key=canonical([row["persona"],row["scope"],row["source_module"],row["source"],
                           row["target_module"],row["path"],row.get("target"),row.get("target_member_ranges")])
            grouped[key].append(row)
        return grouped
    left,right=downstream(before),downstream(after)
    downstream_rows=[]
    downstream_total=0
    for key in sorted(left.keys()|right.keys()):
        a,b=left.get(key,[]),right.get(key,[])
        if sorted(map(canonical,a))==sorted(map(canonical,b)):
            continue
        downstream_total+=1
        if len(downstream_rows)>=limit:
            continue
        exemplar=(a or b)[0]
        def state(values):
            return "not_in_review" if not values else "ambiguous_observations" if len(values)!=1 else values[0]["status"]
        x,y=state(a),state(b)
        downstream_rows.append({**{k:exemplar[k] for k in ("persona","scope","source_module","source","target_module","target","path")},
                                "before_status":x,"after_status":y if x!=y else y+" (evidence changed)","before":a,"after":b})
    return {"total":total,"rows":rows,"context_total":context_total,"context_changes":context_changes,
            "downstream_total":downstream_total,"downstream_changes":downstream_rows,
            "downstream_truncated":downstream_total>len(downstream_rows),
            "context_truncated":context_total>len(context_changes),
            "truncated":total>len(rows) or before["truncated"] or after["truncated"]}
