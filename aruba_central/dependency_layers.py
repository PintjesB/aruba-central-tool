"""Bounded layers of exact-context shortest dependency paths."""
from collections import defaultdict
from .dependency_impact import RESOLVED

def dependency_layers(report,persona,scope,*,depth=3,limit=36,direction="dependencies"):
    if type(depth) is not int or not 1<=depth<=5 or type(limit) is not int or not 1<=limit<=100 or direction not in ("dependencies","consumers"):
        raise ValueError("Invalid graph bounds")
    root=(report["module"],report["identity"])
    view="library" if persona=="Library" else "effective"
    candidates=[p for p in report["paths"] if p["persona"]==persona and str(p["scope"])==scope and p["view"]==view and p["direction"]==direction and p["depth"]<=depth]
    candidates.sort(key=lambda p:(p["depth"],p["module"],p["identity"]))
    nodes={root:0};edges=set();edge_paths=defaultdict(set);truncated=report["truncated"]
    for p in candidates:
        chain=p["edges"]
        if any(r["persona"]!=persona or str(r["scope"])!=scope or r.get("source_view","effective")!=view or r["status"] not in RESOLVED or not isinstance(r["target"],str) for r in chain):
            continue
        cursor=root
        path=[]
        for i,r in enumerate(chain,1):
            source=(r["source_module"],r["source"]);target=(r["target_module"],r["target"])
            start,end=(source,target) if direction=="dependencies" else (target,source)
            if start!=cursor:break
            path.append((source,target,end,i,tuple(str(v) for v in r.get("path",[]))));cursor=end
        if cursor!=(p["module"],p["identity"]) or len(path)!=p["depth"]:continue
        new={item[2] for item in path}-nodes.keys()
        if len(nodes)+len(new)>limit:
            truncated=True;continue
        for source,target,end,i,field in path:
            nodes[end]=min(i,nodes.get(end,i));edges.add((source,target));edge_paths[source,target].add(field)
    layers=defaultdict(list)
    for key,n in nodes.items():layers[n].append(key)
    return {"layers":[{"depth":n,"nodes":sorted(keys)} for n,keys in sorted(layers.items())],
            "edges":sorted(edges),"edge_evidence":[{"source":a,"target":b,"paths":[list(p) for p in sorted(edge_paths[a,b])]} for a,b in sorted(edges)],"truncated":truncated,"complete":False,"safe_to_apply":False}
