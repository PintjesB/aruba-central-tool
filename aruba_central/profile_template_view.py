"""Build private literal review templates from explicitly selected fields."""
import json
from .profile_template import profile_template,template_field_choices
from .audit_rule_collections import evaluate_collection
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,table,tr,pretty,persona_label,module_label
from .history_view import private_export

def template_selector_choices(bundle,source,scope,module,target):
    """Suggest exact captured selectors; never copy values into suggestions."""
    from collections import Counter
    def scopes(entry):
        rows=entry.get("scopes",[])
        counts=Counter(str(s["id"]) for s in rows)
        return sorted((str(s["id"]),s["kind"]+" / "+(s.get("name") or str(s["id"]))) for s in rows if counts[str(s["id"])]==1)
    target_entry=bundle["results"][target]
    if source=="Library":
        modules=bundle.get("library",{}).get("modules",{})
        views=[modules.get(module,{})]
        source_scopes=[]
    else:
        entry=bundle["results"].get(source,{})
        modules=entry.get("modules",{})
        source_scopes=scopes(entry)
        matches=[row for row in modules.get(module,{}).get("scope_results",[]) if str(row["scope"])==scope]
        views=[matches[0].get("effective_view",{})] if len(matches)==1 else []
    def identities(views):
        return sorted({identity for view in views if view.get("status")=="list_parsed" for identity in view.get("profiles",{})})[:500]
    targets=[r.get("effective_view",{}) for r in target_entry["modules"].get(module,{}).get("scope_results",[])]
    return {"source_scope":source_scopes,"cohort":scopes(target_entry),
            "module":[(m,module_label(m)) for m in sorted(set(modules)&set(target_entry["modules"]))],
            "identity":[(i,i) for i in identities(views)],"target_identity":[(i,i) for i in identities(targets)]}

def profile_template_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Profile field templates","Reuse explicitly selected literal settings as audit rules. No configuration is changed. Do not select credential or secret fields.",picker)
    personas=sorted(bundle["results"])
    if not personas:return page("Configuration assessment",body,workspace.nav(name))
    target=query.get("target_persona") or personas[0]
    if target not in personas:raise ValueError("Unknown target function")
    source=query.get("source_persona","Library")
    module=query.get("module","layer2-vlan")
    scope=query.get("source_scope","");identity=query.get("identity","")
    cohort=query.get("cohort","");fields=query.get("fields","")
    body+=f'<section><form method="get" id="profile-template-form" class="filter-bar" action="{e(root+"assessment")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="profile-template">'
    body+=select("source_persona",[("Library","Library")]+[(p,persona_label(p)) for p in personas],source,"Source function")
    body+=select("target_persona",[(p,persona_label(p)) for p in personas],target,"Target function")
    selectors=template_selector_choices(bundle,source,scope,module,target)
    for key,label,value in (("source_scope","Source scope ID (empty for Library)",scope),("module","Exact configuration family",module),("identity","Source profile identity",identity),("target_identity","Target identity (optional)",query.get("target_identity","")),("cohort","Target scope ID (optional)",cohort)):
        body+=f'<label>{e(label)}<input name="{key}" list="template-{key}" value="{e(value)}" maxlength="256" {"required" if key in ("module","identity") else ""}></label>'
        body+=f'<datalist id="template-{key}">'+"".join(f'<option value="{e(sid)}" label="{e(label)}"></option>' for sid,label in selectors[key])+'</datalist>'
    body+='<button name="operation" value="context" formnovalidate>Refresh context choices</button><p class="muted">Suggestions use captured selectors only (up to 500 profile identities). Enter other exact identities manually.</p>'
    body+=f'<label>Explicit field paths, one per line<textarea name="fields" rows="4" maxlength="4096">{e(fields)}</textarea></label><label>Template name<input name="name" maxlength="100" value="{e(query.get("name","Profile field review"))}" required></label><button name="operation" value="inspect">Inspect source fields</button><button name="operation" value="build">Build review template</button></form></section>'
    if query.get("operation")=="context":
        return page("Configuration assessment",body,workspace.nav(name),context_title="Profile field templates")
    if identity and query.get("operation")=="inspect":
        if source not in ("Library",*personas) or source=="Library" and scope:raise ValueError("Invalid source context")
        choices=template_field_choices(bundle,source,scope,module,identity)
        body+='<section><h2>Captured field paths</h2><p>'+e(pretty(choices["state"]))+'. Select only settings intended for reuse. Values are not displayed here.</p>'
        body+=table(("Field path","Select"),[tr(e(path),f'<button type="button" data-template-field="{e(path)}">Add field</button>') for path in choices["paths"]])
        if choices["truncated"]:body+='<p class="note">Field list is bounded; type other exact paths manually.</p>'
        body+="""<script>
        (()=>{
          const input=document.querySelector('#profile-template-form textarea[name=fields]');
          document.querySelectorAll('[data-template-field]').forEach(button=>button.addEventListener('click',()=>{
            const paths=input.value.split(/\\r?\\n/).map(p=>p.trim()).filter(Boolean);
            const next=Array.from(new Set([...paths,button.dataset.templateField]));
            if(next.length>30||next.join('\\n').length>4096){button.textContent='Limit reached';return;}
            input.value=next.join('\\n');button.textContent='Added';
          }));
        })();
        </script></section>"""
    if fields and identity and query.get("operation")!="inspect":
        if len(fields)>4096:raise ValueError("Field selection too large")
        document=profile_template(bundle,source,scope,module,identity,[p.strip() for p in fields.splitlines() if p.strip()],target,cohort=cohort,name=query.get("name","Profile field review"),target_identity=query.get("target_identity") or None)
        report=evaluate_collection(bundle,document)
        body+='<section><h2>Prospective literal field review</h2><p>These comparisons describe observed values, not prospective behavior or deployment readiness.</p>'+table(("Rule","Selected value","Observed results"),[tr(e(rule["field"]),e(json.dumps(rule["expected"],ensure_ascii=False)),e(json.dumps(result["counts"],ensure_ascii=False))) for rule,result in zip(document["rules"],report["rules"])])
        body+=f'<form method="post" action="{e(root+"audit-collection")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="collection" value="{e(json.dumps(document,ensure_ascii=False))}"><button name="operation" value="save">Save reusable field template</button></form>'
        body+=private_export("private-profile-field-template",document)+'</section>'
    return page("Configuration assessment",body,workspace.nav(name),context_title="Profile field templates")
