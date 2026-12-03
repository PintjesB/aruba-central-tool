"""Structured local rule editor. The existing JSON contract remains authoritative."""
import json

from .config_audit_rules import OPERATORS
from .workspace_ui import e, module_label, persona_label, pretty


def editor_html(root, snapshot, csrf, bundle, document=None, *, draft=None, error="", pending=False):
    context = {p: {"label": persona_label(p),
                   "modules": [[m, module_label(m)] for m in sorted(entry["modules"])],
                   "scopes": [[s["id"], (s.get("name") or s["id"]) + " / " + s["kind"]]
                              for s in entry["scopes"]]}
               for p, entry in sorted(bundle["results"].items())}
    def rule_data(rule):
        value = rule["expected"]
        kind = ("null" if value is None else "boolean" if isinstance(value, bool)
                else "string" if isinstance(value, str) else "number" if isinstance(value, (int, float))
                else "json")
        literal = json.dumps(value, ensure_ascii=True, allow_nan=False)
        return {**{k: v for k, v in rule.items() if k != "expected"},
                "kind": kind, "value": value if kind == "string" else literal, "literal": literal}

    initial = {"name": document["name"] if document else "",
               "rules": [rule_data(rule) for rule in document["rules"]] if document else []}
    # The raw draft is retained verbatim on validation errors. It never becomes a
    # structured document until the server has validated it.
    payload = draft if draft is not None else json.dumps(
        document or {"schema": 1, "kind": "configuration_audit_rules", "name": "", "rules": []},
        ensure_ascii=True)
    ops = "".join(f'<option value="{e(op)}">{e(pretty(op))}</option>' for op in OPERATORS)
    alert = f'<p class="note" role="alert">{e(error)}</p>' if error else ""
    return (alert + f'<form class="audit-editor" id="audit-collection-editor" method="post" action="{e(root+"audit-collection")}" '
            f'data-context="{e(json.dumps(context, ensure_ascii=True))}" data-initial="{e(json.dumps(initial, ensure_ascii=True))}"'
            + (' data-raw-draft="true"' if draft is not None else '')
            + (' data-unsaved-draft="true"' if pending else '') + '>'
            f'<input type="hidden" name="csrf" value="{e(csrf)}"><input type="hidden" name="snapshot" value="{e(snapshot)}">'
            '<div class="audit-editor-actions"><button name="operation" value="evaluate" type="submit" class="primary">Evaluate collection</button>'
            '<button name="operation" value="save" type="submit" class="quiet">Save local copy</button>'
            '<button name="operation" value="xlsx" type="submit" class="quiet">Export Excel</button><span id="audit-draft-status" class="muted" role="status" hidden></span></div>'
            '<details id="audit-json-tools"><summary>Import or edit JSON</summary><div class="workspace-actions">'
            '<label>Import collection JSON<input type="file" id="audit-collection-file" accept=".json,application/json"></label>'
            '<button type="button" id="audit-json-mode" hidden>Edit JSON</button></div>'
            '<p id="audit-import-status" role="status" hidden></p>'
            '<div id="audit-import-confirm" class="workspace-actions" role="group" aria-label="Replace unsaved draft" hidden>'
            '<button type="button" id="audit-keep-draft">Keep draft</button><button type="button" id="audit-replace-draft">Replace draft</button></div></details>'
            '<p id="audit-editor-error" role="alert" hidden></p>'
            '<fieldset id="audit-structured" hidden disabled><label>Collection name<input id="audit-collection-name" maxlength="100" required></label>'
            '<div id="audit-rules"></div><button type="button" id="audit-add-rule">Add rule</button></fieldset>'
            '<div id="audit-raw"><label>Rule collection JSON<textarea name="collection" rows="12" maxlength="16000" required>'
            + e(payload) + '</textarea></label><button name="operation" value="prepare" id="audit-prepare" type="submit">Open structured editor</button></div>'
            '<template id="audit-rule-template"><details class="audit-rule"><summary>Rule</summary><div class="audit-rule-fields">'
            '<label>Rule name<input data-key="name" maxlength="100" required></label>'
            '<label>Device function<select data-key="persona" required></select></label>'
            '<label>Profile family<select data-key="module" required></select></label>'
            '<label>Exact field path<input data-key="field" placeholder="switchport/access-vlan" maxlength="512" required></label>'
            '<label>Check<select data-key="operator" required>' + ops + '</select></label>'
            '<div class="audit-expected"><label>Expected type<select data-key="kind">'
            '<option value="string">Text</option><option value="number">Number</option><option value="boolean">Boolean</option>'
            '<option value="null">Null</option><option value="json">Array / object (JSON)</option></select></label>'
            '<label data-literal-field><span data-literal-label>Expected value</span><textarea rows="2" data-key="value" maxlength="4096"></textarea></label>'
            '<label data-boolean-field hidden>Expected value<select data-key="boolean"><option value="true">True</option><option value="false">False</option></select></label></div>'
            '<details class="audit-selectors"><summary>Limit to a scope or profile</summary><div class="audit-rule-fields">'
            '<label>Exact scope ID<input data-key="scope" maxlength="256"></label><datalist data-scope-options></datalist>'
            '<label>Exact profile identity<input data-key="identity" maxlength="256"></label></div></details>'
            '<button type="button" data-remove-rule>Remove rule</button></div></details></template>'
            '</form>' + EDITOR_JS)


EDITOR_CSS = """
.audit-editor{display:grid;gap:12px;min-width:0}
.audit-editor fieldset{margin:0;padding:0;border:0;min-width:0}
.audit-editor [hidden]{display:none!important}
.audit-editor label{min-width:0}
.audit-editor :is(input:not([type=file]),select,textarea){width:100%;min-width:0}
.audit-editor textarea{resize:vertical;max-width:100%}
.audit-editor #audit-rules{display:grid;gap:10px;margin:12px 0}
.audit-editor .audit-rule{margin:0;padding:10px 12px;min-width:0}
.audit-editor .audit-rule>summary{overflow-wrap:anywhere}
.audit-editor .audit-rule[open]>summary{margin-bottom:12px}
.audit-editor .audit-rule-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 14px;min-width:0}
.audit-editor .audit-expected,.audit-editor .audit-selectors{grid-column:1/-1;min-width:0}
.audit-editor .audit-expected{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:10px 14px;align-items:start}
.audit-editor [data-remove-rule]{justify-self:start}
.audit-editor .audit-selectors{margin:0}
.audit-editor .audit-selectors[open]>summary{margin-bottom:10px}
.audit-editor .workspace-actions{margin:0}
.audit-editor .audit-editor-actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.audit-editor #audit-json-tools{margin:0;padding:8px 0}
.audit-editor #audit-json-tools[open]>summary{margin-bottom:10px}
.audit-editor :is(#audit-editor-error,#audit-import-status){overflow-wrap:anywhere;margin:0}
.audit-editor #audit-editor-error{color:var(--text);border-left:3px solid var(--warn);padding:8px 10px}
@media(max-width:600px){.audit-editor .audit-rule-fields,.audit-editor .audit-expected{grid-template-columns:minmax(0,1fr)}}
"""

EDITOR_JS = r"""<script>
(()=>{
 const form=document.getElementById('audit-collection-editor');
 const context=JSON.parse(form.dataset.context),initial=JSON.parse(form.dataset.initial);
 const structured=form.querySelector('#audit-structured'),raw=form.querySelector('#audit-raw');
 const payload=form.elements.collection,container=form.querySelector('#audit-rules');
 const collectionName=form.querySelector('#audit-collection-name'),add=form.querySelector('#audit-add-rule');
 const error=form.querySelector('#audit-editor-error'),status=form.querySelector('#audit-import-status');
 const mode=form.querySelector('#audit-json-mode'),file=form.querySelector('#audit-collection-file'),jsonTools=form.querySelector('#audit-json-tools');
 const template=form.querySelector('#audit-rule-template');
 const typeChoices=Array.from(template.content.querySelector('[data-key="kind"]').options,
  option=>[option.value,option.textContent]);
 let serial=0,structuredMode=false,importGeneration=0,dirty=false,pendingImport=null;
 const draftStatus=form.querySelector('#audit-draft-status'),confirmation=form.querySelector('#audit-import-confirm');
 function warnUnsaved(event){event.preventDefault();event.returnValue='';}
 function markDirty(value=true){
  if(dirty!==value){
   dirty=value;
   if(dirty)window.addEventListener('beforeunload',warnUnsaved);
   else window.removeEventListener('beforeunload',warnUnsaved);
  }
  draftStatus.hidden=!dirty;draftStatus.textContent=dirty?'Unsaved changes':'';
 }
 function clearImport(){pendingImport=null;confirmation.hidden=true;}
 function acceptImport(source){
  payload.value=source;setMode(false);markDirty();clearImport();
  say(status,'Collection loaded. Open the structured editor or evaluate to validate it.');
 }
 const own=(object,key)=>Object.hasOwn(object,key);
 const field=(row,key)=>row.querySelector('[data-key="'+key+'"]');
 const options=(select,items,value,placeholder)=>{
  select.replaceChildren(new Option(placeholder,''));
  for(const [key,label] of items)select.add(new Option(label,key));
  if(value&&!items.some(([key])=>key===value))select.add(new Option(value+' (not in capture)',value));
  select.value=value||'';
 };
 const selectedContext=value=>own(context,value)?context[value]:null;
 function say(element,message){element.textContent=message;element.hidden=!message;}
 function setMode(useStructured){
  structuredMode=useStructured;structured.hidden=!useStructured;structured.disabled=!useStructured;
  raw.hidden=useStructured;payload.required=!useStructured;
  mode.hidden=!useStructured;
  jsonTools.open=!useStructured;
  say(error,'');
 }
 function refreshButtons(){
  const rows=[...container.children];add.disabled=rows.length>=50;
  for(const row of rows)row.querySelector('[data-remove-rule]').disabled=rows.length<=1;
 }
 function syncExpected(row){
  const operator=field(row,'operator').value;
  const presence=['present','absent'].includes(operator);
  const requiredKind=['less_than','at_most','greater_than','at_least'].includes(operator)?'number':
   ['one_of','none_of','contains_all','contains_any'].includes(operator)?'json':null;
  const type=field(row,'kind');
  const previousKind=type.value;
  const nextKind=requiredKind||previousKind;
  const choices=typeChoices.filter(([value])=>!requiredKind||value===requiredKind);
  if(Array.from(type.options,option=>option.value).join('|')!==choices.map(([value])=>value).join('|')){
   type.replaceChildren(...choices.map(([value,label])=>new Option(label,value)));
   type.value=nextKind;
  }
  if(previousKind!==nextKind)field(row,'value').value='';
  const kind=type.value;
  row.querySelector('.audit-expected').hidden=presence;
  row.querySelector('[data-literal-field]').hidden=presence||kind==='null'||kind==='boolean';
  row.querySelector('[data-boolean-field]').hidden=presence||kind!=='boolean';
  row.querySelector('[data-literal-label]').textContent=requiredKind==='json'?'Expected JSON array (1–50 values)':kind==='json'?'Expected JSON array or object':'Expected value';
 }
 function addRule(rule={},focus=false){
  if(container.children.length>=50)return;
  const row=template.content.firstElementChild.cloneNode(true),id=++serial;
  const persona=field(row,'persona'),module=field(row,'module'),scope=field(row,'scope');
  const scopeOptions=row.querySelector('[data-scope-options]');
  scopeOptions.id='audit-scope-'+id;scope.setAttribute('list',scopeOptions.id);
  options(persona,Object.entries(context).map(([key,v])=>[key,v.label]),rule.persona||'','Select device function');
  function updateContext(value){
   const current=selectedContext(persona.value);
   options(module,current?.modules||[],value,'Select profile family');
   scopeOptions.replaceChildren(...(current?.scopes||[]).map(([key,label])=>new Option(label,key)));
  }
  updateContext(rule.module||'');
  for(const key of ['name','field','scope','identity'])field(row,key).value=rule[key]||'';
  field(row,'operator').value=rule.operator||'equals';
  field(row,'kind').value=rule.kind||'boolean';
  field(row,'value').value=rule.value??'';
  field(row,'boolean').value=rule.value==='false'?'false':'true';
  const original={kind:field(row,'kind').value,value:field(row,'value').value,literal:rule.literal};
  row._original=original;
  const summary=()=>{row.querySelector(':scope > summary').textContent=field(row,'name').value||'Unnamed rule';};
  field(row,'name').addEventListener('input',summary);summary();
  persona.addEventListener('change',()=>{updateContext('');scope.value='';field(row,'identity').value='';});
  field(row,'kind').addEventListener('change',()=>{field(row,'value').value='';syncExpected(row);});
  for(const event of ['input','change'])field(row,'operator').addEventListener(event,()=>syncExpected(row));
  row.querySelector('.audit-selectors').open=!!(rule.scope||rule.identity);
  row.open=focus||container.children.length===0;syncExpected(row);
  row.querySelector('[data-remove-rule]').addEventListener('click',()=>{
   const next=row.nextElementSibling||row.previousElementSibling;row.remove();refreshButtons();markDirty();
   next?.querySelector(':scope > summary').focus();
  });
  if(focus)for(const other of container.children)other.open=false;
  container.append(row);refreshButtons();
  document.dispatchEvent(new Event('workspace-controls-added'));
  if(focus){markDirty();field(row,'name').focus();}
 }
 function fail(row,key,message){
  if(row){row.open=true;field(row,key).closest('.audit-selectors')?.setAttribute('open','');field(row,key).focus();}
  else collectionName.focus();
  throw Error(message);
 }
 function serialize(allowIncomplete=false){
  const title=collectionName.value;
  if(!allowIncomplete&&!title.trim())fail(null,'','Enter a collection name.');
  const names=new Set(),parts=[];
  for(const row of container.children){
   const rule={};
   for(const key of ['name','persona','module','field','operator','scope','identity']){
    const value=field(row,key).value;
    if(['scope','identity'].includes(key)&&!value)continue;
    if(!allowIncomplete&&!value.trim())fail(row,key,'Complete the required rule fields.');
    rule[key]=value;
   }
   if(!allowIncomplete&&names.has(rule.name))fail(row,'name','Rule names must be distinct.');
   names.add(rule.name);
   let literal='null';
   if(!['present','absent'].includes(rule.operator)){
    const kind=field(row,'kind').value,value=field(row,'value').value,original=row._original;
    if(kind==='boolean')literal=field(row,'boolean').value;
    else if(kind==='null')literal='null';
    else if(kind==='string')literal=original.kind===kind&&original.value===value&&original.literal!==undefined?original.literal:JSON.stringify(value);
    else if(kind==='number'){
     if(!/^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(value.trim()))fail(row,'value','Enter a valid JSON number.');
     literal=value.trim();
    }else{
     let parsed;
     try{parsed=JSON.parse(value);if(!parsed||typeof parsed!=='object')throw Error();}
     catch{fail(row,'value','Enter a valid JSON array or object.');}
     if(['one_of','none_of','contains_all','contains_any'].includes(rule.operator)&&
        (!Array.isArray(parsed)||parsed.length<1||parsed.length>50))
      fail(row,'value','Enter a JSON array containing one to fifty values.');
     literal=value.trim();
    }
   }
   // Do not stringify the parsed expected value. In particular, JS numbers
   // cannot exactly represent all supported Python integer literals.
   parts.push(JSON.stringify(rule).slice(0,-1)+',"expected":'+literal+'}');
  }
  const doc='{"schema":1,"kind":"configuration_audit_rules","name":'+JSON.stringify(title)+',"rules":['+parts.join(',')+']}';
  if(new TextEncoder().encode(doc).length>16000)throw Error('Collection exceeds 16,000 UTF-8 bytes.');
  return doc;
 }
 // Import either a definition or a private result wrapper. Locate the exact
 // top-level collection token in a syntactically valid JSON string; do not
 // reserialize numeric values through the JS number representation.
 function collectionText(text){
  const parsed=JSON.parse(text);
  let candidate=parsed,source=text;
  if(parsed?.kind!=='configuration_audit_rules'){
   candidate=parsed?.collection;
   let i=0;
   const ws=()=>{while(/\s/.test(text[i]||'')&&i<text.length)i++;};
   const stringEnd=()=>{i++;while(i<text.length){const c=text[i++];if(c==='\\')i++;else if(c==='"')return;}throw Error();};
   function valueEnd(){
    ws();
    if(text[i]==='"'){stringEnd();return;}
    if(text[i]==='{'||text[i]==='['){
     let depth=0;
     do{if(text[i]==='"'){stringEnd();continue;}const c=text[i++];
      if(c==='{'||c==='[')depth++;else if(c==='}'||c===']')depth--;
     }while(depth&&i<text.length);
     return;
    }
    while(i<text.length&&!/[,}\]\s]/.test(text[i]))i++;
   }
   ws();if(text[i++]!=='{')throw Error();
   let found=null;
   while(i<text.length){
    ws();if(text[i]==='}')break;
    const start=i;if(text[i]!=='"')throw Error();stringEnd();
    const key=JSON.parse(text.slice(start,i));ws();if(text[i++]!==':')throw Error();ws();
    const valueStart=i;valueEnd();
    if(key==='collection')found=text.slice(valueStart,i);
    ws();if(text[i++]!==',')break;
   }
   if(found===null)throw Error();source=found;
  }
  if(candidate?.kind!=='configuration_audit_rules'||!Array.isArray(candidate.rules)||candidate.rules.length<1||candidate.rules.length>50)throw Error();
  if(new TextEncoder().encode(source).length>16000)throw Error();
  return source;
 }
 for(const type of ['input','change'])form.addEventListener(type,event=>{
  if(event.target.matches('[data-key],#audit-collection-name,textarea[name=collection]'))markDirty();
 });
 add.addEventListener('click',()=>addRule({},true));
 mode.addEventListener('click',()=>{
  try{payload.value=serialize(true);setMode(false);payload.focus();}
  catch(err){say(error,err.message);}
 });
 form.addEventListener('invalid',event=>{
  if(!structuredMode)return;
  for(let parent=event.target.parentElement;parent&&parent!==form;parent=parent.parentElement)if(parent.tagName==='DETAILS')parent.open=true;
 },true);
 form.addEventListener('submit',event=>{
  try{if(structuredMode)payload.value=serialize();
   if(new TextEncoder().encode(payload.value).length>16000)throw Error('Collection exceeds 16,000 UTF-8 bytes.');
   say(error,'');
   if(event.submitter?.value!=='xlsx')markDirty(false);
  }catch(err){event.preventDefault();say(error,err.message);}
 });
 form.querySelector('#audit-keep-draft').addEventListener('click',()=>{
  clearImport();say(status,'Import canceled. Existing draft retained.');file.focus();
 });
 form.querySelector('#audit-replace-draft').addEventListener('click',()=>{
  if(pendingImport!==null){acceptImport(pendingImport);payload.focus();}
 });
 file.addEventListener('change',async()=>{
  const generation=++importGeneration;clearImport();
  try{
   const selected=file.files[0];if(!selected||selected.size>16*1024*1024)throw Error();
   const source=collectionText(await selected.text());if(generation!==importGeneration)return;
   if(!structuredMode&&source===payload.value){
    say(status,'Collection loaded. Existing draft already contains this definition.');
   }else if(dirty){
    pendingImport=source;confirmation.hidden=false;
    say(status,'Import ready. Replace unsaved changes?');
    form.querySelector('#audit-keep-draft').focus();
   }else acceptImport(source);
  }catch{if(generation===importGeneration)say(status,'Invalid or oversized collection file. Existing contents retained.');}
  finally{if(generation===importGeneration)file.value='';}
 });
 collectionName.value=initial.name;
 if(form.hasAttribute('data-raw-draft')){setMode(false);markDirty();return;}
 for(const rule of initial.rules)addRule(rule);
 if(!initial.rules.length)addRule();
 setMode(true);
 if(form.hasAttribute('data-unsaved-draft'))markDirty();
})();
</script>"""
