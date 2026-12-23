"""Private worklist for exact profile identity collisions."""
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,metrics,table,tr,badge,raw,pretty,persona_label,module_label
from .review_dispositions import snapshot_binding
from .history_view import private_export


def identity_view(workspace,query):
    loaded,empty=load(workspace,query,"Profile identities","assessment")
    if empty:
        return empty
    root,name,bundle,picker=loaded
    rows=workspace.identity_snapshot(bundle)
    binding=snapshot_binding(workspace,name,bundle)
    common={"snapshot":name,"mode":"identities"}
    if query.get("detail") or query.get("export"):
        if query.get("binding")!=binding:
            raise ValueError("Snapshot changed; reopen identity review")
        if query.get("export")=="1":
            return page("Profile identities",intro("Private identity report","Exact observed names and bodies. Keep private.",picker)+private_export("identity-collisions",{"snapshot":name,"groups":rows}),workspace.nav(name))
        try:
            i=int(query["detail"])
        except (ValueError,KeyError):
            raise ValueError("Invalid identity selector") from None
        if not 0<=i<len(rows):
            raise ValueError("Unknown identity group")
        row=rows[i]
        details='<p>Distinct exact names are not aliases. No case or whitespace normalization is applied.</p>'+table(("Function","Scope","View","Exact name","Captured evidence"),[
            tr(e(persona_label(r["persona"])),e(r["scope_name"]),e(pretty(r["view"])),e(r["identity"]),raw(r["observations"])) for r in row["observations"]],search=True)
        if row["unresolved_individual_responses"]:
            details += '<h3>Unresolved individual responses</h3><p>Requested and returned names remain separate. A returned name does not qualify the requested identity.</p>'
            details += table(("Function","Scope","View","Requested","Returned","Both names in exact collection context",""),[
                tr(e(persona_label(r["persona"])),e(r["scope_name"]),e(pretty(r["view"])),e(r["requested_identity"]),e(r["returned_identity"]),
                   "Yes" if r["both_names_observed_in_context"] else "Not established",
                   f'<button class="quiet inspect-trigger" data-inspect data-inspect-url="{url(root,"assessment",snapshot=name,mode="keyed",persona=r["persona"],scope=r["scope"],module=row["module"],identity=r["requested_identity"],view=r["view"],detail="1",binding=binding)}">Inspect response</button>')
                for r in row["unresolved_individual_responses"]],search=True)
        return '<template data-advisor-evidence><div class="inspector-title"><h2>'+e(module_label(row["module"]))+'</h2></div>'+details+'</template>'
    module=query.get("module","")
    state=query.get("state","all")
    if state not in ("all","same_context","separate_context","individual_only"):
        raise ValueError("Invalid identity context")
    selected=[(i,r) for i,r in enumerate(rows) if (not module or r["module"]==module) and
              (state=="all" or (state=="same_context" and r["same_context_collisions"]>0)
               or (state=="separate_context" and r["collection_collision_observed"] and not r["same_context_collisions"])
               or (state=="individual_only" and not r["collection_collision_observed"]))]
    body=intro("Similar profile names","Find distinct captured names and unresolved individual name responses. Returned names alone never establish an alias or collection collision.",picker)
    if rows:
        body+='<p class="compact-review-summary">'+" · ".join('<strong>'+str(value)+'</strong> '+label for label,value in (
            ("collection collision groups",sum(r["collection_collision_observed"] for r in rows)),
            ("individual-only groups",sum(not r["collection_collision_observed"] for r in rows)),
            ("same-context groups",sum(r["same_context_collisions"]>0 for r in rows)),
            ("unresolved individual reads",sum(len(r["unresolved_individual_responses"]) for r in rows))))+'</p>'
    body+=(f'<form class="filter-bar" action="{e(root+"assessment")}" method="get">'
           f'<input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="identities">'
           +select("module",[("","All modules")]+[(m,module_label(m)) for m in sorted({r["module"] for r in rows})],module,"Module")
           +select("state",[("all","All groups"),("same_context","Same context"),("separate_context","Separate contexts only"),("individual_only","Individual response mismatch only")],state,"Context")
           +'<button type="submit">Filter</button></form>')
    if selected:
        body+=table(("Module","Exact names","Relationship","Contexts","Same-context collisions","Unresolved individual reads",""),[
            tr(e(module_label(r["module"])),e(" / ".join(r["identities"]) or "No collection names observed"),badge(pretty(r["relationship"])),str(r["context_count"]),str(r["same_context_collisions"]),str(len(r["unresolved_individual_responses"])),
               f'<button class="quiet inspect-trigger" data-inspect data-inspect-url="{url(root,"assessment",**common,detail=i,binding=binding)}">Inspect</button>') for i,r in selected],search=True)
    elif rows:
        body+='<section><h2>No identity groups match these filters</h2>'
        body+=f'<p><a href="{url(root,"assessment",**common)}">Show all identity groups</a></p></section>'
    else:
        body+='<section><h2>No identity groups identified in captured evidence</h2><p>No collision or unresolved individual name group was identified by this review. This does not establish complete identity coverage.</p>'
        body+=f'<p><a href="{url(root,"coverage",snapshot=name)}">Review capture coverage</a></p></section>'
    body+=f'<p><a href="{url(root,"assessment",**common,export="1",binding=binding)}">Export private identity evidence</a></p>'
    return page("Profile identities",body,workspace.nav(name))
