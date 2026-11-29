"""Inspect exact profile history from selected private captures."""
from .profile_timeline import profile_timeline
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,metrics,table,tr,pretty,property_table,diff_table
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
    body+=f'<section><form class="filter-bar" method="get" action="{e(root+"drift")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="timeline">'
    body+=select("persona",[("Library","Library")]+[(p,p) for p in sorted(bundle["results"])],persona,"Function")+select("module",[("", "Select family")]+[(m,m) for m in modules],module,"Profile family")
    body+=f'<label>Scope ID<input name="scope" value="{e(scope)}" maxlength="128"></label><label>Profile identity<input name="identity" value="{e(identity)}" maxlength="512" required></label><label><span><input type="checkbox" name="confirmed" value="yes" required> Same tenant</span></label><button>Trace history</button></form></section>'
    if module and identity and query.get("confirmed")=="yes":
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
        body+='<section><h2>Captured profile timeline</h2>'+table(("Capture","Definition state","Transition","Evidence"),[
            tr(e(r["captured_at"] or r["snapshot"])+'<br><small>'+e(r["snapshot"])+'</small>'+ (f'<br><a href="{url(root,"drift",snapshot=r["snapshot"],mode="timeline",persona=persona,scope=scope,module=module,identity=identity)}">Open capture as anchor</a>' if r["observation"] is not None else ""),e(pretty(r["state"])),e(pretty(r["transition"])),
               '<details><summary>Inspect observation</summary>'+e(r.get("reason",""))+property_table(r["observation"])+
               (diff_table(r["differences"],"Previous","Current") if r["differences"] else "")+'</details>') for r in report["rows"]],search=True)
        body+=private_export("private-profile-timeline",{"selection":{"persona":persona,"scope":scope,"module":module,"identity":identity},"report":report})+'</section>'
    return page("Configuration drift",body,workspace.nav(name),context_title="Profile history timeline")
