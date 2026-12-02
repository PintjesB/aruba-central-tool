"""Private saved engineering project worklist."""
import json
from .engineering_projects import list_projects,project_review,compare_projects,revision_lineage
from .workspace_views import load,url
from .workspace_ui import e,page,intro,table,tr,pretty,property_table

def projects_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment",presets=False)
    if empty:return empty
    root,name,bundle,picker=loaded
    identity=query.get("project","")
    task=query.get("project_task","browse")
    if task not in ("browse","create","import") or (identity and task!="browse"):
        raise ValueError("Unknown project task")
    if task!="browse":
        picker=picker.replace("<noscript>",f'<input type="hidden" name="project_task" value="{e(task)}"><noscript>',1)
    body=intro("Engineering projects","",picker)
    body+='<nav class="project-tasks" aria-label="Project task">'+"".join(
        f'<a href="{url(root,"assessment",snapshot=name,mode="projects",project_task=key)}"'+(' aria-current="page"' if key==task else '')+'>'+e(label)+'</a>'
        for key,label in (("browse","Projects"),("create","New project"),("import","Import template")))+'</nav>'
    css=".project-tasks{display:flex;flex-wrap:wrap;gap:4px 16px;border-bottom:1px solid var(--line);margin:0 0 16px}.project-tasks a{padding:8px 2px;color:var(--muted);font-size:13px;font-weight:600;text-decoration:none;border-bottom:2px solid transparent}.project-tasks a[aria-current=page]{color:var(--accent);border-bottom-color:var(--accent)}.project-editor{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;max-width:680px}.project-editor label{min-width:0}.project-editor textarea{width:100%;min-width:0;max-width:100%}.project-editor input[type=file]{width:100%;min-width:0}.project-editor button{justify-self:start}.project-editor [role=status]:empty{display:none}"
    hidden=f'<input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}">'
    if task=="create":
        body+=f'<div><form class="project-editor" method="post" id="create-project-form" action="{e(root+"save-project")}">{hidden}<label>Project name<input name="name" maxlength="100" required></label><label>Review notes<textarea name="note" maxlength="2000" rows="3"></textarea></label><label>Import private selection JSON (optional)<input id="project-selection-file" type="file" accept=".json,application/json"></label><p id="project-import-status" role="status"></p><label>Selection manifest JSON<textarea name="manifest" maxlength="14000" rows="6" required></textarea></label><button>Save engineering project</button></form><p class="filter-hint">Import a validated selection manifest from Consolidation or paste its JSON.</p></div>'
        body+="""<script>
    (()=>{
      const input=document.getElementById('project-selection-file'),form=document.getElementById('create-project-form'),status=document.getElementById('project-import-status');
      input.addEventListener('change',async()=>{
        status.textContent='';
        try{
          const file=input.files[0];
          if(!file||file.size>32*1024*1024)throw Error();
          const data=JSON.parse(await file.text());
          const selection=data&&data.kind==='consolidation_selection'?data:data&&data.selection_manifest;
          if(!selection||selection.kind!=='consolidation_selection')throw Error();
          const payload=JSON.stringify(selection);
          if(new TextEncoder().encode(payload).length>14000)throw Error();
          form.elements.manifest.value=payload;
          status.textContent='Selection loaded. Save to validate against the exact original capture.';
        }catch(error){status.textContent='Invalid or oversized selection file. Existing form contents were retained.';}
      });
    })();
    </script>"""
        return page("Configuration assessment",body,workspace.nav(name),context_title="Engineering projects",extra_css=css)
    if task=="import":
        body+=f'<div><form class="project-editor" method="post" id="portable-template-form" action="{e(root+"project-template")}">{hidden}<label>Import template JSON<input id="portable-template-file" type="file" accept=".json,application/json"></label><label>Portable review template JSON<textarea name="template" maxlength="16000" rows="4" required></textarea></label><p id="portable-template-status" role="status"></p><button name="operation" value="map">Choose target proposals</button></form><p class="filter-hint">Map review intent to this capture. Every selection is independently validated.</p></div>'
        body+="""<script>
    (()=>{const file=document.getElementById('portable-template-file'),form=document.getElementById('portable-template-form'),status=document.getElementById('portable-template-status');
      file.addEventListener('change',async()=>{try{
        const chosen=file.files[0];if(!chosen||chosen.size>16000)throw Error();
        const doc=JSON.parse(await chosen.text());if(!doc||doc.kind!=='portable_review_template')throw Error();
        form.elements.template.value=JSON.stringify(doc);status.textContent='Template loaded. Choose target proposals to validate it.';
      }catch(error){status.textContent='Invalid template file. Existing form contents were retained.';}});
    })();
    </script>"""
        return page("Configuration assessment",body,workspace.nav(name),context_title="Engineering projects",extra_css=css)
    rows=[]
    records=list_projects(workspace.directory)
    for r in records:
        link=f'<a href="{url(root,"assessment",snapshot=name,mode="projects",project=r["id"])}">Open project</a>'
        rows.append(tr(e(r["name"])+(" <small>Revision</small>" if r.get("parent") else ""),e(r["manifest"].get("snapshot","Unknown")),link))
    if not identity:
        body+='<div data-no-section-index><h2 class="sr-only">Saved projects</h2>'+table(("Project","Bound snapshot","Review"),rows,search=True,mobile_records=True)+'</div>'
        return page("Configuration assessment",body,workspace.nav(name),context_title="Engineering projects",extra_css=css)
    if identity:
        selected=next((r for r in records if r["id"]==identity),None)
        if selected is None:raise ValueError("Unknown project")
        report=project_review(workspace,selected,include_plan=True)
        body+='<section><h2>'+e(selected["name"])+'</h2><p>'+e(pretty(report["state"]))+'</p><p style="white-space:pre-wrap">'+e(selected["note"])+'</p>'
        if report.get("plan") is not None:
            body+=project_preparation_view(root,selected["manifest"]["snapshot"],report["plan"],workspace.reviewed_snapshot(selected["manifest"]["snapshot"]))
        else:
            body+='<p class="note">Selection cannot be reconstructed. Resolve the saved capture or selection before proceeding.</p>'
        body+='<details><summary>Selection validation details</summary>'+property_table(report["validation"])+'</details>'
        lineage=revision_lineage(records,identity)
        if len(lineage["chain"])>1 or lineage["state"]!="complete":
            body+='<h3>Revision history</h3><p class="muted">Saved lineage: '+e(pretty(lineage["state"]))+'. Each revision remains independently bound to its capture.</p>'+table(("Revision","Project","Capture"),[
                tr(str(i),f'<a href="{url(root,"assessment",snapshot=name,mode="projects",project=r["id"])}">{e(r["name"])}</a>',e(r["manifest"].get("snapshot","Unknown"))) for i,r in enumerate(lineage["chain"],1)])
        related=[r for r in records if r["id"]==selected.get("parent") or r.get("parent")==identity]
        if selected.get("parent") and not any(r["id"]==selected["parent"] for r in related):body+='<p class="muted">Parent project no longer available.</p>'
        if related:
            body+='<h3>Revision relationships</h3>'+table(("Relationship","Project","Capture"),[
                tr("Parent" if r["id"]==selected.get("parent") else "Revision",f'<a href="{url(root,"assessment",snapshot=name,mode="projects",project=r["id"])}">{e(r["name"])}</a>',e(r["manifest"].get("snapshot","Unknown"))) for r in related])
        body+=f'<details><summary>Create independent revision</summary><p>Save a new independently validated selection. The original project is not modified; lineage is not proof of equivalent configuration.</p><form method="post" action="{e(root+"save-project")}">{hidden}<input type="hidden" name="parent" value="{e(identity)}"><label>Revision name<input name="name" maxlength="100" value="{e(selected["name"])}" required></label><label>Review notes<textarea name="note" rows="3" maxlength="2000"></textarea></label><label>Selection manifest JSON<textarea name="manifest" rows="6" maxlength="14000" required>{e(json.dumps(selected["manifest"],ensure_ascii=False))}</textarea></label><button>Save revision</button></form></details>'
        body+='<details><summary>Original selection manifest</summary><label>Selection JSON<textarea readonly rows="8">'+e(json.dumps(selected["manifest"],indent=2,ensure_ascii=False))+'</textarea></label></details>'
        choices=[(r["id"],r["name"]+" / "+r["manifest"].get("snapshot","Unknown")) for r in records if r["id"]!=identity]
        if choices:
            from .workspace_views import select
            other=query.get("compare","")
            body+=f'<h3>Compare saved selections</h3><form method="get" action="{e(root+"assessment")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="projects"><input type="hidden" name="project" value="{e(identity)}">'
            body+=select("compare",[("","Choose project")]+choices,other,"Baseline project")+'<button>Compare selections</button></form>'
            if other:
                baseline=next((r for r in records if r["id"]==other and r["id"]!=identity),None)
                if baseline is None:raise ValueError("Unknown comparison project")
                comparison=compare_projects(workspace,baseline,selected)
                body+='<p>'+e(pretty(comparison["state"]))+' · Both selections must independently validate against the same exact snapshot before comparing proposal IDs.</p>'
                if comparison["rows"]:
                    definitions={f["id"]:f for f in workspace.consolidation_snapshot(workspace.reviewed_snapshot(selected["manifest"]["snapshot"]))}
                    def label(row):
                        finding=definitions.get(row["id"],{})
                        return e(finding.get("module","")+" / "+finding.get("identity",row["id"]))
                    body+=table(("Proposal","Change","Baseline destination","Current destination"),[tr(label(row),e(pretty(row["state"])),e(row["before"] or "None"),e(row["after"] or "None")) for row in comparison["rows"]],search=True)
        if report["state"]=="review_gates_passed":
            from .history_view import private_export
            body+=private_export("private-project-selection",{"selection_manifest":selected["manifest"]})
            if len(selected["manifest"]["selections"])<=30:
                body+=f'<p><a class="button" href="{url(root,"project-template-json",project=identity)}">Download portable review template</a></p>'
            body+=f'<p><a class="button" href="{url(root,"assessment",snapshot=selected["manifest"]["snapshot"],mode="projects",project=identity)}">Open original capture</a></p>'
            body+=f'<p><a class="button" href="{url(root,"project-review-xlsx",project=identity)}">Export reconstructed project to Excel</a></p>'
            from .config_app import audit_files
            from .workspace_views import select
            choices=[(p.name,p.name) for p in audit_files(workspace.directory) if p.name!=selected["manifest"]["snapshot"]]
            if choices:
                body+='<h3>Compare against another capture</h3><p>Use a fresh capture from the same tenant. The original selection is reconstructed before comparison. Review-only, not deployment verification.</p>'
                body+=f'<form method="post" action="{e(root+"verify-plan")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="manifest" value="{e(json.dumps(selected["manifest"],ensure_ascii=False))}">'
                body+=select("snapshot",choices,name if name in dict(choices) else choices[0][0],"Comparison capture")
                body+='<label><span><input type="checkbox" name="confirmed" value="yes" required> Both captures are from the same tenant</span></label><button name="operation" value="revalidate">Revalidate plan</button><button name="operation" value="verify">Compare manual change outcome</button></form>'
            else:
                body+='<p>Collect a separate fresh capture to revalidate or compare manual changes.</p>'
        body+=f'<form method="post" action="{e(root+"delete-project")}">{hidden}<input type="hidden" name="id" value="{e(identity)}"><label><span><input type="checkbox" name="confirmed" value="yes" required> Delete this local project</span></label><button>Delete project</button></form></section>'
    return page("Configuration assessment",body,workspace.nav(name),context_title="Engineering projects",extra_css=css)


def portable_template_view(workspace,snapshot,template,*,mappings=None,expected_binding=None):
    from .project_review_template import validate_template,template_candidate_options,rebind_project_template
    from .workspace_views import select
    slots=validate_template(template)
    bundle=workspace.reviewed_snapshot(snapshot)
    root="/"+workspace.token+"/"
    hidden=f'<input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(snapshot)}">'
    body=intro("Portable project template","Explicitly map review intent to this capture. No configuration equivalence, deployment or write approval is inferred.")
    if mappings is None:
        from .review_dispositions import snapshot_binding
        binding=snapshot_binding(workspace,snapshot,bundle)
        candidates=template_candidate_options(template,workspace.consolidation_snapshot(bundle))
        body+=f'<section><form method="post" action="{e(root+"project-template")}">{hidden}<input type="hidden" name="binding" value="{e(binding)}"><input type="hidden" name="template" value="{e(json.dumps(template,ensure_ascii=False))}">'
        for slot,row in zip(slots,candidates):
            body+='<fieldset><legend>'+e("Slot "+str(slot["slot"])+" / "+slot["persona"]+" / "+slot["module"]+" / "+pretty(slot["action"])+" / "+pretty(slot["placement"]))+'</legend>'
            choices=[("","Choose exact target proposal")]+[(json.dumps({"slot":slot["slot"],"id":o["id"],"destination":o["destination"]},separators=(",",":")),o["label"]) for o in row["options"]]
            body+=select("slot_"+str(slot["slot"]),choices,"","Target proposal and placement")
            if not row["options"]:body+='<p class="note">No eligible target proposal observed in this capture.</p>'
            if row["truncated"]:body+='<p class="note">Only the first 100 candidates are displayed. Additional possibilities are not assessed by this selector.</p>'
            body+='</fieldset>'
        body+='<label><span><input type="checkbox" name="confirmed" value="yes" required> I explicitly selected every target proposal</span></label><button name="operation" value="preview">Validate mapped selection</button></form></section>'
    else:
        report=rebind_project_template(workspace,snapshot,template,mappings,expected_binding=expected_binding)
        body+='<section><h2>Independently validated target review</h2>'+property_table(report["validation"])
        body+=f'<form method="post" action="{e(root+"save-project")}">{hidden}<input type="hidden" name="manifest" value="{e(json.dumps(report["selection_manifest"],ensure_ascii=False))}"><label>Project name<input name="name" maxlength="100" required></label><label>Review notes<textarea name="note" maxlength="2000"></textarea></label><button>Save separate target project</button></form></section>'
    return page("Configuration assessment",body,workspace.nav(snapshot),context_title="Portable project template")


def project_preparation_view(root,snapshot,plan,bundle=None):
    from .migration_review_sequence import project_preparation_summary
    from .workspace_ui import metrics,badge
    from .history_view import private_export
    summary=project_preparation_summary(plan)
    body='<h3>Project preparation</h3><p>Selection export gates passed for the original capture. Fresh evidence, operational validation and lab qualification are not established.</p>'
    body+=metrics([("Review proposals",len(summary["rows"]),"Reconstructed selection"),
        ("Captured blockers",summary["counts"].get("captured_review_blockers",0),"Proposals requiring investigation"),
        ("Fresh evidence required",summary["counts"].get("fresh_evidence_required",0),"No specific captured preparation blockers"),
        ("Uncertain recipient pairs",summary["uncertain_recipient_pairs"],"Not unique devices")])
    body+='<h4>Preparation and cleanup sequence</h4><p>Review destination prerequisites first. Cleanup is listed in reverse dependency order for review only; it is not authorized.</p>'
    rows=[]
    for row in summary["rows"]:
        links=[]
        for scope in row["source_scopes"][:5]:
            links.append(f'<a href="{url(root,"impact",snapshot=snapshot,persona=row["persona"],scope=scope,module=row["module"],identity=row["identity"])}">Source {e(scope)}</a>')
        if len(row["source_scopes"])>5:links.append(e(str(len(row["source_scopes"])-5)+" more in private export"))
        gaps=f'{row["direct_gaps"]}/{row["direct_observations"]} direct · {row["downstream_gaps"]}/{row["downstream_observations"]} downstream'
        if row["prerequisite_review_truncated"]:gaps+=" · Review limit reached"
        rows.append(tr(str(row["position"])+" / "+str(row["cleanup_position"]),e(row["module"]+" / "+row["identity"])+"<small>"+e(row["persona"]+" / "+pretty(row["action"]))+"</small>",
            e(row["destination"]),str(row["known_recipients"])+" known / "+str(row["uncertain_recipients"])+" uncertain / "+str(row["additional_recipients"])+" additional",
            e(gaps),badge(pretty(row["state"]))+"<small>"+e("; ".join(pretty(r) for r in row["reasons"]))+"</small>",
            "<br>".join(links)))
    body+=table(("Prepare / cleanup","Profile","Destination","Recipient observations","Prerequisite gaps","Next action","Inspect"),rows,search=True)
    body+='<p class="note">Do not perform configuration changes from this review. A new capture and independent live verification remain necessary.</p>'
    if bundle is not None:
        from .migration_review_baseline import migration_baseline
        baseline=migration_baseline(bundle,plan)
        body+='<h4>Original state and recovery review evidence</h4><p>Private literal observations from the original capture. Missing evidence is not absence. No executable operations or rollback instructions are generated.</p>'+table(
            ("Profile","Captured contexts","Observed present","Count-confirmed absent","Other evidence","Assignment qualification"),[
                tr(e(r["module"]+" / "+r["identity"]),str(len(r["captured_contexts"])),str(r["states"].get("present",0)),
                   str(r["states"].get("absent",0)),str(sum(n for k,n in r["states"].items() if k not in ("present","absent"))),
                   e(pretty(r["assignment_collection_state"]))+"<small>"+str(r["conflicting_assignment_identities"])+" conflicting identities</small>")
                for r in baseline["rows"]])
        body+=private_export("private-migration-review-baseline",baseline)
    return body+private_export("private-project-preparation",{"snapshot":snapshot,"summary":summary})
