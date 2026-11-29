"""Private saved engineering project worklist."""
import json
from .engineering_projects import list_projects,project_review
from .workspace_views import load,url
from .workspace_ui import e,page,intro,table,tr,pretty,property_table

def projects_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Engineering projects","Save validated review selections and notes locally. Reopen against their original snapshot binding; no execution state is stored.",picker)
    hidden=f'<input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}">'
    body+=f'<section><h2>Create project</h2><form method="post" action="{e(root+"save-project")}">{hidden}<label>Project name<input name="name" maxlength="100" required></label><label>Review notes<textarea name="note" maxlength="2000" rows="3"></textarea></label><label>Selection manifest JSON<textarea name="manifest" maxlength="14000" rows="6" required></textarea></label><button>Save engineering project</button></form><p>Use a downloaded consolidation selection manifest, including one from the combined optimizer.</p></section>'
    rows=[]
    for r in list_projects(workspace.directory):
        link=f'<a href="{url(root,"assessment",snapshot=name,mode="projects",project=r["id"])}">Open project</a>'
        rows.append(tr(e(r["name"]),e(r["manifest"].get("snapshot","Unknown")),link))
    body+='<section><h2>Saved projects</h2>'+table(("Project","Bound snapshot","Review"),rows,search=True)+'</section>'
    identity=query.get("project","")
    if identity:
        selected=next((r for r in list_projects(workspace.directory) if r["id"]==identity),None)
        if selected is None:raise ValueError("Unknown project")
        report=project_review(workspace,selected)
        body+='<section><h2>'+e(selected["name"])+'</h2><p>'+e(pretty(report["state"]))+'</p><p style="white-space:pre-wrap">'+e(selected["note"])+'</p>'+property_table(report["validation"])
        body+='<label>Original selection manifest<textarea readonly rows="8">'+e(json.dumps(selected["manifest"],indent=2,ensure_ascii=False))+'</textarea></label>'
        body+=f'<form method="post" action="{e(root+"delete-project")}">{hidden}<input type="hidden" name="id" value="{e(identity)}"><label><span><input type="checkbox" name="confirmed" value="yes" required> Delete this local project</span></label><button>Delete project</button></form></section>'
    return page("Configuration assessment",body,workspace.nav(name),context_title="Engineering projects")
