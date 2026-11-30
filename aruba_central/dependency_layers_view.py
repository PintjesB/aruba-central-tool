"""Multi-hop graph and link-based exploration, no third-party libraries."""
from .dependency_layers import dependency_layers
from .workspace_views import url
from .workspace_ui import e,table,tr

def layered_graph(root,snapshot,report,persona,scope,*,depth=3,direction="dependencies"):
    data=dependency_layers(report,persona,scope,depth=depth,direction=direction)
    width=max(250,240*len(data["layers"]))
    height=max(120,60*max(len(r["nodes"]) for r in data["layers"])+56)
    coordinates={}
    nodes=[]
    for layer in data["layers"]:
        col=layer["depth"] if direction=="dependencies" else len(data["layers"])-1-layer["depth"]
        x=20+240*col
        for i,key in enumerate(layer["nodes"]):
            y=height//2+(2*i-len(layer["nodes"])+1)*30
            coordinates[key]=(x,y)
            href=url(root,"impact",snapshot=snapshot,persona=persona,scope=scope,module=key[0],identity=key[1],graph_depth=depth,graph_direction=direction)
            def short(value):return value if len(value)<=24 else value[:23]+"…"
            nodes.append(f'<a href="{href}" aria-label="{e(key[0]+" / "+key[1])}"><title>{e(key[0]+" / "+key[1])}</title><rect x="{x}" y="{y-21}" width="190" height="42" rx="6" fill="var(--surface)" stroke="var(--accent)"/><text x="{x+8}" y="{y-3}" fill="var(--muted)" font-size="11">{e(short(key[0]))}</text><text x="{x+8}" y="{y+12}" fill="var(--text)" font-size="12">{e(short(key[1]))}</text></a>')
    edges=[]
    for a,b in data["edges"]:
        x,y=coordinates[a];u,v=coordinates[b]
        edges.append(f'<path d="M{x+190} {y} L{u} {v}" fill="none" stroke="var(--muted)" marker-end="url(#layer-arrow)"/>')
    svg=f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Observed shortest dependency paths" style="width:100%;min-width:{width}px"><defs><marker id="layer-arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><path d="M0 0 L8 3 L0 6" fill="var(--muted)"/></marker></defs>'+"".join(edges+nodes)+"</svg>"
    def link(key):
        return f'<a href="{url(root,"impact",snapshot=snapshot,persona=persona,scope=scope,module=key[0],identity=key[1],graph_depth=depth,graph_direction=direction)}">{e(key[0]+" / "+key[1])}</a>'
    evidence='<details><summary>Inspect observed graph edges</summary>'+table(("Source","Target","Captured field paths"),[tr(link(row["source"]),link(row["target"]),e("; ".join("/".join(p) or "Unavailable" for p in row["paths"]))) for row in data["edge_evidence"]])+'</details>'
    return '<section><h2>Multi-level dependency graph</h2><p>Bounded shortest-path observations, not every edge or cycle. Select a node to refocus the graph.</p><div style="overflow:auto">'+svg+'</div>'+evidence+('<p class="note">Graph limit reached; use the evidence tables.</p>' if data["truncated"] else "")+'</section>'
