"""Interactive captured scope topology, with a textual evidence fallback."""
from .scope_topology import scope_topology, scope_topology_options
from .workspace_views import load, url, scope_filter_form
from .workspace_ui import e,page,intro,metrics,table,tr,pretty

CSS="""
.scope-topology-grid {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.scope-topology-group {padding:12px;border:1px solid var(--line);border-radius:var(--radius)}
.scope-topology-node {display:block;border:1px solid var(--line);border-radius:var(--radius);padding:8px;margin:6px 0;overflow-wrap:anywhere}
.scope-topology-node[aria-current=true]{border-color:var(--accent);background:var(--soft)}
.scope-topology-node small{display:block;color:var(--muted)}
@media(max-width:700px){.scope-topology-grid{grid-template-columns:1fr}}
"""

def scope_topology_view(workspace,query):
    loaded,empty=load(workspace,query,"Scopes","scopes",presets=False)
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Configuration topology","Explore captured membership and observed assignment records. This is not physical topology or precedence.",picker)
    if not bundle["results"]:return page("Scopes",body,workspace.nav(name))
    persona=query.get("persona") or sorted(bundle["results"])[0]
    if persona not in bundle["results"]:raise ValueError("Unknown function")
    selected=query.get("selected","")
    controls=scope_filter_form(root,"scopes",name,bundle,persona,(
        ("selected","Focus scope",selected,lambda entry:[("","All scopes")]+scope_topology_options(entry)),),
        extra_fields=(("mode","Workspace","topology",[("topology","Configuration topology")]),),submit="Explore")
    result=scope_topology(bundle,persona,selected=selected)
    body+='<div data-no-section-index><section>'+controls+'</section>'
    body+='<p><strong>'+str(len(result["nodes"]))+'</strong> captured scopes · <strong>'+str(result["counts"].get("observed_membership",0))+'</strong> observed relationships · <strong>'+str(result["counts"].get("unverified",0))+'</strong> unresolved</p>'
    if result.get("unverified_scope_records"):
        body+='<p>Unverified scope records: '+str(result["unverified_scope_records"])+'</p>'
    names={n["id"]:n["name"] for n in result["nodes"]}
    body+='<section id="topology-membership"><h2>Membership evidence</h2>'+table(("Device","Relationship","Target","Evidence"),[
        tr(f'<a href="{url(root,"scopes",snapshot=name,mode="device",persona=persona,device=r["device"])}">{e(names[r["device"]])}</a>',
           e(pretty(r["kind"])),e(names.get(r["target"],"Unavailable")),e(pretty(r["status"]))) for r in result["edges"]],search=True)+'</section>'
    if result["cohort"] is not None:
        cohort=result["cohort"]
        body+='<section><h2>Focused scope recipients</h2><p><strong>'+str(len(cohort["known"]))+'</strong> known recipients · <strong>'+str(len(cohort["uncertain"]))+'</strong> uncertain recipients (not treated as members)</p>'
        if cohort["scope_state"]=="ambiguous_scope":
            body+='<p class="note">This scope ID is ambiguous. Resolve the capture identity before opening a cohort engineering review.</p>'
        else:
            body+=f'<p><a class="button" href="{url(root,"library",snapshot=name,mode="assignment-matrix",persona=persona,cohort=selected)}">Inspect Library visibility for this cohort</a> '
            body+=f'<a class="button" href="{url(root,"assessment",snapshot=name,mode="audit-rules",persona=persona,scope=selected)}">Audit this cohort</a> '
            body+=f'<a class="button" href="{url(root,"scopes",snapshot=name,mode="vlan-lifecycle",persona=persona,cohort=selected)}">Review cohort VLANs</a> '
            if any(n["id"]==selected and n["kind"] in ("global","collection","site","group") for n in result["nodes"]):
                body+=f'<a class="button" href="{url(root,"sources",snapshot=name,mode="cohort",persona=persona,cohort=selected)}">Trace cohort configuration sources</a>'
            body+='</p>'
        for key,label in (("known","Known recipients"),("uncertain","Uncertain recipients")):
            body+='<details><summary>'+label+'</summary>'+table(("Device","Scope ID"),[tr(f'<a href="{url(root,"scopes",snapshot=name,mode="device",persona=persona,device=d["id"])}">{e(d["name"])}</a>',e(d["id"])) for d in cohort[key]],search=True)+'</details>'
        body+='</section>'
    body+='<details class="scope-topology-browser"><summary>Browse captured scope nodes</summary><p>Select a scope to narrow the relationship view.</p><div class="scope-topology-grid">'
    for kind in ("global","collection","site","group","device","ambiguous"):
        nodes=[n for n in result["nodes"] if n["kind"]==kind]
        if not nodes:continue
        body+='<div class="scope-topology-group"><h3>'+e(pretty(kind))+' · '+str(len(nodes))+'</h3>'
        for n in nodes:
            body+=f'<a class="scope-topology-node" aria-current="{str(n["id"]==selected).lower()}" href="{url(root,"scopes",snapshot=name,mode="topology",persona=persona,selected=n["id"])}">{e(n["name"])}<small>{n["assignment_identities"]} observed assignment identities · {n["assignments"]} records</small>'
            if n["conflicting_assignment_identities"]:
                body+=f'<small>{n["conflicting_assignment_identities"]} conflicting assignment identities</small>'
            body+='</a>'
        body+='</div>'
    body+='</div></details></div>'
    return page("Scopes",body,workspace.nav(name),CSS,context_title="Configuration topology")
