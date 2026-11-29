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


def get_signatures(catalog):
    signatures = set()
    for row in catalog.get("get_requests",[]):
        if not isinstance(row,dict) or row.get("method")!="GET":
            continue
        path=normalized_path(row.get("path"))
        keys=row.get("query",[])
        if path and isinstance(keys,list) and all(isinstance(key,str) and KEY.fullmatch(key) for key in keys):
            signatures.add((path,tuple(sorted(set(keys)))))
    return signatures


def compare_catalogs(previous,current):
    old,new=get_signatures(previous),get_signatures(current)
    before={p for p,_ in old}
    after={p for p,_ in new}
    changed=[]
    for path in sorted(before & after):
        a=sorted(q for p,q in old if p==path)
        b=sorted(q for p,q in new if p==path)
        if a!=b:
            changed.append({"path":path,"previous_query_variants":a,"current_query_variants":b})
    return {"added_paths":sorted(after-before),"no_longer_listed_paths":sorted(before-after),
            "changed_query_variants":changed,"previous_paths":len(before),"current_paths":len(after),
            "complete":False,"safe_to_collect":False}


def release_review(catalog=None):
    catalog=json.loads(PINNED.read_text(encoding="utf-8")) if catalog is None else catalog
    notes=json.loads(NOTES.read_text(encoding="utf-8"))
    pinned={path for path,_ in get_signatures(catalog)}
    supplements={normalized_path(row.get("path")) for row in catalog.get("release_note_collections",[])}
    result=[]
    for row in notes["paths"]:
        path=normalized_path(row["path"])
        result.append({**row,"catalog_state":"pinned" if path in pinned else "supplemental" if path in supplements else "not_listed"})
    return {"reviewed_through":notes["reviewed_through"],"paths":result,"contract_notes":notes["contract_notes"],
            "complete":False,"safe_to_collect":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate",type=Path,help="New sanitized get_requests catalog; not a Postman credential export")
    args=parser.parse_args()
    pinned=json.loads(PINNED.read_text(encoding="utf-8"))
    result=release_review(pinned)
    if args.candidate:
        candidate=json.loads(args.candidate.read_text(encoding="utf-8"))
        if not isinstance(candidate,dict) or not isinstance(candidate.get("get_requests"),list):
            parser.error("Expected a sanitized get_requests catalog")
        result["catalog_diff"]=compare_catalogs(pinned,candidate)
    print(json.dumps(result,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
