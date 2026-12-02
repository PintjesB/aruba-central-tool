"""Customer-defined literal configuration checks; no arbitrary executable rules."""
import json
from .config_audit_rules import audit_rule,OPERATORS
from .workspace_views import load,url,scope_filter_form
from .workspace_ui import e,page,intro,metrics,table,tr,pretty,property_table,FormValidationError

def audit_rules_view(workspace,query):
    loaded,empty=load(workspace,query,"Configuration assessment","assessment")
    if empty:return empty
    root,name,bundle,picker=loaded
    body=intro("Custom configuration audit","Define a literal expected setting for captured effective profiles. Omitted fields are not defaults or proof of insecure behavior.",picker)
    if not bundle["results"]:return page("Configuration assessment",body,workspace.nav(name))
    persona=query.get("persona") or sorted(bundle["results"])[0]
    if persona not in bundle["results"]:raise ValueError("Unknown function")
    modules=sorted(bundle["results"][persona]["modules"])
    module=query.get("module") or (modules[0] if modules else "")
    if module and module not in modules:raise ValueError("Unknown module")
    scope=query.get("scope","");identity=query.get("identity","")
    path=query.get("field","")
    operator=query.get("operator","equals")
    value=query.get("expected","true")
    from .workspace_views import select
    options={p:{"module":[(m,m) for m in sorted(entry["modules"])],
                "scope":[("","All captured devices")]+[(s["id"],(s.get("name") or s["id"])+" / "+s["kind"]) for s in entry["scopes"]]} for p,entry in bundle["results"].items()}
    if scope and scope not in dict(options[persona]["scope"]):raise ValueError("Unknown audit cohort")
    body+=f'<section><form method="get" class="filter-bar" data-scope-filters="{e(json.dumps(options,ensure_ascii=False))}" action="{e(root+"assessment")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="audit-rules">'
    body+=select("persona",[(p,p) for p in sorted(bundle["results"])],persona,"Function")+select("module",[(m,m) for m in modules],module,"Profile family")
    body+=select("scope",options[persona]["scope"],scope,"Scope cohort")+f'<label>Profile identity (optional)<input name="identity" value="{e(identity)}" maxlength="512"></label>'
    body+=f'<label>Exact field path<input name="field" value="{e(path)}" placeholder="switchport/access-vlan" maxlength="512" required></label>'
    body+=select("operator",[(o,pretty(o)) for o in OPERATORS],operator,"Check")
    body+=f'<label>Expected JSON value<input name="expected" value="{e(value)}" maxlength="4096"></label><button>Evaluate rule</button></form><p><small>Examples: true, 20, "Guest", [20,30] for allowed values or array membership. Use / to select nested fields or a numeric array index. No scripts or regex are evaluated.</small></p></section>'
    if path and module:
        def invalid(message):
            error = '<p class="note" role="alert">' + e(message) + '</p>'
            corrected = body.replace('<section>', '<section>' + error, 1)
            raise FormValidationError(page("Configuration assessment",corrected,workspace.nav(name),context_title="Custom configuration audit"))
        if len(value)>4096:
            invalid("Expected value exceeds 4096 characters. Shorten it and try again.")
        try:
            expected=json.loads(value) if operator not in ("present","absent") else None
        except ValueError:
            invalid("Expected value must be valid JSON. Correct it and evaluate the rule again.")
        try:
            result=audit_rule(bundle,persona,module,path,operator,expected,scope=scope,identity=identity)
        except ValueError:
            invalid("Check the field path, selected operator and expected value. No rule was evaluated.")
        rule={"name":"Captured field check","persona":persona,"module":module,"field":path,"operator":operator,"expected":expected}
        if scope:rule["scope"]=scope
        if identity:rule["identity"]=identity
        document={"schema":1,"kind":"configuration_audit_rules","name":"Audit: "+module[:80],"rules":[rule]}
        from .audit_rule_collections import validate_collection
        try:
            validate_collection(document)
        except ValueError:
            body+='<p class="note">This rule exceeds the reusable collection limits. Refine the selectors before saving.</p>'
        else:
            body+=f'<section><h2>Reuse this check</h2><p>Save this exact rule as a local collection. Edit or combine it with other checks in Audit rule collections.</p><form method="post" action="{e(root+"audit-collection")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="collection" value="{e(json.dumps(document,ensure_ascii=False))}"><button name="operation" value="save">Save reusable audit check</button></form></section>'
        body+=metrics([("Selected devices",result["selected_devices"],"Observed cohort members"),("Uncertain membership",result["uncertain_membership"],"Excluded from literal checks")])
        body+=metrics([(pretty(k),v,"Captured observations") for k,v in sorted(result["counts"].items())])
        body+='<section><h2>Audit rule results</h2>'+table(("Device scope","Profile","Result","Literal value","Review"),[
            tr(e(r["scope"]),e(r["identity"]),e(pretty(r["status"])),e(json.dumps(r["value"],ensure_ascii=False)) if "value" in r else "Unavailable",
               f'<a href="{url(root,"report",snapshot=name,persona=persona,scope=r["scope"],module=module,identity=r["identity"],view="all")}">Inspect profile</a>') for r in result["rows"]],search=True)+'</section>'
        counts=result["device_evidence"]
        body+=('<p class="note">'+str(counts["inspected_collections"])+' collection contexts inspected; '
               +str(counts["unparsed_collections"])+' not parsed; '
               +str(counts["inspected_without_result_rows"])+' inspected without result rows; '
               +str(counts["selected_not_inspected"])+' selected devices not inspected. '
               'A missing result is not a match. Parsed collections do not imply count completeness.</p>')
        body+='<section><h2>Collection evidence</h2>'+table(("State","Device scopes"),[tr(e(pretty(k)),str(v)) for k,v in sorted(result["coverage"].items())])+'</section>'
        if result["truncated"]:body+='<p class="note">Audit result limit reached.</p>'
    return page("Configuration assessment",body,workspace.nav(name),context_title="Custom configuration audit")
