"""Private routed configuration workbench."""
from collections import Counter
from .routing_review import ROUTING_FUNCTIONS, ROUTING_MODULES, routing_review
from .workspace_ui import e, page, intro, metrics, table, tr, pretty, module_label, property_table
from .workspace_views import load, scope_filter_form, device_options, url
from .access_review_filters import review_filter_fields, matching_rows, result_count


def routing_review_view(workspace, query):
    loaded, empty = load(workspace, query, "Scopes", "scopes", presets=False)
    if empty:
        return empty
    root, name, bundle, picker = loaded
    body = intro("Routing configuration review", "", picker)
    functions = {p: entry for p, entry in bundle["results"].items() if p in ROUTING_FUNCTIONS}
    if not functions:
        return page("Scopes",body+'<section class="empty">No switch or gateway functions captured.</section>',workspace.nav(name), context_title="Routing configuration",extra_css=".assessment-nav a[aria-current=true]{background:var(--primary);color:white}.assessment-nav{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}")
    persona = query.get("persona") or sorted(functions)[0]
    if persona not in functions:
        raise ValueError("Unknown routing function")
    device, module, identity = (query.get(k,"") for k in ("device","module","identity"))
    if module and module not in ROUTING_MODULES or identity and not module:
        raise ValueError("Unknown routing profile selector")
    controls = scope_filter_form(root,"scopes",name,{"results":functions},persona,
        (("device","Device",device,lambda entry:device_options(entry,"Select device")),),
        submit="Review routing",extra_fields=(("mode","Workspace","routing",[("routing","Routing configuration")]),
        ("module","Profile family",module,[("","All routing families")]+[(m,module_label(m)) for m in ROUTING_MODULES])) + review_filter_fields(query))
    compare = not device and (query.get("routing_task") == "compare" or any(query.get(k) for k in ("fleet_module","fleet_identity","variant_a","variant_b")))
    body += '<div data-no-section-index><nav class="assessment-nav" aria-label="Routing tasks">'
    for label, params, active in (
        ("Device configuration", {}, not compare),
        ("Compare profiles", {"routing_task":"compare"}, compare)):
        body += f'<a class="button" href="{url(root,"scopes",snapshot=name,mode="routing",persona=persona,**params)}"'+(' aria-current="true"' if active else '')+'>'+label+'</a>'
    body += '</nav>'
    if compare:
        from .routing_fleet_review_view import routing_fleet_view
        body += routing_fleet_view(root,name,bundle,persona,query.get("fleet_module",""),query.get("fleet_identity",""),
                                   query.get("variant_a",""),query.get("variant_b",""),query.get("fleet_cohort",""))
        return page("Scopes",body+'</div>',workspace.nav(name), context_title="Routing configuration",extra_css=".assessment-nav a[aria-current=true]{background:var(--primary);color:white}.assessment-nav{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}")
    body += controls
    if not device:
        from .access_fleet_view import fleet_view
        body += fleet_view(root,name,bundle,persona,"routing",module,query=query)
        return page("Scopes",body+'</div>',workspace.nav(name), context_title="Routing configuration",extra_css=".assessment-nav a[aria-current=true]{background:var(--primary);color:white}.assessment-nav{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}")
    result = routing_review(bundle,persona,device)
    rows = [r for r in result["rows"] if not module or r["module"] == module]
    all_rows = rows
    rows = matching_rows(all_rows, query)
    counts = Counter(r["evidence"]["effective"]["state"] for r in rows)
    body += f'<p><a href="{url(root,"scopes",snapshot=name,mode="device",persona=persona,device=device)}">Review selected device</a></p>'
    summary = [(len(rows),"profiles"),(sum(r["comparison"]=="different_body" for r in rows),"different bodies"),
               (sum(n for k,n in counts.items() if k not in ("observed","count_confirmed_absent")),"unqualified effective observations")]
    body += '<div class="assignment-summary">' + " · ".join(f'<strong>{value}</strong> {label}' for index,(value,label) in enumerate(summary) if index==0 or value) + '</div>'
    coverage_html = '<section><h2>Routing collection coverage</h2><p>Candidate profile families are not a platform support claim.</p>'+table(
        ("Module","Saved collection","Effective collection","Count evidence"),[
            tr(e(module_label(row["module"])),e(pretty(row["views"]["local"]["state"])),e(pretty(row["views"]["effective"]["state"])),
               ("Confirmed" if row["views"]["local"]["count_confirmed"] else "Unverified")+" / "+("Confirmed" if row["views"]["effective"]["count_confirmed"] else "Unverified"))
            for row in result["coverage"]])+'</section>'
    def link(row):
        return url(root,"scopes",snapshot=name,mode="routing",persona=persona,device=device,module=row["module"],identity=row["identity"],evidence_state=query.get("evidence_state",""),body_comparison=query.get("body_comparison",""),fleet_cohort=query.get("fleet_cohort",""))+"#routing-detail"
    vrf = result["vrf_review"]
    effective_refs = [r for r in vrf["references"] if r["view"] == "effective" and r["source"] == "collection_body"]
    worklist_header = body
    body = '<details class="assignment-support"><summary>Routing dependencies and collection evidence</summary><section><h2>VRF compatibility</h2><p>Explicit interface, service and role ACL references against the same device and view. A saved reference need not have a saved VRF definition. Effective absence is a captured discrepancy, not proof of forwarding failure. Omitted defaults are not inferred.</p>'
    body += metrics([("Effective reference observations",len(effective_refs),"Literal configured references"),
                     ("Effective VRF not observed",vrf["effective_counts"].get("effective_vrf_not_observed",0),"Count-confirmed definition absence"),
                     ("Unqualified references",sum(n for k,n in vrf["effective_counts"].items() if k not in ("same_view_definition_observed","effective_vrf_not_observed")),"Source or target unresolved")])
    body += '<details><summary>Inspect VRF reference evidence · '+str(len(vrf["references"]))+' observations</summary>'+table(
        ("Consumer","VRF","View / source","Reference evidence","Target evidence"),[
            tr(e(module_label(r["module"]))+'<small>'+e(r["identity"])+' · '+e(" / ".join(map(str,r["path"])))+'</small>',
               e(r["vrf"] or "Unqualified"),e(pretty(r["view"]))+'<small>'+e(pretty(r["source"]))+'</small>',
               e(pretty(r["status"])),e(pretty(r["target_state"])))
            for r in vrf["references"]],search=True)+'</details></section>'
    policies=result["policy_review"]
    if policies["references"]:
        body += '<section><h2>Inbound SVI policy associations</h2><p>Explicit captured inbound policy references. Role-associated definitions require review; missing association remains unqualified. No enforcement or platform compatibility is inferred.</p>'
        body += table(("Effective reference state","Observations"),[
            tr(e(pretty(state)),str(count)) for state,count in sorted(policies["effective_counts"].items())])
        body += '<details><summary>Inspect inbound policy evidence</summary>'+table(
            ("SVI","Policy","View / source","Type / association","Reference state","Definition state"),[
                tr(e(r["interface"]),e(r["policy"] or "Unqualified"),
                   e(pretty(r["view"]))+'<small>'+e(pretty(r["source"]))+'</small>',
                   e(r.get("policy_type") or "Unqualified")+'<small>'+e(r.get("association") or "Unqualified")+'</small>',
                   e(pretty(r["status"])),e(pretty(r["target_state"])))
                for r in policies["references"]],search=True)+'</details></section>'
    supporting = body + coverage_html + '</details>'
    body = worklist_header
    body += result_count(all_rows, rows)
    body += '<section><h2>Routing profile evidence</h2><details class="context-help"><summary>Only explicit routed Ethernet/LAG settings</summary><p>Omitted defaults are not inferred.</p></details>'+table(
        ("Module","Identity","Saved","Effective","Comparison","VLAN associations","Review"),[
            tr(e(module_label(r["module"])),e(r["identity"]),e(pretty(r["evidence"]["local"]["state"])),e(pretty(r["evidence"]["effective"]["state"])),
               e(pretty(r["comparison"])),e(", ".join(sorted({a["vlan"] for a in r["vlan_associations"]})) or "None established"),
               f'<a href="{link(r)}">Inspect routing profile</a>') for r in rows],search=True)+'</section>'
    if identity:
        selected = next((r for r in rows if r["identity"]==identity and r["module"]==module),None)
        if selected is None:
            raise ValueError("Unknown observed routing profile")
        body += '<section id="routing-detail"><h2>'+e(identity)+' · Routing profile</h2>'
        for side,title in (("local","Saved"),("effective","Effective")):
            evidence=selected["evidence"][side]
            body += '<h3>'+title+' evidence</h3><p>'+e(pretty(evidence["state"]))+'</p>'
            if evidence["collection_body"] is not None:
                body += property_table(evidence["collection_body"])
            if evidence["individual_body"] is not None:
                body += '<details><summary>Independent individual body</summary>'+property_table(evidence["individual_body"])+'</details>'
        if selected["vlan_associations"]:
            body += '<h3>Explicit VLAN interface associations</h3><p>Positive SVI identity evidence remains topology-specific. Count-confirmed absence is a captured discrepancy, not proof of a broken VLAN.</p>'+table(
                ("VLAN","View","Source","Layer 2 evidence","Multiple effective SVI identities"),[
                    tr(e(a["vlan"]),e(pretty(a["view"])),e(pretty(a["source"])),e(pretty(a["vlan_state"])), "Observed" if a["duplicate_effective_svi"] else "Not established")
                    for a in selected["vlan_associations"]])
        from .routing_fleet_review import FLEET_ROUTING_MODULES
        if module in FLEET_ROUTING_MODULES:
            fleet_target = url(root,"scopes",snapshot=name,mode="routing",persona=persona,fleet_module=module,fleet_identity=identity,fleet_cohort=query.get("fleet_cohort",""))
            body += f'<p><a href="{fleet_target}#routing-fleet-comparison">Compare this profile across devices</a></p>'
        body += f'<p><a href="{url(root,"impact",snapshot=name,module=module,identity=identity,persona=persona,scope=device)}">Trace observed dependencies</a></p></section>'
    body += supporting
    return page("Scopes",body+'</div>',workspace.nav(name), context_title="Routing configuration",extra_css=".assessment-nav a[aria-current=true]{background:var(--primary);color:white}.assessment-nav{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}")
