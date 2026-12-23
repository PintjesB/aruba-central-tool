"""Private port profile field design, without mutation payload generation."""
import json
from .port_profile_designer import design_port_profile,port_choices,review_port_template
from .advanced_review import PORT_FIELDS
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,table,review_table,tr,pretty,property_table,persona_label,setting_value,FormValidationError
from .history_view import private_export

PORT_CSS="""
.port-picker{display:grid;gap:14px}
#port-design-form{display:grid;gap:12px;align-items:start}
#port-design-form h2,#port-selection-status{margin:0}
#port-design-form > button{justify-self:start}
#selected-port-list{display:flex;gap:6px;flex-wrap:wrap}
.selected-port{display:inline-flex;align-items:center;gap:6px;background:var(--soft);border-radius:var(--radius-control);padding:3px 6px;max-width:100%;overflow-wrap:anywhere}
.selected-port button{min-height:28px;padding:2px 6px;background:transparent;color:var(--text);border:0}
.port-field-options{margin:0;padding:0;border:0;min-width:0}
.port-field-options legend{font-weight:600;margin-bottom:8px}
.port-field-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:6px 12px}
.port-field-grid label{display:flex;align-items:center;gap:6px;min-height:28px}
.port-field-grid input[type=checkbox]{width:24px;height:24px;flex:none}
.port-picker .context-help label{display:grid;margin-top:8px}
.port-picker textarea{width:100%;min-width:0}
.port-template-save{margin-top:16px}
"""

def port_designer_view(workspace,query):
    loaded,empty=load(workspace,query,"Engineering review","advanced",presets=False)
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Port profile designer","Compare selected ports and prepare reusable settings.",picker)
    functions=sorted(p for p,entry in bundle["results"].items() if "ethernet-interfaces" in entry["modules"])
    if not functions:return page("Engineering review",body+"<section>No captured Ethernet port families.</section>",workspace.nav(name))
    persona=query.get("persona") or functions[0]
    if persona not in functions:raise ValueError("Unknown port function")
    ports=query.get("ports","");fields=query.get("fields","switchport,poe,lldp")
    from .local_port_templates import list_templates,read_template
    saved=query.get("template_id","")
    template=query.get("template","")
    saved_document=read_template(workspace.directory,saved) if saved else None
    if saved_document:template=json.dumps(saved_document["fields"],ensure_ascii=False)
    records=list_templates(workspace.directory)
    if records:
        body+='<details><summary>Saved port templates ('+str(len(records))+')</summary>'+table(("Template","Fields","Review"),[tr(e(row["name"]),str(row["fields"]),f'<a href="{url(root,"advanced",snapshot=name,workflow="port-designer",persona=persona,template_id=row["id"])}">Load template</a>') for row in records])+'</details>'
    if saved:
        body+=private_export("private-literal-port-template",{"template":saved_document})
        body+=f'<form method="post" action="{e(root+"port-template")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="template_id" value="{e(saved)}"><input type="hidden" name="operation" value="delete"><label><span><input type="checkbox" name="confirmed" value="yes" required> Delete saved template</span></label><button>Delete template</button></form>'
    if len(template.encode("utf-8"))>4096:raise ValueError("Template too large")
    editor=f'<div class="port-selection-editor"><form method="get" id="port-design-form" action="{e(root+"advanced")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="workflow" value="port-designer"><input type="hidden" name="action" value="review"><input type="hidden" name="persona" value="{e(persona)}">'
    editor+='<h2>Selected ports</h2><p id="port-selection-status" role="status">Select at least two captured ports.</p><div id="selected-port-list" role="group" aria-label="Selected ports"></div>'
    editor+='<fieldset class="port-field-options"><legend>Shared fields</legend><div class="port-field-grid">'
    selected_fields={v.strip() for v in fields.split(",") if v.strip()}
    for field in sorted(PORT_FIELDS-{"routing"}):
        editor+=f'<label><input type="checkbox" data-shared-field value="{e(field)}"'+(" checked" if field in selected_fields else "")+'>'+e(pretty(field))+'</label>'
    editor+='</div></fieldset>'
    editor+=f'<details class="context-help" id="port-exact-selectors"><summary>Enter exact selectors manually</summary><label>Ports (scope ID:port per line)<textarea name="ports" rows="3" maxlength="4096">{e(ports)}</textarea></label><label>Fields (comma-separated)<input name="fields" value="{e(fields)}" maxlength="512"></label></details>'
    editor+=f'<details class="context-help"{" open" if template else ""}><summary>Optional target template</summary><label>Literal JSON<textarea name="template" rows="3" maxlength="4096" placeholder="{{&quot;mtu&quot;:1500}}">{e(template)}</textarea></label></details><button type="submit" class="primary">Review selected ports</button></form></div>'
    device=query.get("device","")
    keyword=query.get("port_q","")
    names = {s["id"]: s.get("name") or s["id"] for s in bundle["results"][persona]["scopes"] if s["kind"]=="device"}
    choices=[("", "Choose captured device")]+sorted(names.items(),key=lambda item:(item[1].casefold(),item[0]))
    def port_label(row):
        return names.get(row["scope"],row["scope"])+" / "+row["port"]
    choices_by_function={p:[("", "Choose captured device")]+sorted([(r["id"],r.get("name") or r["id"]) for r in bundle["results"][p]["scopes"] if r["kind"]=="device"],key=lambda item:(item[1].casefold(),item[0])) for p in functions}
    body+=f'<div data-no-section-index class="port-picker"><form method="get" id="port-search-form" class="filter-bar" data-port-devices="{e(json.dumps(choices_by_function,ensure_ascii=False))}" data-port-names="{e(json.dumps(names,ensure_ascii=False))}" action="{e(root+"advanced")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="workflow" value="port-designer"><input type="hidden" name="ports" value="{e(ports)}"><input type="hidden" name="fields" value="{e(fields)}"><input type="hidden" name="template" value="{e(template)}"><input type="hidden" name="action" value="search">'
    body+=select("persona",[(p,persona_label(p)) for p in functions],persona,"Device function")
    body+=select("device",choices,device,"Device")+f'<label>Port identity contains<input name="port_q" maxlength="128" value="{e(keyword)}"></label><button>Find ports</button></form>'
    if device:
        found=port_choices(bundle,persona,device,keyword=keyword)
        body+='<h2>Captured ports</h2><p class="filter-hint">'+e(pretty(found["collection_state"]))+' · '+str(found["total"])+' matching captured ports</p>'+table(("Port","Evidence","Select"),[tr(e(row["identity"]),e(pretty(row["state"])),f'<button type="button" data-add-port="{e(device+":"+row["identity"])}">Add port</button>' if row["state"]=="definition_observed" else "Review required") for row in found["rows"]])
        if any(row["state"]=="definition_observed" for row in found["rows"]):body+='<p><button type="button" class="quiet" id="add-visible-ports">Add visible qualified ports</button></p>'
        if found["truncated"]:body+='<p class="note">Refine the search to view remaining captured ports.</p>'
    body+=editor+'</div>'
    body+="""<script>
    (()=>{
    const designForm=document.getElementById('port-design-form'), searchForm=document.getElementById('port-search-form');
    const candidates=[...document.querySelectorAll('[data-add-port]')],checks=[...designForm.querySelectorAll('[data-shared-field]')];
    const input=designForm.elements.ports,fields=designForm.elements.fields,status=document.getElementById('port-selection-status'),list=document.getElementById('selected-port-list');
    const names=JSON.parse(searchForm.dataset.portNames),devices=JSON.parse(searchForm.dataset.portDevices),original=searchForm.elements.persona.value;
    const selected=()=>input.value.split(/\\r?\\n/).map(row=>row.trim()).filter(Boolean);
    const reviewButton=designForm.querySelector('button[type=submit]');
    const templateInput=designForm.elements.template;
    function updateReview(){
      const rows=selected();
      const validPorts=rows.length>=2&&rows.length<=50&&new Set(rows).size===rows.length&&rows.every(row=>{
        const i=row.indexOf(':');return i>0&&i<row.length-1;
      });
      const hasFields=fields.value.split(',').some(v=>v.trim());
      const sameFunction=searchForm.elements.persona.value===original;
      const hasSettings=hasFields||!!templateInput.value.trim();
      reviewButton.disabled=!validPorts||!hasSettings||!sameFunction;
      const requirement=!sameFunction?' · find ports for the selected function':rows.length<2?' · choose at least two':!validPorts?' · use 2–50 distinct exact port selectors':!hasSettings?' · select shared fields or enter a target template':'';
      status.textContent=rows.length+' selected ports'+requirement;
    }
    function render(){
      const rows=selected();list.replaceChildren();
      for(const [rowIndex,row] of rows.entries()){
        const index=row.indexOf(':'),scope=index<0?row:row.slice(0,index),port=index<0?'':row.slice(index+1);
        const item=document.createElement('span');item.className='selected-port';
        const label=document.createElement('span');label.textContent=(names[scope]||scope)+(port?' / '+port:'');item.append(label);
        const remove=document.createElement('button');remove.type='button';remove.textContent='×';remove.setAttribute('aria-label','Remove '+label.textContent);
        remove.addEventListener('click',()=>{
          const focused=document.activeElement===remove;
          const remaining=selected().filter(v=>v!==row);
          input.value=remaining.join('\\n');render();
          if(!focused)return;
          const before=rows.slice(0,rowIndex).filter(v=>v!==row).length;
          const neighbor=list.children[Math.min(before,remaining.length-1)]?.querySelector('button');
          const addButton=!neighbor&&candidates.find(button=>button.dataset.addPort===row&&!button.disabled&&button.getClientRects().length);
          (neighbor||addButton||searchForm.querySelector('button')).focus();
        });
        item.append(remove);list.append(item);
      }
      for(const button of candidates){const added=rows.includes(button.dataset.addPort);button.textContent=added?'Added':'Add port';button.disabled=added;}
      updateReview();
    }
    function add(buttons){
      const next=[...new Set([...selected(),...buttons.map(button=>button.dataset.addPort)])];
      if(next.length>50||next.join('\\n').length>4096){status.textContent='Selection exceeds 50 ports or 4096 characters.';return;}
      input.value=next.join('\\n');render();
    }
    for(const [index,button] of candidates.entries())button.addEventListener('click',()=>{
      const focused=document.activeElement===button;
      add([button]);
      if(!focused||!button.disabled)return;
      const available=candidate=>!candidate.disabled&&candidate.getClientRects().length;
      const next=candidates.slice(index+1).find(available)||candidates.slice(0,index).reverse().find(available);
      (next||(reviewButton.disabled?searchForm.querySelector('button'):reviewButton)).focus();
    });
    document.getElementById('add-visible-ports')?.addEventListener('click',()=>add(candidates.filter(button=>!button.closest('tr')?.hidden)));
    for(const check of checks)check.addEventListener('change',()=>{fields.value=checks.filter(c=>c.checked).map(c=>c.value).join(',');updateReview();});
    fields.addEventListener('input',()=>{const values=fields.value.split(',').map(v=>v.trim());for(const check of checks)check.checked=values.includes(check.value);updateReview();});
    templateInput.addEventListener('input',updateReview);
    input.addEventListener('input',render);
    searchForm.elements.persona.addEventListener('change',()=>{
      searchForm.elements.device.replaceChildren(...devices[searchForm.elements.persona.value].map(([value,label])=>new Option(label,value)));
      updateReview();
    });
    searchForm.addEventListener('submit',()=>{
      searchForm.elements.ports.value=searchForm.elements.persona.value===original?input.value:'';
      searchForm.elements.fields.value=fields.value;searchForm.elements.template.value=designForm.elements.template.value;
    });
    render();
    })();
    </script>"""
    if (ports or query.get("action")=="review") and query.get("action")!="search" and query.get("edit")!="1":
        try:
            if len(ports)>4096 or len(fields)>512:raise ValueError("Selection too large")
            pairs=[tuple(line.strip().split(":",1)) for line in ports.splitlines() if line.strip()]
            if any(len(pair)!=2 or not all(pair) for pair in pairs):raise ValueError("Use exact scope ID:port selectors")
            if template.strip():
                try:literal=json.loads(template)
                except json.JSONDecodeError:raise ValueError("Enter valid JSON for the optional target template") from None
                target=review_port_template(bundle,persona,pairs,literal)
            else:
                result=design_port_profile(bundle,persona,pairs,[v.strip() for v in fields.split(",") if v.strip()])
        except ValueError as exc:
            body=body.replace('<div data-no-section-index class="port-picker">','<div data-no-section-index class="port-picker"><p role="alert" class="note">'+e(str(exc))+'</p>',1)
            raise FormValidationError(page("Engineering review",body,workspace.nav(name),context_title="Port profile designer",extra_css=PORT_CSS))
        # The submitted review is a distinct task, not a second editor.
        params={"snapshot":name,"workflow":"port-designer","persona":persona,"ports":ports,"fields":fields}
        if saved:
            params["template_id"]=saved
        elif template.strip():
            params["template"]=template
        body=intro("Port template review" if template.strip() else "Port profile review",
                   "Review captured settings. No deployment is performed.",picker)
        body+='<div data-no-section-index><div class="workspace-actions">'
        body+=f'<a class="button" href="{url(root,"advanced",**params,edit="1")}">Change selection</a></div>'
        if template.strip():
            body+='<section><h2>Target comparison</h2><p>Missing or protected fields require review.</p>'
            body+='<div class="assignment-summary">'+" · ".join(f'<strong>{v}</strong> {e(pretty(k))}' for k,v in sorted(target["counts"].items()) if v)+'</div>'
            body+=review_table(("Device / port","Field","Captured value","Target value","Evidence"),[tr(e(port_label(row)),e(row["field"]),e(json.dumps(row["observed"],ensure_ascii=False)) if "observed" in row else "Unavailable",e(json.dumps(row["expected"],ensure_ascii=False)),e(pretty(row["state"]))) for row in target["rows"]],search=True)
            if target["dependencies"]["counts"] or target["dependencies"]["truncated"]:
                body+='<details><summary>Target prerequisites</summary>'+review_table(("Evidence","Observations"),[tr(e(pretty(k)),str(v)) for k,v in target["dependencies"]["counts"].items()])
                if target["dependencies"]["truncated"]:
                    body+='<p class="note">Prerequisite evidence is truncated. Do not infer absence.</p>'
                body+='</details>'
            body+=f'<form class="port-template-save" method="post" action="{e(root+"port-template")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="template" value="{e(json.dumps(target["template"],ensure_ascii=False))}"><input type="hidden" name="operation" value="save"><label>Template name<input name="name" maxlength="100" required></label><button>Save reusable port template</button></form>'
            body+=private_export("private-port-target-template",{"snapshot":name,"persona":persona,"review":target})+'</section>'
        else:
            body+='<div class="assignment-summary">'+f'<strong>{len(result["ports"])}</strong> selected ports · <strong>{len(result["candidate_fields"])}</strong> common fields</div>'
            body+='<section><h2>Shared field candidates</h2>'+review_table(("Field","State","Qualified observations","Common value"),[
                tr(e(r["field"]),e(pretty(r["state"])),str(r["observations"]),
                   setting_value(result["candidate_fields"][r["field"]]) if r["field"] in result["candidate_fields"] else "—")
                for r in result["fields"]])
            if result["candidate_fields"]:
                from .local_port_templates import validate_template
                try:validate_template({"schema":1,"kind":"literal_port_template","name":"Candidate","fields":result["candidate_fields"]})
                except ValueError:body+='<p class="note">These common fields exceed the reusable template limits.</p>'
                else:
                    body+=f'<form class="port-template-save" method="post" action="{e(root+"port-template")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="template" value="{e(json.dumps(result["candidate_fields"],ensure_ascii=False))}"><input type="hidden" name="operation" value="save"><label>Template name<input name="name" maxlength="100" required></label><button>Save common fields as template</button></form>'
            body+='</section>'
            body+='<section><h2>Selected ports and retained fields</h2>'+review_table(("Device / port","Evidence","Retain locally"),[
                tr(f'<a href="{url(root,"report",snapshot=name,persona=persona,scope=r["scope"],module="ethernet-interfaces",identity=r["port"],view="all")}">{e(port_label(r))}</a>',e(pretty(r["state"])),('<details><summary>'+str(len(r["retained_fields"]))+' retained fields</summary>'+property_table(r["retained_fields"])+'</details>' if r["retained_fields"] else "None")) for r in result["ports"]],search=True)+'</section>'
            deps=result["dependencies"]
            if deps["truncated"]:body+='<p class="note">Prerequisite evidence is truncated. Do not interpret missing rows as absence.</p>'
            if deps["references"] or deps["counts"]:
                body+='<details><summary>Exact prerequisite observations</summary>'+review_table(("State","Observations"),[tr(e(pretty(k)),str(v)) for k,v in deps["counts"].items()])
                body+=review_table(("Context","Target","Field path","Evidence"),[
                    tr(e(r["persona"]+" / "+(r["scope"] or "Library")),e(r["target_module"]+" / "+(r["target"] or "Unresolved or set")),e("/".join(str(p) for p in r["path"])),e(pretty(r["status"]))) for r in deps["references"]],search=True)+'</details>'
            body+=private_export("private-port-design",{"snapshot":name,"persona":persona,"design":result})
        body+='</div>'
    return page("Engineering review",body,workspace.nav(name),context_title="Port profile designer",extra_css=PORT_CSS)
