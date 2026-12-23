"""Reusable JSON rule collection editor and bounded evaluation."""
import json
from .audit_rule_collections import evaluate_collection,compose_collections,rebind_collection
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,table,tr,pretty,metrics,audit_rule_criteria,FormValidationError,persona_label
from .history_view import private_export
from .audit_collection_editor import editor_html, EDITOR_CSS
from .audit_collection_history import MATCH,DIFFERENCE

def review_priority(row):
    status=row["status"]
    return 0 if status in DIFFERENCE else 2 if status in MATCH else 1

EXAMPLE={"schema":1,"kind":"configuration_audit_rules","name":"Example review","rules":[{"name":"Explicit VLAN ID","persona":"ACCESS_SWITCH","module":"layer2-vlan","field":"vlan","operator":"equals","expected":20}]}

def collection_view(workspace,query,document=None,*,draft=None,error=""):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Saved audit rules","Review reusable configuration checks against captured evidence.",picker)
    heading=body
    history_error=""
    collection_url=url(root,"assessment",snapshot=name,mode="audit-collections")
    from .local_audit_collections import list_collections,read_collection
    saved=query.get("collection_id","")
    if saved and document is None:
        document=read_collection(workspace.directory,saved)
    records=list_collections(workspace.directory)
    combined=query.get("combine","")
    if combined:
        ids=combined.split(",")
        if len(set(ids))!=len(ids):raise ValueError("Select distinct saved collections")
        document=compose_collections([read_collection(workspace.directory,i) for i in ids],query.get("combined_name","Combined review"))
        saved=""
    if saved and document is not None and query.get("rebind")=="preview":
        if query.get("rebind_confirmed")!="yes":raise ValueError("Confirm explicit target mapping")
        mappings={}
        for i,rule in enumerate(document["rules"]):
            persona=query.get(f"target_persona_{i}")
            scope=query.get(f"target_scope_{i}")
            identity=query.get(f"target_identity_{i}","")
            if scope=="all":scope=""
            if query.get(f"identity_mode_{i}")=="all":identity=""
            elif query.get(f"identity_mode_{i}")!="exact" or not identity.strip():
                raise ValueError("Choose exact target identity or all profiles")
            mappings[rule["name"]]={"persona":persona,"scope":scope,"identity":identity}
        document=rebind_collection(bundle,document,mappings,query.get("rebind_name","Rebound collection"))
        saved=""
        body+='<p class="note">Rebound review prepared. Evaluate the new selectors and save a separate local copy if desired. The original is unchanged.</p>'
    if query.get("collection_task")=="edit" or draft is not None:
        body=intro("Edit audit collection" if document else "Create audit collection","",picker)
        body+=f'<div class="workspace-actions"><a href="{collection_url}">Saved collections</a></div>'
        body+='<section>'+editor_html(root,name,workspace.csrf,bundle,document,draft=draft,error=error,pending=bool(document and not saved) or draft is not None)+'</section>'
        return page("Configuration assessment",body,workspace.nav(name),extra_css=EDITOR_CSS,context_title="Saved audit rules")
    if saved and document is not None:
        from .profile_template_view import template_selector_choices
        choices = {}
        for module in sorted({rule["module"] for rule in document["rules"]}):
            choices[module] = {}
            for persona, entry in sorted(bundle["results"].items()):
                if module not in entry["modules"]:
                    continue
                context = template_selector_choices(bundle, "Library", "", module, persona)
                choices[module][persona] = {"scope": [("all", "All scopes")] + context["cohort"],
                                            "identity": context["target_identity"]}
        body+=f'<details class="context-help"><summary>Reuse in this customer workspace</summary><p>Explicitly select target function, scope and profile for every rule. Choose captured scope and identity suggestions or enter exact selectors. No scope names are automatically mapped.</p><form id="audit-rebind-form" data-rebind-choices="{e(json.dumps(choices, ensure_ascii=False))}" method="post" action="{e(root+"audit-collection")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="collection_id" value="{e(saved)}"><input type="hidden" name="operation" value="rebind">'
        body+='<label>New collection name<input name="rebind_name" value="Rebound collection" maxlength="100" required></label>'
        for i,rule in enumerate(document["rules"]):
            functions=[p for p,entry in sorted(bundle["results"].items()) if rule["module"] in entry["modules"]]
            body+=f'<fieldset data-rebind-module="{e(rule["module"])}" data-rebind-index="{i}"><legend>'+e(rule["name"])+'</legend><p class="muted">'+e(rule["module"])+' · original scope '+e(rule.get("scope","All"))+' · original identity '+e(rule.get("identity","All"))+'</p>'
            body+=select(f"target_persona_{i}",[("","Choose target function")]+[(p,persona_label(p)) for p in functions],"","Function")
            body+=f'<label>Target scope ID or all<input name="target_scope_{i}" list="rebind-scope-{i}" maxlength="256" required></label><datalist id="rebind-scope-{i}"><option value="all" label="All scopes"></option></datalist>'
            body+=select(f"identity_mode_{i}",[("","Choose identity mode"),("exact","Exact identity"),("all","All profiles")],"","Profile selection")
            body+=f'<label>Exact profile identity<input name="target_identity_{i}" list="rebind-identity-{i}" maxlength="256"></label><datalist id="rebind-identity-{i}"></datalist></fieldset>'
        body+='<label><span><input type="checkbox" name="rebind_confirmed" value="yes" required> Confirm every target mapping</span></label><button>Preview rebound collection</button></form></details>'
        body+="""<script>
        (()=>{
            const form=document.getElementById('audit-rebind-form');
            const choices=JSON.parse(form.dataset.rebindChoices);
            form.querySelectorAll('[data-rebind-index]').forEach(fieldset=>{
                const i=fieldset.dataset.rebindIndex;
                const persona=form.elements['target_persona_'+i];
                const scope=form.elements['target_scope_'+i];
                const identity=form.elements['target_identity_'+i];
                const mode=form.elements['identity_mode_'+i];
                const confirmation=form.elements.rebind_confirmed;
                function fill(id, rows) {
                    const list=document.getElementById(id);
                    list.replaceChildren(...rows.map(([value,label])=>{
                        const option=document.createElement('option');
                        option.value=value;option.label=label;return option;
                    }));
                }
                function update() {
                    const context=choices[fieldset.dataset.rebindModule]?.[persona.value];
                    fill('rebind-scope-'+i,context?.scope || [['all','All scopes']]);
                    fill('rebind-identity-'+i,context?.identity || []);
                }
                persona.addEventListener('change',()=>{
                    scope.value='';identity.value='';mode.value='';
                    confirmation.checked=false;update();
                });
                [scope,identity,mode].forEach(el=>el.addEventListener('input',()=>{
                    confirmation.checked=false;
                }));
                update();
            });
        })();
        </script>"""
    if document is None:
        body+=f'<div class="workspace-actions"><a class="button primary" href="{url(root,"assessment",snapshot=name,mode="audit-collections",collection_task="edit")}">Create or import collection</a></div>'
        body+='<section><h2>Saved reusable collections</h2>'+table(("Collection","Rules","Review"),[
            tr(e(r["name"]),str(r["rules"]),f'<a href="{url(root,"assessment",snapshot=name,mode="audit-collections",collection_id=r["id"])}">Open and evaluate</a>') for r in records],search=True,empty_text="No saved audit rules yet. Create a collection, or start with Check a setting everywhere.")+'</section>'
    elif saved:
        body+=f'<div class="workspace-actions"><a href="{collection_url}">Saved collections</a><a class="button" href="{url(root,"assessment",snapshot=name,mode="audit-collections",collection_id=saved,collection_task="edit")}">Edit a copy</a></div>'
    else:
        body+='<details class="audit-result-editor"><summary>Edit collection</summary>'+editor_html(root,name,workspace.csrf,bundle,document,pending=True)+'</details>'
        body+=f'<div class="workspace-actions"><a href="{collection_url}">Saved collections</a><span class="muted">Not saved locally</span></div>'
    if saved and document is not None:body+=private_export("private-audit-rule-collection",document)
    if len(records)>=2:
        body+=f'<details class="context-help"><summary>Combine saved collections</summary><p>Choose collections with distinct rule names. Preview and save a new local copy; originals remain unchanged.</p><form id="combine-audit-form" method="get" action="{e(root+"assessment")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="audit-collections"><input type="hidden" name="combine"><label>Combined name<input name="combined_name" maxlength="100" value="Combined review" required></label>'
        body+=''.join(f'<label><span><input type="checkbox" data-collection-id="{e(row["id"])}"> {e(row["name"])}</span></label>' for row in records)
        body+='<button>Preview combined rules</button><p role="status" id="combine-status"></p></form></details>'
        body+="""<script>
        (()=>{const form=document.getElementById('combine-audit-form');form.addEventListener('submit',event=>{
          const ids=Array.from(form.querySelectorAll('[data-collection-id]:checked')).map(el=>el.dataset.collectionId);
          if(ids.length<2||ids.length>10){event.preventDefault();document.getElementById('combine-status').textContent='Choose two to ten collections.';return;}
          form.elements.combine.value=ids.join(',');
        });})();
        </script>"""
    if saved:
        body+=f'<details class="context-help"><summary>Delete saved collection</summary><form method="post" action="{e(root+"audit-collection")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="operation" value="delete"><input type="hidden" name="collection_id" value="{e(saved)}"><label><span><input type="checkbox" name="confirmed" value="yes" required> Delete saved collection</span></label><button>Delete collection</button></form></details>'
    body+='<details class="context-help"><summary>Evidence limits</summary><p>Unmatched scopes remain unavailable. Missing or contradictory evidence never becomes a compliance verdict. Review exact selectors before reusing rules for another customer.</p></details>'
    if saved and document is not None:
        from .config_app import audit_files,SnapshotReadError,Workspace
        previous=query.get("previous","")
        choices=[(p.name,p.name) for p in audit_files(workspace.directory) if p.name!=name]
        if choices or previous:
            body+=f'<section><h2>Compare audit history</h2><form method="get" action="{e(root+"assessment")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="audit-collections"><input type="hidden" name="collection_id" value="{e(saved)}">'
            body+=select("previous",[("","Choose earlier capture")]+choices,previous,"Earlier capture")+'<label><span><input type="checkbox" name="confirmed" value="yes" required> Same tenant</span></label><button>Compare audit results</button></form>'
            report=None
            if previous and query.get("confirmed")=="yes":
                if previous not in dict(choices):
                    history_error="The comparison snapshot could not be opened. Choose an available earlier capture."
                else:
                    from .audit_collection_history import compare_collection
                    try:
                        report=compare_collection(Workspace(workspace.directory).reviewed_snapshot(previous),bundle,document,confirmed=True)
                    except SnapshotReadError:
                        history_error="The comparison snapshot could not be opened. Choose an available earlier capture."
                    except ValueError:
                        history_error="Choose an earlier, fresh snapshot from the same tenant with a matching API region and shared device evidence."
            if history_error:
                body+='<p class="note" role="alert">'+e(history_error)+'</p>'
            if report is not None:
                body+='<p>Literal outcome changes only; unpaired, missing and unqualified observations remain separate. Transition counts describe returned result rows, not all selected devices.</p>'+table(("Rule","Earlier state","Current state","Match to difference","Difference to match","Unqualified rows"),[tr(e(r["name"]),e(pretty(r["before_state"])),e(pretty(r["after_state"])),str(r["directions"].get("match_to_difference",0)),str(r["directions"].get("difference_to_match",0)),str(r["transitions"].get("comparison_unqualified",0))) for r in report["rules"]])
                coverage_rows=[]
                for result in report["rules"]:
                    for side,label in (("before","Earlier"),("after","Current")):
                        counts=result[side+"_device_evidence"]
                        values=[result[side+"_selected"],result[side+"_uncertain"]]
                        values.extend((counts or {}).get(k) for k in ("inspected_collections","unparsed_collections","inspected_without_result_rows","selected_not_inspected"))
                        coverage_rows.append(tr(e(result["name"]),label,e(pretty(result[side+"_state"])),
                                                 *(str(v) if v is not None else "Unavailable" for v in values)))
                body+='<h3>Historical comparison coverage</h3><p class="muted">Missing context is unavailable, not zero. Inspected collections can still contain incomplete results.</p>'+table(
                    ("Rule","Capture","Evaluation","Selected devices","Uncertain membership","Inspected collections","Unparsed collections","Inspected without rows","Not inspected"),
                    coverage_rows,search=True)
                for rule,result in zip(document["rules"],report["rules"]):
                    rows=[r for r in result["rows"] if r["state"]!="same_literal_outcome"]
                    if not rows:continue
                    body+='<details><summary>'+e(rule["name"])+' · '+str(len(rows))+' changed or unqualified observations</summary>'
                    def evidence_link(row,side,capture):
                        obs=row[side]
                        if obs is None:return "Unavailable"
                        href=url(root,"report",snapshot=capture,persona=rule["persona"],module=rule["module"],scope=row["scope"],identity=row["identity"],view="all")
                        return f'<a href="{href}">{e(pretty(obs["status"]))}</a>'
                    body+=table(("Scope / profile","Earlier","Current","Comparison"),[tr(e(row["scope"]+" / "+row["identity"]),evidence_link(row,"before",previous),evidence_link(row,"after",name),e(pretty(row["reason"] or row["direction"]))) for row in rows[:30]])
                    if len(rows)>30:body+='<p>Full bounded transitions are available in the private history export.</p>'
                    body+='</details>'
                body+=private_export("private-audit-history",{"before":previous,"after":name,"report":report})
            body+='</section>'
    if document is not None:
        support=body[len(heading):]
        body=heading
        report=evaluate_collection(bundle,document)
        body+='<section id="audit-rule-results"><h2>Rule results: '+e(document["name"])+'</h2>'+table(("Rule","Evaluation","Matches","Differences","Other evidence"),[
            tr(e(r["name"]),e(pretty(r["state"])),str(sum(r["counts"].get(k,0) for k in MATCH)),
               str(sum(r["counts"].get(k,0) for k in DIFFERENCE)),str(sum(v for k,v in r["counts"].items() if k not in MATCH|DIFFERENCE))) for r in report["rules"]],search=True)
        for rule,result in zip(document["rules"],report["rules"]):
            if "rows" not in result:continue
            body+='<details><summary>'+e(rule["name"])+' · '+str(len(result["rows"]))+' result rows</summary>'+audit_rule_criteria(rule)
            if "device_evidence" in result:
                counts=result["device_evidence"]
                body+='<p>'+str(result["selected_devices"])+' selected devices; '+str(result["uncertain_membership"])+' uncertain memberships. '+str(counts["inspected_collections"])+' collection contexts inspected; '+str(counts["unparsed_collections"])+' not parsed; '+str(counts["inspected_without_result_rows"])+' inspected without result rows; '+str(counts["selected_not_inspected"])+' selected devices not inspected. A missing result is not a match.</p>'
                body+='<p class="muted">Collection evidence: '+e(json.dumps(result["coverage"],ensure_ascii=False))+'</p>'
            else:
                body+='<p class="note">Device coverage unavailable: '+e(pretty(result["state"]))+'. No literal result is established.</p>'
            body+=table(("Scope","Profile","Evidence","Captured value"),[
                tr(e(row["scope"]),f'<a href="{url(root,"report",snapshot=name,persona=rule["persona"],module=rule["module"],scope=row["scope"],identity=row["identity"],view="all")}">{e(row["identity"])}</a>',e(pretty(row["status"])),e(json.dumps(row["value"],ensure_ascii=False)) if "value" in row else "Unavailable") for row in sorted(result["rows"],key=review_priority)[:20]])
            if len(result["rows"])>20:body+='<p>Showing up to 20 rows, prioritizing differences and unqualified evidence. Export the bounded result for remaining rows.</p>'
            body+='</details>'
        body+=private_export("private-audit-collection-result",{"snapshot":name,"collection":document,"report":report})+'</section>'
        body+=support
    rendered=page("Configuration assessment",body,workspace.nav(name),extra_css=EDITOR_CSS,context_title="Saved audit rules")
    if history_error:
        raise FormValidationError(rendered)
    return rendered
