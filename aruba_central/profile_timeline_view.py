"""Inspect exact profile history from selected private captures."""
from .profile_timeline import profile_timeline
from .workspace_views import load,url,select
from .tool_start import choice_field,refresh_button
from .workspace_ui import e,page,intro,table,tr,pretty,property_table,diff_table,inspect
from .history_view import private_export

def timeline_identities(bundle,persona,scope,module):
    """Exact names returned in the selected Library or effective collection."""
    if persona=="Library":views=[(bundle.get("library") or {}).get("modules",{}).get(module,{})]
    else:views=[r.get("effective_view",{}) for r in bundle["results"].get(persona,{}).get("modules",{}).get(module,{}).get("scope_results",[]) if str(r["scope"])==scope]
    return sorted({str(i) for view in views if view.get("status")=="list_parsed" for i in view.get("profiles",{})})

def profile_timeline_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration drift","drift")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Profile history","Track one exact effective or Library profile through up to ten saved captures. Confirm tenant continuity explicitly; gaps stop change comparisons.",picker)
    persona=query.get("persona","Library");scope=query.get("scope","")
    module=query.get("module","");identity=query.get("identity","")
    modules=sorted({m for entry in bundle["results"].values() for m in entry["modules"]}|set((bundle.get("library") or {}).get("modules",{})))
    if persona not in ("Library",*bundle["results"]) or module and module not in modules:raise ValueError("Unknown timeline selection")
    confirmed=query.get("confirmed")=="yes"
    selection=f'<form class="filter-bar" data-refresh-on="persona scope module" method="get" action="{e(root+"drift")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="timeline">'
    from .workspace_ui import persona_label,module_label
    selection+=select("persona",[("Library","Shared Library")]+[(p,persona_label(p)) for p in sorted(bundle["results"])],persona,"Profiles from")+select("module",[("", "Choose a type")]+[(m,module_label(m)) for m in modules],module,"Profile type")
    scopes=[(str(v["id"]),v["kind"].capitalize()+" / "+str(v.get("name") or v["id"])) for v in bundle["results"].get(persona,{}).get("scopes",[])]
    observed=timeline_identities(bundle,persona,scope,module)
    if query.get("operation")=="context":
        scope=scope if scope in dict(scopes) else ""
        identity=identity if identity in observed else ""
    if persona!="Library":selection+=choice_field("scope","Device or scope",scope,sorted(scopes,key=lambda item:item[1].casefold()),placeholder="Choose a device or scope")
    if module and (scope or persona=="Library"):selection+=choice_field("identity","Profile",identity,[(value,value) for value in observed],placeholder="Choose a profile")
    ready=bool(module and (scope or persona=="Library"))
    selection+=refresh_button("Next")
    selection+=(f'<label><span><input type="checkbox" name="confirmed" value="yes" {"checked" if confirmed else ""} required> All snapshots are from the same tenant</span></label><button>Show history</button>' if ready else "")+'</form>'
    if not ready:selection+='<p class="filter-hint">Choose '+("a type" if not module else "a device or scope")+' to see its profiles.</p>'
    if module and identity and confirmed:
        from .config_app import audit_files,Workspace
        files=[p.name for p in audit_files(workspace.directory) if p.name!=name][:9]
        def captures():
            yield name,bundle
            # A separate workspace avoids replacing the active anchor cache.
            other=Workspace(workspace.directory)
            for filename in files:
                try:yield filename,other.reviewed_snapshot(filename)
                except (ValueError,OSError,KeyError,TypeError):yield filename,{}
        report=profile_timeline(name,bundle,captures(),persona,scope,module,identity,confirmed=True)
        context = persona_label(persona) if persona!="Library" else "Library"
        if scope:
            context += " / " + next((s.get("name") or s["id"] for s in bundle["results"][persona]["scopes"] if s["id"]==scope),scope)
        selection_label = "Change profile · " + context + " / " + module_label(module) + " / " + identity
        def observation_control(row):
            content=e(row.get("reason",""))+property_table(row["observation"])
            if row["differences"]:
                content+=diff_table(row["differences"],"Previous","Current")
            return (inspect("Captured profile observation",content,"Inspect observation")+
                    '<noscript><details><summary>Inspect observation</summary>'+content+'</details></noscript>')
        body+='<details id="history-selection"><summary>'+e(selection_label)+'</summary>'+selection+'</details>'
        body+='<section id="profile-timeline-results"><h2>Captured profile timeline</h2>'+table(("Capture","Definition state","Transition","Evidence"),[
            tr(e(r["captured_at"] or "Timestamp unavailable")+'<br><small>'+e(r["snapshot"])+'</small>'+ (f'<br><a href="{url(root,"drift",snapshot=r["snapshot"],mode="timeline",persona=persona,scope=scope,module=module,identity=identity)}">Open capture as anchor</a>' if r["observation"] is not None else ""),e(pretty(r["state"])),e(pretty(r["transition"])),
               observation_control(r)) for r in report["rows"]],search=True,mobile_records=True)
        body+=private_export("private-profile-timeline",{"selection":{"persona":persona,"scope":scope,"module":module,"identity":identity},"report":report})+'</section>'
    else:
        body+='<section>'+selection+'</section>'
    return page("Configuration drift",body,workspace.nav(name),context_title="Profile history")
