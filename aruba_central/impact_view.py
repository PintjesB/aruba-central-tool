"""Read-only worklist for investigating a profile before changing it."""
from collections import Counter
from .dependency_impact import dependency_impact
from .vlan_membership import target_label
from .workspace_ui import e, page, intro, metrics, badge, table, tr, inspect, raw, module_label, persona_label, pretty
from .workspace_views import load, select, url


def impact_view(workspace, query):
    loaded, empty = load(workspace, query, "Dependency impact", "impact")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    module, identity = query.get("module", ""), query.get("identity", "")
    persona, scope = query.get("persona", ""), query.get("scope", "")
    modules = sorted({m for entry in bundle["results"].values() for m in entry["modules"]}
                     | set((bundle.get("library") or {}).get("modules", {})))
    data = workspace.advanced_snapshot(bundle)
    refs = data["references"]
    modules = sorted(set(modules) | {r["target_module"] for r in refs} | {r["source_module"] for r in refs})
    functions = sorted(set(bundle["results"]) | {r["persona"] for r in refs if r["persona"]!="Library"})
    body = intro("Dependency impact", "Trace observed consumers and prerequisites.", picker)
    # Scopes belong to one function, so offer them once a function is chosen.
    from .tool_start import choice_field, referenced_start
    scopes = [(str(s["id"]), s["kind"].capitalize() + " / " + str(s.get("name") or s["id"]))
              for s in bundle["results"].get(persona, {}).get("scopes", [])]
    scope_field = (choice_field("scope", "Device or scope", scope, sorted(scopes, key=lambda item: item[1].casefold()),
                                placeholder="All scopes", required=False)
                   if scopes else f'<input type="hidden" name="scope" value="{e(scope)}">' if scope else "")
    body += (f'<section><form class="filter-bar" method="get" action="{e(root + "impact")}">'
             f'<input type="hidden" name="snapshot" value="{e(name)}">'
             + select("module", [("", "Select a type")] + [(m, module_label(m)) for m in modules], module, "Profile type")
             + f'<label>Profile name<input name="identity" value="{e(identity)}" placeholder="Exact name or ID" required maxlength="512"></label>'
             + select("persona", [("", "All functions"), ("Library", "Library")] + [(p, persona_label(p)) for p in functions], persona, "Device function")
             + scope_field
             + '<button type="submit">Show impact</button></form>'
             + '<details class="context-help"><summary>Same name does not prove a shared source</summary><p>Matches remain separate by scope and device function.</p></details></section>')
    if not (module and identity):
        body += referenced_start(root, name, refs)
    if module and identity:
        if module not in modules or persona not in ("", "Library", *functions):
            raise ValueError("Invalid dependency selection")
        result = dependency_impact(refs, module, identity, persona=persona, scope=scope)
        from .review_dispositions import snapshot_binding
        from .history_view import private_export
        binding=snapshot_binding(workspace,name,bundle)
        params={"snapshot":name,"module":module,"identity":identity,"persona":persona,"scope":scope}
        if query.get("export")=="1":
            if query.get("binding")!=binding:
                raise ValueError("Snapshot changed; reopen dependency review")
            return page("Dependency impact",intro("Private dependency report","Complete observed impact for the selected context, subject to traversal limits.",picker)
                        +private_export("dependency-impact",{"selection":params,"report":result}),workspace.nav(name))
        from .review_dispositions import digest
        evidence_key=digest([binding,module,identity,persona,scope])
        records={"path":result["paths"],"direct":result["direct"],"boundary":result["unqualified_boundaries"],
                 "cycle":result["cycles"],"tenant":result["conditional_tenant_observations"],"unresolved":result["unresolved_target_observations"]}
        if query.get("detail"):
            if query.get("binding")!=evidence_key:
                raise ValueError("Dependency selection changed; reopen impact review")
            kind=query["detail"]
            try:
                index=int(query["index"])
            except (KeyError,ValueError):
                raise ValueError("Invalid dependency evidence selector") from None
            if kind not in records or not 0<=index<len(records[kind]):
                raise ValueError("Unknown dependency evidence selector")
            item=records[kind][index]
            detail=reference_path(item) if kind=="path" else ""
            detail+=raw(item)
            return '<template data-advisor-evidence><div class="inspector-title"><h2>Dependency evidence</h2></div>'+detail+'</template>'
        def control(kind,index):
            return f'<button class="quiet inspect-trigger" data-inspect data-inspect-url="{url(root,"impact",**params,detail=kind,index=index,binding=evidence_key)}">Inspect</button>'
        paths = result["paths"]
        direct = result["direct"]
        counts = Counter(p["direction"] for p in paths)
        body += metrics([("Direct reference observations", len(direct), "Saved, Library and effective evidence"),
                         ("Reachable consumers", counts["consumers"], "Per resolved context"),
                         ("Reachable dependencies", counts["dependencies"], "Per resolved context"),
                         ("Unresolved target observations", len(result["unresolved_target_observations"]), "Could affect this module")])
        direction = query.get("direction", "")
        if direction not in ("", "consumers", "dependencies"):
            raise ValueError("Unknown reference direction")
        body += direction_panel(root, name, module, identity, persona, scope, counts, direction, result["truncated"])
        from .dependency_graph_view import dependency_graph
        body += dependency_graph(root,name,result,persona,scope)
        if persona and (scope or persona=="Library"):
            depth=int(query.get("graph_depth","3"))
            graph_direction=query.get("graph_direction","dependencies")
            from .dependency_layers_view import layered_graph
            body += '<section><form class="filter-bar" method="get" action="'+e(root+"impact")+'">'+ "".join(
                f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k,v in params.items())
            body += select("graph_depth",[(str(i),str(i)) for i in range(1,6)],str(depth),"Maximum hops")
            body += select("graph_direction",[("dependencies","Prerequisites"),("consumers","Consumers")],graph_direction,"Direction")+'<button>Expand graph</button></form></section>'
            body += layered_graph(root,name,result,persona,scope,depth=depth,direction=graph_direction)
        from .history_view import drift_batch
        common={**params,"direction":direction}
        def batch(kind,fields,predicate=None):
            rows,total,offset,keyword=drift_batch(records[kind],query,kind,fields,predicate=predicate)
            # The history helper targets /drift; use the same bounded filtering
            # contract with the impact route and exact current selection.
            controls=impact_batch_controls(root,common,kind,total,offset,keyword)
            return rows,controls
        rows = []
        selected,controls=batch("path",("persona","scope","view","direction","module","identity"),
                                lambda p:not direction or p["direction"]==direction)
        for index,p in selected:
            rows.append(tr(e(pretty(p["direction"])), e(p["edges"][0]["device"]), e(persona_label(p["persona"])),
                           e(pretty(p["view"])), e(module_label(p["module"])), e(p["identity"]),
                           str(p["depth"]), control("path",index)))
        body += '<section><h2>Resolved reference chains</h2>' + controls + (table(("Direction", "Scope", "Function", "View", "Module", "Profile", "Hops", ""), rows, search=True, local_search=False) if rows else '<p>No resolved paths observed for this selection.</p>')
        if result["truncated"]:
            body += '<p class="note">Path limit reached. Narrow the selection to a device function or scope.</p>'
        body += '<p class="note">Chains follow resolved observations within a single device effective view or the Library. They do not establish deployment, behavioral impact or complete reference coverage.</p></section>'
        def reference_rows(kind):
            selected,controls=batch(kind,("device","persona","scope","source_view","source_module","source","target_module","target","status"))
            return controls+table(headers,[tr(e(r["device"]), e(persona_label(r["persona"])), e(pretty(r.get("source_view", "effective"))),
                       e(module_label(r["source_module"]) + " / " + r["source"]),
                       e(module_label(r["target_module"]) + " / " + target_label(r)),
                       badge(pretty(r["status"])), control(kind,index)) for index,r in selected],search=True, local_search=False)
        headers = ("Scope", "Function", "View", "Source", "Target", "Result", "")
        boundaries,controls=batch("boundary",("persona","scope","view","direction","module","identity","unqualified_edge"),
                                  lambda item:not direction or item["direction"]==direction)
        boundary_rows=[]
        for index,item in boundaries:
            ref=item["unqualified_edge"]
            boundary_rows.append(tr(e(pretty(item["direction"])),e(ref["device"]),e(persona_label(item["persona"])),
                e(item["module"]+" / "+item["identity"]),str(item["depth"]),
                e(ref["source_module"]+" / "+str(ref["source"])),e(ref["target_module"]+" / "+target_label(ref)),
                badge(pretty(ref["status"])),control("boundary",index)))
        body += '<section><h2>Unqualified dependency boundaries</h2><p>These observations stop traversal at the selected profile or along a resolved chain. They may affect direct or indirect impact, but do not establish a further reachable profile.</p>'+controls+table(("Direction","Scope","Function","Last resolved profile","Resolved hops","Source","Target","Evidence",""),boundary_rows,search=True, local_search=False)
        if result["boundary_truncated"] or result["truncated"]:
            body += '<p class="note">Traversal or boundary limit reached; additional unresolved observations may exist.</p>'
        body += '</section>'
        if result["cycles"] or result["cycle_truncated"]:
            selected,controls=batch("cycle",("persona","scope","view","direction","nodes"),lambda item:not direction or item["direction"]==direction)
            body += '<section><h2>Observed dependency cycles</h2><p>Resolved back-edge witnesses within one captured context. These are not necessarily invalid configurations or proof of a migration dependency cycle.</p>'+controls+table(
                ("Direction","Scope","Function","View","Cycle witness",""),[
                    tr(e(pretty(item["direction"])),e(item["scope"]),e(persona_label(item["persona"])),e(pretty(item["view"])),
                       e(" → ".join(module_label(node[0])+" / "+node[1] for node in item["nodes"]))+
                       '<small>'+e("Selected object is in cycle" if not item["entry_depth"] else
                           "Entry: "+" → ".join(module_label(node[0])+" / "+node[1] for node in item["entry_nodes"]))+'</small>',
                       control("cycle",index))
                    for index,item in selected],search=True, local_search=False)
            if result["cycle_truncated"]:
                body += '<p class="note">Cycle traversal limit reached; additional witnesses may exist.</p>'
            body += '</section>'
        body += '<section><h2>Direct references</h2><p>Compact VLAN sets are exact configured membership evidence, not unknown identities or proof of deployment.</p>' + reference_rows("direct") + '</section>'
        body += '<section><h2>Conditional tenant enforcement observations</h2><p>These NAC policy observations are independent of the selected device function or scope. They may refer to this profile or an unresolved identity in its module. No device recipient or client authorization is inferred.</p>'
        tenant,controls=batch("tenant",("device","target_module","target","attribute_status","status"))
        body += controls+table(("Policy","Module","Target","Attribute evidence","Policy state","Rule state",""),[
            tr(e(r["device"]),e(r["target_module"]),e(str(r["target"]) if r["target"] is not None else "Unknown"),
               badge(pretty(r.get("attribute_status",r["status"]))),e(str(r.get("policy_enabled"))),e(str(r.get("rule_enabled"))),
               control("tenant",index)) for index,r in tenant],search=True, local_search=False)+'</section>'
        body += '<section><h2>Unresolved target identities in this module</h2>' + reference_rows("unresolved") + '<p class="note">These references may point elsewhere; do not assign them to the selected identity without more evidence.</p></section>'
        body += f'<p><a class="button" href="{url(root,"impact",**params,export="1",binding=binding)}">Export private dependency report JSON</a></p>'
    return page("Dependency impact", body, workspace.nav(name), extra_css=IMPACT_CSS)


def impact_batch_controls(root,common,kind,total,offset,keyword):
    DRIFT_BATCH_SIZE = 50
    fields="".join(f'<input type="hidden" name="{e(key)}" value="{e(value)}">' for key,value in common.items())
    form=(f'<form method="get" class="filter-bar" action="{e(root+"impact")}">'+fields+
          f'<label>Search all observations<input name="{kind}_q" maxlength="200" value="{e(keyword)}"></label>'
          '<button type="submit">Filter observations</button></form>')
    links=[]
    for label,position in (("Previous",offset-DRIFT_BATCH_SIZE),("Next",offset+DRIFT_BATCH_SIZE)):
        if 0<=position<total:
            links.append(f'<a href="{url(root,"impact",**common,**{kind+"_q":keyword,kind+"_offset":position})}">{label}</a>')
    return form+f'<p>Showing {offset+1 if total else 0}–{min(total,offset+DRIFT_BATCH_SIZE)} of {total} observations. Full evidence available in private export. '+ " ".join(links)+'</p>'


def direction_panel(root, snapshot, module, identity, persona, scope, counts, selected, truncated):
    params = {"snapshot": snapshot, "module": module, "identity": identity, "persona": persona, "scope": scope}
    def tile(direction, title, description, count):
        href = url(root, "impact", **params, direction=direction)
        return (f'<a class="impact-direction" href="{href}"' + (' aria-current="true"' if direction == selected else "") + '>'
                f'<strong>{count}</strong><span>{e(title)}</span><small>{e(description)}</small></a>')
    return ('<section><h2>Reference direction</h2><div class="impact-flow">'
            + tile("consumers", "Consumers", "Objects referring to this profile, directly or through a resolved chain", counts["consumers"])
            + '<div class="impact-focus"><small>Selected profile</small><strong>' + e(identity) + '</strong><span>' + e(module_label(module)) + '</span></div>'
            + tile("dependencies", "Dependencies", "Objects this profile refers to, directly or through a resolved chain", counts["dependencies"])
            + '</div><p><a href="' + url(root, "impact", **params) + '">Show both directions</a></p>'
            + '<p class="note">Counts represent reachable paths per captured context, not unique devices or complete impact.'
            + (' Path limit reached; narrow the scope for more detail.' if truncated else '') + '</p></section>')


def reference_path(path):
    edges = path["edges"]
    if not edges:
        return ""
    # Traversal order for reverse paths is not necessarily edge direction.
    # Display each edge separately, retaining its actual source and target.
    return '<ol class="impact-path">' + "".join(
        '<li><strong>' + e(module_label(edge["source_module"]) + " / " + edge["source"]) + '</strong>'
        '<small>references ' + e(".".join(map(str, edge["path"]))) + '</small><strong>'
        + e(module_label(edge["target_module"]) + " / " + str(edge["target"])) + '</strong></li>'
        for edge in edges) + '</ol>'


IMPACT_CSS = """
.impact-flow { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr) minmax(0,1fr); gap:12px; }
.impact-direction,.impact-focus { display:flex; flex-direction:column; gap:6px; border:1px solid var(--line); border-radius:var(--radius); padding:15px; color:var(--text); overflow-wrap:anywhere; }
.impact-direction { text-decoration:none; }
.impact-direction:hover,.impact-direction[aria-current=true] { border-color:var(--accent); background:var(--soft); text-decoration:none; }
.impact-direction strong { font-size:26px; }
.impact-focus { background:var(--bg); justify-content:center; text-align:center; }
.impact-flow small { color:var(--muted); }
.impact-path { padding-left:22px; }
.impact-path li { margin:8px 0; }
.impact-path small { display:block; color:var(--muted); margin:3px 0; }
@media(max-width:720px) { .impact-flow { grid-template-columns:1fr; } }
"""
