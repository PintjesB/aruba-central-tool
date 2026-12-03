"""Inspect exact profile history from selected private captures."""
from .profile_timeline import profile_timeline
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,table,tr,pretty,property_table,diff_table,inspect
from .history_view import private_export

def profile_timeline_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration drift","drift")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Profile history timeline","Track one exact effective or Library profile through up to ten saved captures. Confirm tenant continuity explicitly; gaps stop change comparisons.",picker)
    persona=query.get("persona","Library");scope=query.get("scope","")
    module=query.get("module","");identity=query.get("identity","")
    modules=sorted({m for entry in bundle["results"].values() for m in entry["modules"]}|set((bundle.get("library") or {}).get("modules",{})))
    if persona not in ("Library",*bundle["results"]) or module and module not in modules:raise ValueError("Unknown timeline selection")
    confirmed=query.get("confirmed")=="yes"
    selection=f'<form class="filter-bar" method="get" action="{e(root+"drift")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="timeline">'
    from .workspace_ui import persona_label,module_label
    selection+=select("persona",[("Library","Library")]+[(p,persona_label(p)) for p in sorted(bundle["results"])],persona,"Function")+select("module",[("", "Select family")]+[(m,module_label(m)) for m in modules],module,"Profile family")
    selection+=f'<label>Scope ID<input name="scope" value="{e(scope)}" maxlength="128"></label><label>Profile identity<input name="identity" value="{e(identity)}" maxlength="512" required></label><label><span><input type="checkbox" name="confirmed" value="yes" {"checked" if confirmed else ""} required> Same tenant</span></label><button>Trace history</button></form>'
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
    return page("Configuration drift",body,workspace.nav(name),context_title="Profile history timeline")
