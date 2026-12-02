"""Hypothetical role and transport flow investigation."""
from .policy_flow_review import flow_review
from .workspace_views import load,url,scope_filter_form,select
from .workspace_ui import e,page,intro,metrics,table,tr,pretty,property_table,setting_value,badge,persona_label,FormValidationError

def policy_context_choices(bundle,persona,scope,family):
    """Positive captured selectors in exactly one context, not inferred matches."""
    from collections import Counter
    from .destination_review import DestinationEvidence
    index=DestinationEvidence(bundle)
    scopes=[]
    if persona!="Library":
        rows=bundle["results"][persona]["scopes"]
        counts=Counter(str(s["id"]) for s in rows)
        scopes=sorted((str(s["id"]),s["kind"]+" / "+(s.get("name") or str(s["id"])))
                      for s in rows if counts[str(s["id"])]==1)
    def choices(module):
        view=index.view(persona,scope,module)
        if view.get("status")!="list_parsed":return []
        return [(i,i) for i in sorted(view.get("profiles",{}))[:500]
                if index.target(persona,scope,module,i)["state"]=="definition_observed"]
    roles=choices("roles")
    return {"scope":scopes,"identity":choices(family),"source_role":roles,
            "destination_role":roles,"vrf":choices("vrfs")}

def captured_input(key,label,value,choices,required=True):
    return (f'<label>{e(label)}<input name="{e(key)}" list="policy-{e(key)}" value="{e(value)}" maxlength="256" {"required" if required else ""}></label>'
            +f'<datalist id="policy-{e(key)}">'+"".join(f'<option value="{e(i)}" label="{e(label)}"></option>' for i,label in choices)+'</datalist>')

POLICY_FORM_CSS = """
.policy-result-context{display:flex;align-items:center;justify-content:space-between;gap:8px 12px;flex-wrap:wrap;margin-bottom:8px}
.policy-selection{display:flex;flex-wrap:wrap;gap:4px 10px;overflow-wrap:anywhere;min-width:0;margin:0;font-size:13px}
.policy-selection span{max-width:100%;overflow-wrap:anywhere}
.policy-query{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;max-width:980px}
.policy-query fieldset{border:0;padding:0;margin:0;min-width:0}
.policy-query fieldset+fieldset{border-top:1px solid var(--line);padding-top:10px}
.policy-query legend{font-weight:650;padding:0 6px 0 0;margin-bottom:6px;color:var(--text)}
.policy-context-fields,.policy-criteria-fields{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:end}
.policy-query .filter-bar label{flex:1 1 165px;min-width:0}
.policy-query .filter-bar input,.policy-query .filter-bar select{width:100%;min-width:0}
.policy-query .policy-context-fields button{flex:none}
.policy-query .policy-context-pending{margin:0;color:var(--muted)}
.policy-query .policy-optional{margin:0;padding:0;flex:1 1 100%;min-width:0}
.policy-optional .policy-criteria-fields{margin-top:8px}
.policy-query .policy-review-action{justify-self:start}
@media(max-width:820px){
 .policy-query .filter-bar label{flex:1 1 calc(50% - 12px)}
 .policy-query .policy-context-fields button{min-height:36px}
}
"""

POLICY_FORM_SCRIPT = """<script>
(()=>{
 const form=document.querySelector('.policy-query');
 if(!form)return;
 const persona=form.elements.persona,scope=form.elements.scope;
 const review=form.querySelector('[data-policy-review]');
 const pending=form.querySelector('[data-context-pending]');
 const initial=[persona.value,scope.value];
 const dirty=()=>persona.value!==initial[0]||scope.value!==initial[1];
 function syncContext(){
  review.disabled=dirty();pending.hidden=!dirty();
 }
 persona.addEventListener('change',()=>{scope.value='';syncContext();});
 scope.addEventListener('input',syncContext);
 scope.addEventListener('change',syncContext);
 form.addEventListener('submit',event=>{
  if(event.submitter?.value==='context'&&dirty()){
   for(const name of ['identity','source_role','destination_role','vrf']){
    if(form.elements[name])form.elements[name].value='';
   }
  }else if(dirty()){
   event.preventDefault();syncContext();
  }
 });
 const protocol=form.elements.protocol,established=form.elements.established;
 if(protocol&&established){
  const syncProtocol=()=>{
   const udp=protocol.value==='IP_UDP';
   established.disabled=udp;established.closest('label').hidden=udp;
  };
  protocol.addEventListener('change',syncProtocol);syncProtocol();
 }
 syncContext();
})();
</script>"""

def policy_context_fields(bundle,persona,scope,choices):
    return ('<fieldset><legend>Captured context</legend><div class="filter-bar policy-context-fields">'
            +select("persona",[("Library","Library")]+[(p,persona_label(p)) for p in sorted(bundle["results"])],persona,"Function")
            +captured_input("scope","Scope ID (if not Library)",scope,choices["scope"],False)
            +'<button class="quiet" type="submit" name="operation" value="context" formnovalidate>Refresh context choices</button></div></fieldset>'
            '<p class="policy-context-pending" data-context-pending role="status" hidden>Refresh context before reviewing. Context-specific identities will be cleared.</p>')

def policy_form_error(workspace,name,body,title,message):
    error='<p class="note" role="alert">'+e(message)+'</p>'
    corrected=body.replace('<section>', '<section>'+error,1)
    raise FormValidationError(page("Engineering review",corrected,workspace.nav(name),extra_css=POLICY_FORM_CSS,context_title=title))

def port_input(key,label,value):
    # Preserve malformed submitted input for correction. Normal input uses native bounds.
    numeric = value.isascii() and value.isdecimal()
    attrs = 'type="number" min="0" max="65535" step="1"' if numeric else 'type="text" inputmode="numeric" pattern="[0-9]{1,5}" maxlength="5"'
    return f'<label>{e(label)}<input name="{e(key)}" {attrs} value="{e(value)}" required></label>'

def policy_result_header(root,name,picker,query,title,workflow,criteria):
    keys=("persona","scope","identity","source_role","destination_role","protocol","source_port",
          "destination_port","established","source_ip","destination_ip","vrf","destination")
    selection={key:query[key] for key in keys if key in query}
    edit=url(root,"advanced",snapshot=name,workflow=workflow,**selection,edit="1")
    return (intro(title,"",picker)
            +'<div data-no-section-index class="policy-result-context"><p class="policy-selection">'
            +" · ".join('<span>'+e(value)+'</span>' for value in criteria if value)
            +f'</p><a class="button" href="{edit}">Edit criteria</a></div>'
            +'<p class="filter-hint">Captured predicates only. Resultant enforcement and reachability are unverified.</p>')


def policy_flow_view(workspace,query):
    loaded,empty=load(workspace,query,"Engineering review","advanced",presets=False)
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Policy flow analyzer","Inspect literal criteria for a hypothetical role-to-role TCP/UDP flow. This is not an enforcement or reachability simulation.",picker)
    persona=query.get("persona","Library")
    scope=query.get("scope","")
    identity=query.get("identity","")
    if persona=="Library" and query.get("operation")=="context":scope=""
    if persona not in ("Library",*bundle["results"]) or persona=="Library" and scope:raise ValueError("Unknown policy context")
    protocol=query.get("protocol","IP_TCP")
    choices=policy_context_choices(bundle,persona,scope,"policies")
    body+=f'<section><form class="policy-query" method="get" action="{e(root+"advanced")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="workflow" value="flow">'
    body+=policy_context_fields(bundle,persona,scope,choices)
    body+='<fieldset><legend>Flow criteria</legend><div class="filter-bar policy-criteria-fields">'
    for key,label in (("identity","Policy name"),("source_role","Source role"),("destination_role","Destination role")):
        body+=captured_input(key,label,query.get(key,""),choices[key])
    body+=select("protocol",[("IP_TCP","TCP"),("IP_UDP","UDP")],protocol,"Protocol")
    body+=port_input("source_port","Source port",query.get("source_port","49152"))
    body+=port_input("destination_port","Destination port",query.get("destination_port","443"))
    body+=select("established",[("false","No"),("true","Yes")],query.get("established","false"),"TCP established")
    body+='</div><details class="policy-optional"'+(' open' if query.get("source_ip") or query.get("destination_ip") else '')+'><summary>Optional IP addresses</summary><div class="filter-bar policy-criteria-fields">'
    for key,label in (("source_ip","Source IP"),("destination_ip","Destination IP")):
        body+=f'<label>{e(label)}<input name="{key}" value="{e(query.get(key,""))}" maxlength="256"></label>'
    body+='</div></details></fieldset><button type="submit" class="primary policy-review-action" name="operation" value="review" data-policy-review>Review flow</button></form></section>'+POLICY_FORM_SCRIPT
    def invalid(message):
        policy_form_error(workspace,name,body,"Policy flow analyzer",message)
    if query.get("edit")!="1" and query.get("operation")!="context" and (query.get("operation")=="review" or identity and query.get("source_role") and query.get("destination_role")):
        if not identity or not query.get("source_role") or not query.get("destination_role"):
            invalid("Enter the policy name and both role identities.")
        if persona!="Library" and not scope:invalid("Choose the exact captured scope and refresh its context.")
        if protocol not in ("IP_TCP","IP_UDP"):invalid("Choose TCP or UDP.")
        established=query.get("established","false")
        if established not in ("true","false"):invalid("Choose whether the TCP connection is established.")
        try:
            source_port=int(query.get("source_port","49152"))
            destination_port=int(query.get("destination_port","443"))
        except ValueError:
            invalid("Enter whole-number source and destination ports between 0 and 65535.")
        if not 0<=source_port<=65535 or not 0<=destination_port<=65535:
            invalid("Enter source and destination ports between 0 and 65535.")
        from ipaddress import ip_address
        for key in ("source_ip","destination_ip"):
            value=query.get(key)
            if value:
                try:
                    if "%" in value:raise ValueError("Scoped address")
                    ip_address(value)
                except ValueError:
                    invalid("Enter literal IPv4 or IPv6 addresses, or leave the optional IP fields empty.")
        report=flow_review(bundle,persona,scope,identity,source_role=query["source_role"],destination_role=query["destination_role"],
                           protocol=protocol,source_port=source_port,destination_port=destination_port,
                           established=established=="true" if protocol=="IP_TCP" else None,source_ip=query.get("source_ip") or None,destination_ip=query.get("destination_ip") or None)
        criteria=[persona,scope,identity,query["source_role"]+" → "+query["destination_role"],
                  protocol.removeprefix("IP_")+" "+str(source_port)+" → "+str(destination_port)]
        if protocol=="IP_TCP":criteria.append("Established: "+established)
        if query.get("source_ip") or query.get("destination_ip"):
            criteria.append((query.get("source_ip") or "Any source IP")+" → "+(query.get("destination_ip") or "Any destination IP"))
        body=policy_result_header(root,name,picker,query,"Policy flow analyzer","flow",criteria)
        body+='<p class="compact-review-summary">Definition: '+e(pretty(report["definition_state"]))+' · Rule order: '+("Observed" if report["order_verified"] else "Unqualified")+' · Schema: '+e(pretty(report["schema"]))+'</p>'
        if report["schema"]=="qualified":
            body+='<p class="compact-review-summary"><strong>'+str(report["counts"].get("literal_candidate_match",0))+'</strong> literal candidates · <strong>'+str(report["counts"].get("predicate_unqualified",0))+'</strong> unqualified predicates</p>'
        body+='<section id="policy-flow-results"><h2>Rule-by-rule flow evidence</h2>'+table(("Position / index","Literal predicate","Differing criteria","Captured action","Action evidence"),[
            tr(e(str(r["position"])+" / "+str(r["index"])),e(pretty(r["status"])),
               ", ".join(e(pretty(k)) for k,v in r["criteria"].items() if v=="differs") or
               (badge("None observed","good") if r["criteria"] else "Not qualified"),setting_value(r["action"]) if r["action"] is not None else "No action captured",e(pretty(r["action_evidence"]["state"]))+
               ("<small>"+e(", ".join(r["action_evidence"]["additional_fields"]))+"</small>" if r["action_evidence"]["additional_fields"] else "")) for r in report["rows"]],search=True,mobile_records=True)+'<p class="filter-hint">Additional action fields are retained literally; side effects and action execution are unverified.</p></section>'
        if report["schema"]=="qualified":
            roles=report["role_evidence"]
            body+='<details><summary>Selected context evidence</summary>'+table(("Role identity","Definition evidence"),[tr(e(role),e(pretty(state))) for role,state in roles.items()])
            attachments=report["configured_attachments"]
            body+='<h3>Captured inbound policy references</h3><p class="muted">SVI collection count: '+("Confirmed" if attachments["collection_count_confirmed"] else "Unverified")+'. Missing references are not proof of no runtime attachment.</p>'
            if attachments["rows"]:
                body+=table(("Interface identity","Direction","Field"),[tr(e(row["identity"]),e(row["direction"]),e(row["field"])) for row in attachments["rows"]])
            body+='</details>'
        references=[(row,ref) for row in report["rows"] for ref in row.get("references",[])]
        if references:
            body+='<section><h2>Referenced definitions in selected context</h2><p>Service port membership and group visibility are separate evidence, not complete rule matches.</p>'+table(("Rule","Definition","Identity","Evidence","Literal component evidence"),[
                tr(e(str(row["position"])+" / "+str(row["index"])),e(ref["module"]),e(ref["identity"] or "Unresolved"),e(pretty(ref["state"])),
                   e(pretty(ref["destination_port_membership"])) if "destination_port_membership" in ref else
                   e(pretty(ref.get("address_axis",""))+": "+pretty(ref["membership"])) if "membership" in ref else "Not evaluated")
                for row,ref in references],search=True)+'</section>'
    body+=f'<p><a href="{url(root,"advanced",snapshot=name,workflow="acl-flow")}">Review role ACL destination prefixes</a></p>'
    return page("Engineering review",body,workspace.nav(name),extra_css=POLICY_FORM_CSS,context_title="Policy flow analyzer")
