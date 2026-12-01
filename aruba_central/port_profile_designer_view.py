"""Private port profile field design, without mutation payload generation."""
import json
from .port_profile_designer import design_port_profile,port_choices,review_port_template
from .advanced_review import PORT_FIELDS
from .workspace_views import load,url,select
from .workspace_ui import e,page,intro,table,review_table,tr,pretty,property_table,persona_label,setting_value
from .history_view import private_export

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
    body+=f'<section><form method="get" id="port-design-form" class="filter-bar" action="{e(root+"advanced")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="workflow" value="port-designer">'
    body+=select("persona",[(p,persona_label(p)) for p in functions],persona,"Device function")
    body+=f'<label>Selected ports (scope ID:port per line)<textarea name="ports" rows="4" maxlength="4096" required>{e(ports)}</textarea></label><label>Shared fields (comma-separated)<input name="fields" value="{e(fields)}" maxlength="512" required></label><details{" open" if template else ""}><summary>Optional target template</summary><label>Literal JSON<textarea name="template" rows="3" maxlength="4096" placeholder="{{&quot;mtu&quot;:1500}}">{e(template)}</textarea></label></details><button>Design candidate</button></form>'
    body+='<details><summary>Available shared fields and validation limits</summary><p>'+e(", ".join(sorted(PORT_FIELDS-{"routing"})))+'. This is an exact captured field comparison, not a validated API payload.</p><p>Preserve topology-specific settings and differing or unavailable values.</p></details></section>'
    device=query.get("device","")
    keyword=query.get("port_q","")
    names = {s["id"]: s.get("name") or s["id"] for s in bundle["results"][persona]["scopes"] if s["kind"]=="device"}
    choices=[("", "Choose captured device")]+sorted(names.items(),key=lambda item:(item[1].casefold(),item[0]))
    def port_label(row):
        return names.get(row["scope"],row["scope"])+" / "+row["port"]
    body+=f'<section><h2>Find captured ports</h2><form method="get" id="port-search-form" class="filter-bar" action="{e(root+"advanced")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="workflow" value="port-designer"><input type="hidden" name="persona" value="{e(persona)}"><input type="hidden" name="ports" value="{e(ports)}"><input type="hidden" name="fields" value="{e(fields)}"><input type="hidden" name="template" value="{e(template)}"><input type="hidden" name="action" value="search">'
    body+=select("device",choices,device,"Device")+f'<label>Port identity contains<input name="port_q" maxlength="128" value="{e(keyword)}"></label><button>Find ports</button></form>'
    if device:
        found=port_choices(bundle,persona,device,keyword=keyword)
        body+='<p>'+e(pretty(found["collection_state"]))+' · '+str(found["total"])+' matching captured ports</p>'+table(("Port","Evidence","Select"),[tr(e(row["identity"]),e(pretty(row["state"])),f'<button type="button" data-add-port="{e(device+":"+row["identity"])}">Add port</button>' if row["state"]=="definition_observed" else "Review required") for row in found["rows"]])
        if any(row["state"]=="definition_observed" for row in found["rows"]):body+='<p><button type="button" id="add-visible-ports">Add visible qualified ports</button> <span id="port-selection-status" role="status"></span></p>'
        if found["truncated"]:body+='<p class="note">Refine the search to view remaining captured ports.</p>'
    body+="""<script>
    (()=>{
    const designForm=document.getElementById('port-design-form'), searchForm=document.getElementById('port-search-form');
    const candidates=Array.from(document.querySelectorAll('[data-add-port]'));
    function addPorts(buttons){
      const input=designForm.elements.ports;
      const rows=input.value.split(/\\r?\\n/).map(row=>row.trim()).filter(Boolean);
      const next=Array.from(new Set([...rows,...buttons.map(button=>button.dataset.addPort)]));
      const status=document.getElementById('port-selection-status');
      if(next.length>50||next.join('\\n').length>4096){if(status)status.textContent='Selection exceeds 50 ports or 4096 characters. Refine the selection.';return;}
      input.value=next.join('\\n');
      buttons.forEach(button=>button.textContent='Added');
      if(status)status.textContent=next.length+' selected ports';
    }
    candidates.forEach(button=>button.addEventListener('click',()=>addPorts([button])));
    const bulk=document.getElementById('add-visible-ports');
    if(bulk)bulk.addEventListener('click',()=>addPorts(candidates));
    searchForm.addEventListener('submit',()=>{searchForm.elements.ports.value=designForm.elements.ports.value;searchForm.elements.fields.value=designForm.elements.fields.value;searchForm.elements.template.value=designForm.elements.template.value;});
    })();
    </script>"""
    body+='</section>'
    if ports and query.get("action")!="search" and query.get("edit")!="1":
        if len(ports)>4096 or len(fields)>512:raise ValueError("Selection too large")
        pairs=[tuple(line.strip().split(":",1)) for line in ports.splitlines() if line.strip()]
        if any(len(pair)!=2 or not all(pair) for pair in pairs):raise ValueError("Use scope ID:port per line")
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
            target=review_port_template(bundle,persona,pairs,json.loads(template))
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
            result=design_port_profile(bundle,persona,pairs,[v.strip() for v in fields.split(",") if v.strip()])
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
    return page("Engineering review",body,workspace.nav(name),context_title="Port profile designer",extra_css=".port-template-save{margin-top:16px}")
