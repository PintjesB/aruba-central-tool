"""Offline catalog reconciliation. Never executes a vendor request or script."""
import argparse
import json
import re
from pathlib import Path

# Compare selector spelling, not concrete URLs or paths. Preserve versions.
PATH = re.compile(r"^/network-config/v[0-9]+(?:alpha[0-9]+|beta[0-9]+)?(?:/(?:[a-zA-Z0-9_-]+|:[a-zA-Z0-9_-]+|\{[a-zA-Z0-9_-]+\}))+/?$")
KEY = re.compile(r"^[a-zA-Z0-9_-]+$")
PINNED = Path(__file__).with_name("central_api_catalog.json")
NOTES = Path(__file__).with_name("catalog_release_review.json")


def normalized_path(path):
    if not isinstance(path,str) or not PATH.fullmatch(path):
        return None
    return re.sub(r"/:([a-zA-Z0-9_-]+)(?=/|$)",r"/{\1}",path.rstrip("/"))


def catalog_signatures(catalog):
    """Expose input quality without retaining rejected paths or request values."""
    signatures = set()
    rows = catalog.get("get_requests") if isinstance(catalog,dict) else None
    quality = {"list_present": isinstance(rows,list), "rows": len(rows) if isinstance(rows,list) else 0,
               "accepted_rows": 0, "duplicate_signatures": 0, "non_get": 0,
               "invalid_record": 0, "invalid_path": 0, "invalid_query": 0}
    for row in rows if isinstance(rows,list) else []:
        if not isinstance(row,dict) or not isinstance(row.get("method"),str):
            quality["invalid_record"] += 1
            continue
        if row["method"]!="GET":
            quality["non_get"] += 1
            continue
        path=normalized_path(row.get("path"))
        keys=row.get("query",[])
        if not path:
            quality["invalid_path"] += 1
            continue
        if not isinstance(keys,list) or not all(isinstance(key,str) and KEY.fullmatch(key) for key in keys):
            quality["invalid_query"] += 1
            continue
        signature=(path,tuple(sorted(set(keys))))
        quality["accepted_rows"] += 1
        if signature in signatures:
            quality["duplicate_signatures"] += 1
        signatures.add(signature)
    quality["unique_signatures"] = len(signatures)
    quality["qualified_input"] = bool(signatures) and not any(
        quality[key] for key in ("invalid_record","invalid_path","invalid_query"))
    return signatures,quality


def get_signatures(catalog):
    return catalog_signatures(catalog)[0]


def _queries_by_path(signatures):
    variants = {}
    for path, query in signatures:
        variants.setdefault(path, []).append(query)
    return variants


def compare_catalogs(previous,current):
    old,previous_quality=catalog_signatures(previous)
    new,current_quality=catalog_signatures(current)
    old_queries = _queries_by_path(old)
    new_queries = _queries_by_path(new)
    before = old_queries.keys()
    after = new_queries.keys()
    changed=[]
    for path in sorted(before & after):
        a = sorted(old_queries[path])
        b = sorted(new_queries[path])
        if a!=b:
            changed.append({"path":path,"previous_query_variants":a,"current_query_variants":b})
    return {"added_paths":sorted(after-before),"no_longer_listed_paths":sorted(before-after),
            "changed_query_variants":changed,"previous_paths":len(before),"current_paths":len(after),
            "selector_change_candidates":selector_change_candidates(old,new),
            "previous_input_quality":previous_quality,"current_input_quality":current_quality,
            "diff_input_qualified":previous_quality["qualified_input"] and current_quality["qualified_input"],
            "complete":False,"safe_to_collect":False}


def version_candidates(catalog):
    """Compare documented alternative versions without inferring compatibility.

    Match exact normalized resource/selector suffixes only; a similarly
    named resource or changed selector is not an equivalent endpoint.
    """
    return _version_candidates(get_signatures(catalog))


def _version_candidates(signatures):
    grouped = {}
    for path, query in sorted(signatures):
        _, _, version, resource = path.split("/", 3)
        grouped.setdefault(resource, {}).setdefault(version, set()).add(query)
    rows = []
    for resource, versions in sorted(grouped.items()):
        if len(versions) < 2:
            continue
        common = set.intersection(*versions.values())
        identical = all(variants == next(iter(versions.values())) for variants in versions.values())
        rows.append({"resource": "/" + resource,
                     "versions": [{"version": version,
                                   "path": "/network-config/" + version + "/" + resource,
                                   "query_variants": [list(keys) for keys in sorted(variants)]}
                                  for version, variants in sorted(versions.items())],
                     "query_relationship": "identical_documented_keys" if identical else
                                           "shared_and_different_variants" if common else "no_identical_variant",
                     "shared_query_variants": [list(keys) for keys in sorted(common)],
                     "response_equivalence_verified": False,
                     "safe_to_collect": False})
    return rows


def route_shape(path, *, include_version=True):
    """Keep literal resource segments and selector equality relationships.

    Placeholder spelling alone cannot establish route equivalence. Do not
    match a repeated selector to independently named selectors.
    """
    parts=path.split("/")
    start=3
    seen={}
    shape=[]
    names=[]
    for part in parts[start:]:
        if part.startswith("{") and part.endswith("}"):
            name=part[1:-1]
            if name not in seen:
                seen[name]=len(seen)+1
            shape.append("{"+str(seen[name])+"}")
            names.append(name)
        else:
            shape.append(part)
    resource="/"+"/".join(shape)
    return (parts[2] if include_version else "",resource),tuple(names)


def _route_families(signatures, *, include_version=True):
    from collections import defaultdict
    grouped=defaultdict(lambda:defaultdict(set))
    for path,query in signatures:
        shape,_=route_shape(path,include_version=include_version)
        grouped[shape][path].add(query)
    return grouped


def _candidate_details(path, variants):
    return {"path":path,"selectors":list(route_shape(path)[1]),
            "query_variants":[list(keys) for keys in sorted(variants)]}


def selector_change_candidates(old,new):
    """Identify removed/added same-version route shapes without claiming rename."""
    a,b=_route_families(old),_route_families(new)
    result=[]
    for shape in sorted(a.keys() & b.keys()):
        removed=sorted(a[shape].keys()-b[shape].keys())
        added=sorted(b[shape].keys()-a[shape].keys())
        if not removed or not added:
            continue
        exact=len(removed)==len(added)==1 and len(a[shape])==len(b[shape])==1
        left=set().union(*(a[shape][path] for path in removed))
        right=set().union(*(b[shape][path] for path in added))
        result.append({"version":shape[0],"route_shape":shape[1],
                       "previous":[_candidate_details(path,a[shape][path]) for path in removed],
                       "current":[_candidate_details(path,b[shape][path]) for path in added],
                       "relationship":"one_to_one_selector_candidate" if exact else "ambiguous_selector_candidates",
                       "shared_query_variants":[list(keys) for keys in sorted(left & right)],
                       "selector_equivalence_verified":False,"response_equivalence_verified":False,
                       "safe_to_collect":False})
    return result


def selector_version_candidates(catalog):
    """Find cross-version route shapes that differ in selector spelling."""
    return _selector_version_candidates(get_signatures(catalog))


def _selector_version_candidates(signatures):
    grouped=_route_families(signatures,include_version=False)
    result=[]
    for (_,shape),paths in sorted(grouped.items()):
        versions={path.split("/")[2] for path in paths}
        selectors={route_shape(path)[1] for path in paths}
        if len(versions)<2 or len(selectors)<2:
            continue
        per_version={v:[path for path in paths if path.split("/")[2]==v] for v in versions}
        result.append({"route_shape":shape,"versions":sorted(versions),
                       "alternatives":[_candidate_details(path,paths[path]) for path in sorted(paths)],
                       "relationship":"one_path_per_version" if all(len(v)==1 for v in per_version.values()) else "ambiguous_within_version",
                       "selector_equivalence_verified":False,"response_equivalence_verified":False,
                       "safe_to_collect":False})
    return result


def release_review(catalog=None):
    catalog=json.loads(PINNED.read_text(encoding="utf-8")) if catalog is None else catalog
    notes=json.loads(NOTES.read_text(encoding="utf-8"))
    signatures=get_signatures(catalog)
    pinned={path for path,_ in signatures}
    supplements={normalized_path(row.get("path")) for row in catalog.get("release_note_collections",[])}
    result=[]
    for row in notes["paths"]:
        path=normalized_path(row["path"])
        result.append({**row,"catalog_state":"pinned" if path in pinned else "supplemental" if path in supplements else "not_listed"})
    return {"reviewed_through":notes["reviewed_through"],"paths":result,"contract_notes":notes["contract_notes"],
            "version_candidates":_version_candidates(signatures),
            "selector_version_candidates":_selector_version_candidates(signatures),
            "complete":False,"safe_to_collect":False}


def import_public_collection(document):
    """Extract only structured GET path templates and enabled query key names.

    Input must be an independently obtained public vendor collection, never
    a tenant collection. No URL resolution, scripts, examples, authentication,
    variable values, headers or raw URL strings are used or retained.
    """
    if isinstance(document,dict) and isinstance(document.get("collection"),dict):
        document=document["collection"]
    info=document.get("info",{}) if isinstance(document,dict) else {}
    items=document.get("item") if isinstance(document,dict) else None
    if (not isinstance(info,dict) or info.get("schema") not in (
            "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
            "https://schema.getpostman.com/json/collection/v2.0.0/collection.json")
            or not isinstance(items,list)):
        raise ValueError("Expected a public Postman v2.0 or v2.1 collection")
    quality={"requests":0,"non_get":0,"non_config_get":0,"invalid_item":0,
             "invalid_path":0,"invalid_query":0,"accepted_rows":0,
             "disabled_query_keys":0}
    rows=[]
    stack=list(reversed(items))
    while stack:
        item=stack.pop()
        if not isinstance(item,dict):
            quality["invalid_item"]+=1
            continue
        if "item" in item:
            if not isinstance(item["item"],list) or "request" in item:
                quality["invalid_item"]+=1
            else:
                stack.extend(reversed(item["item"]))
            continue
        quality["requests"]+=1
        request=item.get("request")
        if not isinstance(request,dict) or not isinstance(request.get("method"),str):
            quality["invalid_item"]+=1
            continue
        if request["method"]!="GET":
            quality["non_get"]+=1
            continue
        url=request.get("url")
        parts=url.get("path") if isinstance(url,dict) else None
        if not isinstance(parts,list) or not parts or not all(isinstance(p,str) for p in parts):
            quality["invalid_path"]+=1
            continue
        if parts[0]!="network-config":
            quality["non_config_get"]+=1
            continue
        # Segment boundaries must come from the structured template.
        if any(not p or "/" in p for p in parts):
            quality["invalid_path"]+=1
            continue
        path=normalized_path("/"+"/".join(parts))
        if not path:
            quality["invalid_path"]+=1
            continue
        query=url.get("query",[])
        if not isinstance(query,list) or any(not isinstance(q,dict) or
                ("disabled" in q and type(q["disabled"]) is not bool) for q in query):
            quality["invalid_query"]+=1
            continue
        enabled=[q for q in query if q.get("disabled") is not True]
        quality["disabled_query_keys"]+=len(query)-len(enabled)
        keys=[q.get("key") for q in enabled]
        if not all(isinstance(k,str) and KEY.fullmatch(k) for k in keys):
            quality["invalid_query"]+=1
            continue
        rows.append({"method":"GET","path":path,"query":sorted(set(keys))})
        quality["accepted_rows"]+=1
    signatures,_=catalog_signatures({"get_requests":rows})
    quality["unique_signatures"]=len(signatures)
    quality["duplicate_signatures"]=len(rows)-len(signatures)
    quality["qualified_input"]=bool(signatures) and not any(
        quality[k] for k in ("invalid_item","invalid_path","invalid_query"))
    return {"get_requests":rows},quality


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    inputs=parser.add_mutually_exclusive_group()
    inputs.add_argument("--candidate",type=Path,help="New sanitized get_requests catalog")
    inputs.add_argument("--public-postman-collection",type=Path,help="Offline public vendor Postman export only; never a tenant collection")
    args=parser.parse_args()
    pinned=json.loads(PINNED.read_text(encoding="utf-8"))
    result=release_review(pinned)
    if args.candidate:
        candidate=json.loads(args.candidate.read_text(encoding="utf-8"))
        if not isinstance(candidate,dict) or not isinstance(candidate.get("get_requests"),list):
            parser.error("Expected a sanitized get_requests catalog")
        result["catalog_diff"]=compare_catalogs(pinned,candidate)
    if args.public_postman_collection:
        try:
            candidate,quality=import_public_collection(json.loads(args.public_postman_collection.read_text(encoding="utf-8")))
        except (OSError,ValueError,RecursionError):
            parser.error("Unable to read a structured public vendor collection")
        result["import_quality"]=quality
        result["catalog_diff"]=compare_catalogs(pinned,candidate)
        result["catalog_diff"]["diff_input_qualified"] &= quality["qualified_input"]
    print(json.dumps(result,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
