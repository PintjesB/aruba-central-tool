"""Customer-defined literal configuration checks; no arbitrary executable rules."""
import json
from .config_audit_rules import audit_rule,OPERATORS
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,table,tr,pretty,persona_label,module_label,FormValidationError,audit_rule_criteria

def captured_settings(entry,module,limit=300):
    """Setting paths returned for this type, as suggestions for an exact path."""
    paths=set()
    def walk(value,prefix,depth):
        for key,item in value.items():
            key=str(key)
            if "/" in key or len(paths)>=limit:continue
            path=prefix+key
            paths.add(path)
            if isinstance(item,dict) and depth<2:walk(item,path+"/",depth+1)
    for record in entry["modules"].get(module,{}).get("scope_results",[]):
        view=record.get("effective_view",{})
        if view.get("status")!="list_parsed":continue
        for body in view.get("profiles",{}).values():
            if isinstance(body,dict):walk(body,"",0)
    return sorted(paths)

def audit_rules_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment")
    if empty:return empty
    root,name,bundle,picker=loaded
    heading=intro("Check a setting everywhere","Check a captured effective setting.",picker)
    body=heading
    if not bundle["results"]:
        body+='<section><h2>Device configuration unavailable</h2><p>No device functions were captured. A missing result is not a match.</p></section>'
        return page("Configuration assessment",body,workspace.nav(name))
    persona=query.get("persona") or sorted(bundle["results"])[0]
    if persona not in bundle["results"]:raise ValueError("Unknown function")
    modules=sorted(bundle["results"][persona]["modules"])
    module=query.get("module") or (modules[0] if modules else "")
    if module and module not in modules:raise ValueError("Unknown module")
    scope=query.get("scope","");identity=query.get("identity","")
    path=query.get("field","")
    operator=query.get("operator","equals")
    value=query.get("expected","true")
    options={p:{"module":[(m,module_label(m)) for m in sorted(entry["modules"])],
                "scope":[("","All captured devices")]+[(s["id"],(s.get("name") or s["id"])+" / "+s["kind"]) for s in entry["scopes"]]} for p,entry in bundle["results"].items()}
    if scope and scope not in dict(options[persona]["scope"]):raise ValueError("Unknown audit cohort")
    try:
        initial=json.loads(value)
        kind=("null" if initial is None else "boolean" if isinstance(initial,bool)
              else "string" if isinstance(initial,str) else "number" if isinstance(initial,(int,float))
              else "json")
    except (ValueError,TypeError,RecursionError):
        initial=None
        kind="json"
    typed_value=json.dumps(initial if kind=="string" else value,ensure_ascii=True)
    form=(f'<form id="custom-audit-form" class="filter-bar custom-audit-form" data-refresh-on="module" method="get" data-scope-filters="{e(json.dumps(options,ensure_ascii=False))}" '
          f'data-value-kind="{kind}" data-typed-value="{e(typed_value)}" action="{e(root+"assessment")}">'
          f'<input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="audit-rules">')
    form+=select("persona",[(p,persona_label(p)) for p in sorted(bundle["results"])],persona,"Device function")
    form+=select("module",[(m,module_label(m)) for m in modules],module,"Profile family")
    form+=f'<label>Setting<input name="field" list="captured-settings" value="{e(path)}" placeholder="switchport/access-vlan" maxlength="512" required></label>'
    form+='<datalist id="captured-settings">'+"".join(f'<option value="{e(name)}"></option>' for name in captured_settings(bundle["results"][persona],module))+'</datalist>'
    form+=select("operator",[(o,pretty(o)) for o in OPERATORS],operator,"Check")
    form+=('<div class="audit-literal-controls"><label id="audit-raw-value">Expected JSON value<textarea name="expected" rows="2" maxlength="4096" required>'
           +e(value)+'</textarea></label><div id="audit-typed-value" hidden>'
           '<label>Expected type<select id="audit-value-kind"><option value="string">Text</option><option value="number">Number</option>'
           '<option value="boolean">Boolean</option><option value="null">Null</option><option value="json">JSON (advanced)</option></select></label>'
           '<label id="audit-literal-field"><span id="audit-literal-label">Expected value</span><textarea id="audit-value-text" rows="2" maxlength="4096"></textarea></label>'
           '<label id="audit-boolean-field" hidden>Expected value<select id="audit-value-boolean"><option value="true">True</option><option value="false">False</option></select></label>'
           '</div></div>')
    form+=('<details class="secondary-review-filters"'+(" open" if scope or identity else "")+'>'
           '<summary>Limit to a scope or profile</summary><div class="filter-bar">'
           +select("scope",options[persona]["scope"],scope,"Scope cohort")
           +f'<label>Exact profile identity<input name="identity" value="{e(identity)}" maxlength="512"></label></div></details>'
           '<p id="audit-value-error" role="alert" hidden></p>'
           '<div class="workspace-actions"><button class="primary" type="submit">Evaluate rule</button></div></form>'+VALUE_JS)
    help_text='<details class="context-help"><summary>Field paths and evidence limits</summary><p>Use / to select nested fields or a numeric array index. Arrays and objects use JSON. Missing fields are not defaults or proof of insecure behavior. No scripts or regex are evaluated.</p></details>'
    body+= '<section>'+form+'</section>'+help_text
    if path and module and query.get("audit_task")!="edit" and query.get("operation")!="context":
        def invalid(message):
            error = '<p class="note" role="alert">' + e(message) + '</p>'
            corrected = body.replace('<section>', '<section>' + error, 1)
            raise FormValidationError(page("Configuration assessment",corrected,workspace.nav(name),extra_css=VALUE_CSS,context_title="Check a setting everywhere"))
        if len(value)>4096:
            invalid("Expected value exceeds 4096 characters. Shorten it and try again.")
        try:
            expected=json.loads(value) if operator not in ("present","absent") else None
        except (ValueError,RecursionError):
            invalid("Expected value must be valid JSON. Correct it and evaluate the rule again.")
        try:
            result=audit_rule(bundle,persona,module,path,operator,expected,scope=scope,identity=identity)
        except (ValueError,RecursionError):
            invalid("Check the field path, selected operator and expected value. No rule was evaluated.")
        rule={"name":"Captured field check","persona":persona,"module":module,"field":path,"operator":operator,"expected":expected}
        if scope:rule["scope"]=scope
        if identity:rule["identity"]=identity
        document={"schema":1,"kind":"configuration_audit_rules","name":"Audit: "+module[:80],"rules":[rule]}
        from .audit_rule_collections import validate_collection
        body=heading
        edit_url=url(root,"assessment",snapshot=name,mode="audit-rules",audit_task="edit",persona=persona,module=module,scope=scope,identity=identity,field=path,operator=operator,expected=value)
        body+='<section id="custom-audit-results"><div class="section-head"><h2>Audit rule results</h2>'+f'<a href="{edit_url}">Change rule</a></div>'
        body+=audit_rule_criteria(rule)
        counts=result["device_evidence"]
        def count_label(value,singular,plural):
            return str(value)+" "+(singular if value==1 else plural)
        body+='<p class="compact-review-summary">'+" · ".join((
            count_label(result["selected_devices"],"selected device","selected devices"),
            count_label(result["uncertain_membership"],"uncertain membership","uncertain memberships"),
            count_label(counts["unparsed_collections"],"collection not parsed","collections not parsed")))+'</p>'
        if result["truncated"]:
            body+='<p class="note">Audit result limit reached. More observations may exist.</p>'
        if result["rows"]:
            body+=table(("Device scope","Profile","Result","Literal value","Review"),[
                tr(e(r["scope"]),e(r["identity"]),e(pretty(r["status"])),e(json.dumps(r["value"],ensure_ascii=False)) if "value" in r else "Unavailable",
                   f'<a href="{url(root,"report",snapshot=name,persona=persona,scope=r["scope"],module=module,identity=r["identity"],view="all")}">Inspect profile</a>') for r in result["rows"]],search=True,mobile_records=True)
        else:
            body+='<p>No literal result was returned for the selected context. A missing result is not a match.</p>'
        try:
            validate_collection(document)
        except ValueError:
            body+='<p class="note">This rule exceeds the reusable collection limits. Refine the selectors before saving.</p>'
        else:
            body+=f'<form class="workspace-actions" method="post" action="{e(root+"audit-collection")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="collection" value="{e(json.dumps(document,ensure_ascii=False))}"><button class="quiet" name="operation" value="save">Save reusable audit check</button></form>'
        body+='</section>'+help_text
        body+='<details class="context-help"><summary>Result counts and collection evidence</summary>'
        if result["counts"]:
            body+='<p>'+' · '.join(e(pretty(k))+': '+str(v) for k,v in sorted(result["counts"].items()))+'</p>'
        counts=result["device_evidence"]
        body+=('<p class="note">'+str(counts["inspected_collections"])+' collection contexts inspected; '
               +str(counts["unparsed_collections"])+' not parsed; '
               +str(counts["inspected_without_result_rows"])+' inspected without result rows; '
               +str(counts["selected_not_inspected"])+' selected devices not inspected. '
               'A missing result is not a match. Parsed collections do not imply count completeness.</p>')
        body+=table(("State","Device scopes"),[tr(e(pretty(k)),str(v)) for k,v in sorted(result["coverage"].items())])+'</details>'
    return page("Configuration assessment",body,workspace.nav(name),extra_css=VALUE_CSS,context_title="Check a setting everywhere")


VALUE_CSS = """
.custom-audit-form{max-width:760px}
.custom-audit-form .workspace-actions,.custom-audit-form .audit-literal-controls,.custom-audit-form #audit-value-error{flex:1 1 100%;min-width:0;margin:0}
.custom-audit-form #audit-typed-value{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:10px 12px;align-items:start}
.custom-audit-form [hidden]{display:none!important}
.custom-audit-form textarea{width:100%;min-width:0}
@media(max-width:600px){.custom-audit-form #audit-typed-value{grid-template-columns:minmax(0,1fr)}}
"""

VALUE_JS = r"""<script>
(()=>{
 const form=document.getElementById('custom-audit-form');
 const raw=form.elements.expected,rawLabel=form.querySelector('#audit-raw-value');
 const typed=form.querySelector('#audit-typed-value'),kind=form.querySelector('#audit-value-kind');
 const literal=form.querySelector('#audit-value-text'),boolean=form.querySelector('#audit-value-boolean');
 const operator=form.elements.operator,error=form.querySelector('#audit-value-error');
 const originalRaw=raw.value;
 const typeChoices=Array.from(kind.options,option=>[option.value,option.textContent]);
 kind.value=form.dataset.valueKind;literal.value=JSON.parse(form.dataset.typedValue);
 const originalKind=kind.value,originalText=literal.value;
 boolean.value=raw.value.trim()==='false'?'false':'true';
 rawLabel.hidden=true;raw.required=false;
 function requiredKind(){
  return ['less_than','at_most','greater_than','at_least'].includes(operator.value)?'number':
   ['one_of','none_of','contains_all','contains_any'].includes(operator.value)?'json':null;
 }
 function sync(){
  const presence=['present','absent'].includes(operator.value);
  const desired=requiredKind();
  const nextKind=desired||kind.value;
  const choices=typeChoices.filter(([value])=>!desired||value===desired);
  if(Array.from(kind.options,option=>option.value).join('|')!==choices.map(([value])=>value).join('|')){
   kind.replaceChildren(...choices.map(([value,label])=>new Option(label,value)));
   kind.value=nextKind;
  }
  form.querySelector('#audit-literal-label').textContent=desired==='json'?'Expected JSON array (1–50 values)':'Expected value';
  typed.hidden=presence;
  form.querySelector('#audit-literal-field').hidden=presence||['null','boolean'].includes(kind.value);
  form.querySelector('#audit-boolean-field').hidden=presence||kind.value!=='boolean';
 }
 kind.addEventListener('change',()=>{literal.value='';sync();});
 for(const event of ['input','change'])operator.addEventListener(event,()=>{
  const desired=requiredKind();
  if(desired&&desired!==kind.value){kind.value=desired;literal.value='';}
  sync();
 });
 for(const key of ['persona','module'])form.elements[key].addEventListener('change',()=>{form.elements.identity.value='';});
 form.addEventListener('submit',event=>{
  let value='null';
  if(!['present','absent'].includes(operator.value)){
   if(kind.value==='string')value=originalKind==='string'&&literal.value===originalText?originalRaw:JSON.stringify(literal.value);
   else if(kind.value==='boolean')value=boolean.value;
   else if(kind.value!=='null')value=literal.value.trim();
  }
  function reject(message){event.preventDefault();error.textContent=message;error.hidden=false;literal.focus();}
  if(!value){reject('Enter an expected value.');return;}
  if(requiredKind()==='number'&&!/^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(value)){reject('Enter a valid JSON number.');return;}
  if(requiredKind()==='json'){
   try{const parsed=JSON.parse(value);if(!Array.isArray(parsed)||parsed.length<1||parsed.length>50)throw Error();}
   catch{reject('Enter a JSON array containing one to fifty values.');return;}
  }
  if(value.length>4096){event.preventDefault();error.textContent='Expected value exceeds 4096 characters.';error.hidden=false;return;}
  raw.value=value;
  error.hidden=true;
 });
 const desired=requiredKind();
 if(desired&&desired!==kind.value){kind.value=desired;literal.value=originalRaw;}
 sync();
})();
</script>"""
