"""Exact profile evidence for captured-plan revalidation."""
from .central_tool import canonical, profile_body, health_serial
from .inheritance_review import ATOMIC
from .standard_evidence import collection_count_qualified


def profile_evidence(bundle, persona, module, identity, library_destination):
    """Preserve exact body, read qualification and source evidence.

    Include all same-function scopes, and observed other functions for a
    Library destination. Atomic modules require comparison of all identities.
    This does not infer applicability for an uncollected function.
    """
    result = {}
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {})
    def observe(function, sid, side, view):
        profiles = view.get("profiles", {}) if view.get("status") == "list_parsed" else {}
        reads = direct.get(function, {}).get(str(sid), {}).get(module, {})
        ids = set(profiles) | set(reads) if module in ATOMIC and function != "Library" else {identity}
        selected = {}
        for key in sorted(ids):
            body = profiles.get(key)
            read = reads.get(key, {}).get(side, {})
            evidence = {"collection": {"body":profile_body(body), "annotations":body.get("@")} if isinstance(body,dict) else None,
                        "individual_status":read.get("status","not_collected"),
                        "individual_qualification":{key:read[key] for key in ("http_error","identity_format","missing_identity_fields") if key in read}}
            if read.get("status") == "identity_observed" and isinstance(read.get("profile"),dict):
                evidence["individual_body"] = profile_body(read["profile"])
                evidence["individual_annotations"] = read.get("annotations")
            selected[key] = evidence
        return {"read_status":view.get("status","not_collected"),
                "count_confirmed":collection_count_qualified(view),
                "pagination_status":view.get("pagination_status"),
                "collection_qualification":{key:view[key] for key in ("http_error","rejected_rows","count_mismatch") if key in view},
                "profiles":selected}
    for function, entry in sorted(bundle["results"].items()):
        if function != persona and (not library_destination or module not in entry.get("modules",{})):
            continue
        views = {}
        for row in entry.get("modules",{}).get(module,{}).get("scope_results",[]):
            views.setdefault(str(row["scope"]),[]).append(row)
        from collections import defaultdict
        scopes=defaultdict(list)
        for scope in entry.get("scopes",[]):
            scopes[str(scope["id"])].append({"kind":scope["kind"],
                "serial":health_serial(scope.get("metadata")) if scope["kind"]=="device" else None,
                "membership": {key:(scope.get("metadata") or {})[key] for key in
                    ("id","siteId","deviceGroupId","collectionId","deviceFunction","model","firmwareVersion","isProvisioned","deployment")
                    if key in (scope.get("metadata") or {})}})
        for sid,scope_observations in scopes.items():
            rows = views.get(sid,[])
            result[function,sid,"scope"] = (scope_observations[0] if len(scope_observations)==1 else
                {"kind":"ambiguous_scope","observations":sorted(scope_observations,key=canonical)})
            for side in ("local","effective"):
                if len(rows) > 1:
                    result[function,sid,side] = {"read_status":"ambiguous_collection","count_confirmed":False,
                        "observations":sorted((observe(function,sid,side,row.get(side+"_view",{})) for row in rows),key=canonical)}
                else:
                    result[function,sid,side] = observe(function,sid,side,rows[0].get(side+"_view",{}) if rows else {})
    if library_destination:
        result["Library","","library"] = observe("Library","","library",(bundle.get("library") or {}).get("modules",{}).get(module,{}))
    return result


def compare_profile_evidence(before,after,persona,module,identity,library_destination):
    a = profile_evidence(before,persona,module,identity,library_destination)
    b = profile_evidence(after,persona,module,identity,library_destination)
    changes = []
    for function,sid,side in sorted(a.keys()|b.keys()):
        old,new = a.get((function,sid,side)),b.get((function,sid,side))
        if canonical(old) != canonical(new):
            changes.append({"persona":function,"scope":sid,"view":side,"before":old,"after":new})
    return changes


def compare_prerequisite_evidence(before,after,proposal,library_destination):
    """Compare captured target definitions, not just unchanged graph edges."""
    review=proposal["dependency_review"]
    targets=set()
    refs=list(review["dependencies"])
    if library_destination:
        refs.extend(review.get("other_function_dependencies",[]))
    for ref in refs:
        if ref["target"] is None:
            continue
        function=proposal["persona"] if ref["persona"]=="Library" else ref["persona"]
        if function not in before["results"] and function not in after["results"]:
            continue
        targets.add((function,ref["target_module"],ref["target"],
                     library_destination or ref["persona"]=="Library"))
    changes=[]
    for function,module,identity,include_library in sorted(targets):
        observations=compare_profile_evidence(before,after,function,module,identity,include_library)
        if observations:
            changes.append({"persona":function,"module":module,"identity":identity,"observations":observations})
    return {"target_contexts_checked":len(targets),"changes":changes}


def prerequisite_index(references):
    """Index source identities per exact effective or Library context."""
    from collections import defaultdict
    index=defaultdict(lambda:defaultdict(list))
    for ref in references:
        view=ref.get("source_view","effective")
        if view not in ("effective","library") or ref.get("source_evidence")=="nac_enforcement":
            continue
        context=(ref["persona"],str(ref["scope"]),view)
        source=(ref["source_module"],ref["source"])
        index[context][source].append(ref)
    return index


def reachable_prerequisites(index, proposal, library_destination, *, limit=10000):
    """Walk all reachable outgoing edges, not only representative shortest paths.

    Preserve unresolved boundaries but never traverse them. Traverse each
    context separately, including Library; do not mix scope identities.
    """
    from collections import deque
    root=(proposal["module"],proposal["identity"])
    paths=[]
    targets=set()
    examined=0
    truncated=False
    for context, adjacency in sorted(index.items()):
        persona, scope, view=context
        if persona not in (proposal["persona"],"Library") and not library_destination:
            continue
        if root not in adjacency:
            continue
        queue=deque([(root,0)])
        seen={root}
        while queue:
            node,depth=queue.popleft()
            for ref in sorted(adjacency.get(node,()),key=canonical):
                if examined>=limit:
                    truncated=True
                    return {"edges":paths,"targets":targets,"truncated":truncated}
                examined+=1
                target=(ref["target_module"],ref["target"])
                resolved=(ref.get("status") in ("observed","definition_observed")
                          and isinstance(target[1],str) and bool(target[1]))
                paths.append({"context":list(context),"depth":depth+1,"reference":ref,"resolved":resolved})
                # Compare named target evidence even at unresolved boundaries;
                # this does not resolve or traverse the boundary.
                if isinstance(target[1],str) and target[1] and target!=root:
                    function=proposal["persona"] if persona=="Library" else persona
                    targets.add((function,target[0],target[1],library_destination or persona=="Library"))
                if resolved and target not in seen:
                    seen.add(target)
                    queue.append((target,depth+1))
    return {"edges":paths,"targets":targets,"truncated":truncated}


def compare_transitive_prerequisites(before,after,proposal,library_destination,old_index,new_index,*,limit=10000,cache=None):
    """Revalidate reachable prerequisite graph plus exact target observations."""
    a=reachable_prerequisites(old_index,proposal,library_destination,limit=limit)
    b=reachable_prerequisites(new_index,proposal,library_destination,limit=limit)
    # Edges include exact contexts and observed source/target paths. Compare
    # canonical sets so changes in iteration order cannot trigger false drift.
    old={canonical(row):row for row in a["edges"]}
    new={canonical(row):row for row in b["edges"]}
    targets=a["targets"]|b["targets"]
    changes=[]
    cache={} if cache is None else cache
    for function,module,identity,include_library in sorted(targets):
        key=(function,module,identity,include_library)
        if key not in cache:
            cache[key]=compare_profile_evidence(before,after,*key)
        if cache[key]:
            changes.append({"persona":function,"module":module,"identity":identity,"observations":cache[key]})
    return {"before_edges":len(old),"after_edges":len(new),
            "removed_or_changed_edges":[old[key] for key in sorted(old.keys()-new.keys())],
            "added_or_changed_edges":[new[key] for key in sorted(new.keys()-old.keys())],
            "target_contexts_checked":len(targets),"changes":changes,
            "truncated":a["truncated"] or b["truncated"],"complete":False,"safe_to_apply":False}
