"""Local SVG dependency graph. Exact context only, no third-party assets."""
from collections import defaultdict
from .workspace_ui import e
from .workspace_views import url
from .dependency_impact import RESOLVED

def graph_neighbors(report,persona,scope,*,limit=12):
    root=(report["module"],report["identity"])
    nodes=defaultdict(set)
    for r in report["direct"]:
        if r["persona"]!=persona or str(r["scope"])!=scope or r.get("source_view","effective")!=("library" if persona=="Library" else "effective") or r["status"] not in RESOLVED or not isinstance(r["target"],str):
            continue
        source=(r["source_module"],r["source"]);target=(r["target_module"],r["target"])
        if target==root and source!=root:nodes["consumers"].add(source)
        if source==root and target!=root:nodes["dependencies"].add(target)
    return {"consumers":sorted(nodes["consumers"])[:limit],"dependencies":sorted(nodes["dependencies"])[:limit],
            "truncated":any(len(v)>limit for v in nodes.values())}

def dependency_graph(root_url,snapshot,report,persona,scope):
    if not persona or persona!="Library" and not scope:
        return '<section><h2>Dependency graph</h2><p>Select one exact function and scope (or Library) to visualize the graph. Contexts are never merged.</p></section>'
    result=graph_neighbors(report,persona,scope)
    root=(report["module"],report["identity"])
    count=max(len(result["consumers"]),len(result["dependencies"]),1)
    height=max(150,64*count+56)
    center=height//2
    def node(x,y,key,selected=False):
        href=url(root_url,"impact",snapshot=snapshot,persona=persona,scope=scope,module=key[0],identity=key[1])
        def short(v):
            return v if len(v)<=24 else v[:23]+"…"
        return (f'<a href="{href}" aria-label="{e(key[0]+" / "+key[1])}"><title>{e(key[0]+" / "+key[1])}</title>'
                f'<rect x="{x}" y="{y-22}" width="190" height="44" rx="7" fill="var(--surface)" stroke="var(--accent)" stroke-width="{2 if selected else 1}"/>'
                f'<text x="{x+10}" y="{y-4}" font-size="11" fill="var(--muted)">{e(short(key[0]))}</text>'
                f'<text x="{x+10}" y="{y+12}" font-size="12" fill="var(--text)">{e(short(key[1]))}</text></a>')
    lines=[];cards=[]
    for direction,x in (("consumers",10),("dependencies",490)):
        items=result[direction]
        for i,key in enumerate(items):
            y=center+(2*i-len(items)+1)*32
            a,b=(x+190,250) if direction=="consumers" else (440,x)
            y1,y2=(y,center) if direction=="consumers" else (center,y)
            lines.append(f'<path d="M{a} {y1} L{b} {y2}" stroke="var(--muted)" fill="none" marker-end="url(#dependency-arrow)"/>')
            cards.append(node(x,y,key))
    graph=(f'<svg role="img" aria-label="Directed captured dependency graph" viewBox="0 0 690 {height}" style="min-width:590px;width:100%;max-width:900px">'
           '<defs><marker id="dependency-arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><path d="M0 0 L8 3 L0 6" fill="var(--muted)"/></marker></defs>'
           '<text x="10" y="18" fill="var(--muted)" font-size="12">Consumers</text><text x="250" y="18" fill="var(--muted)" font-size="12">Selected profile</text><text x="490" y="18" fill="var(--muted)" font-size="12">Prerequisites</text>'
           +"".join(lines)+node(250,center,root,True)+"".join(cards)+"</svg>")
    return ('<section><h2>Dependency graph</h2><p>Resolved direct edges in the selected context. Select a node to continue tracing. Unqualified boundaries and longer chains remain in the evidence tables.</p>'
            '<div style="overflow:auto">'+graph+'</div>'+('<p class="note">Graph node limit reached; use the complete bounded evidence tables.</p>' if result["truncated"] else "")+'</section>')
