"""Wireless access review of existing captured AP configuration."""
from collections import Counter
from .central_tool import AP_PERSONAS
from .wireless_review import wireless_review
from .workspace_ui import e, page, intro, metrics, table, tr, pretty, module_label, property_table
from .workspace_views import load, scope_filter_form, device_options, url
from .access_review_filters import review_filter_fields, matching_rows, result_count, compact_review_filters, access_summary, ACCESS_REVIEW_CSS
from .vlan_membership import target_label


def wireless_review_view(workspace, query):
    loaded, empty = load(workspace, query, "Scopes", "scopes", presets=False)
    if empty:
        return empty
    root, name, bundle, picker = loaded
    body = intro("Wireless access review", "", picker)
    functions = {p: entry for p, entry in bundle["results"].items() if p in AP_PERSONAS}
    if not functions:
        return page("Scopes",body+'<section class="empty">No AP functions captured.</section>',workspace.nav(name), context_title="Wireless access")
    persona = query.get("persona") or sorted(functions)[0]
    if persona not in functions:
        raise ValueError("Unknown AP function")
    device, identity = query.get("device",""), query.get("identity","")
    controls = scope_filter_form(root,"scopes",name,{"results":functions},persona,
        (("device","Access point",device,lambda entry:device_options(entry,"Select AP")),),
        submit="Review wireless access",extra_fields=(("mode","Workspace","wireless",[("wireless","Wireless access")]),) + review_filter_fields(query))
    compare=not device and (query.get("wireless_task")=="compare" or any(query.get(k) for k in ("fleet_identity","variant_a","variant_b","fleet_cohort")))
    nav = '<nav class="assessment-nav access-review-nav" aria-label="Wireless tasks">'
    for label,params,active in (("Device configuration",{},not compare),("Compare SSIDs",{"wireless_task":"compare"},compare)):
        nav += f'<a class="button" href="{url(root,"scopes",snapshot=name,mode="wireless",persona=persona,**params)}"'+(' aria-current="true"' if active else '')+'>'+label+'</a>'
    nav += '</nav>'
    body = body.replace('<div class="page-intro"><div><h1>Wireless access review</h1></div>', '<div class="page-intro"><div><h1>Wireless access review</h1></div>' + nav, 1)
    body += '<div data-no-section-index>'
    if compare:
        from .wireless_fleet_review_view import ssid_fleet_view
        body += ssid_fleet_view(root,name,bundle,persona,query.get("fleet_identity",""),query.get("fleet_cohort",""),
                                query.get("variant_a",""),query.get("variant_b",""))
        return page("Scopes",body+'</div>',workspace.nav(name),context_title="Wireless access",extra_css=ACCESS_REVIEW_CSS)
    body += compact_review_filters(controls,query)
    if not device:
        from .access_fleet_view import fleet_view
        body += fleet_view(root,name,bundle,persona,"wireless",query=query)
        body += '<details><summary>Configuration only; client access unverified</summary><p>SSID and reference evidence does not establish authentication, authorization, broadcast availability or forwarding.</p></details>'
        return page("Scopes",body+'</div>',workspace.nav(name),context_title="Wireless access",extra_css=ACCESS_REVIEW_CSS)
    result = wireless_review(bundle,persona,device,workspace.advanced_snapshot(bundle)["references"])
    all_rows = result["rows"]
    rows = matching_rows(all_rows, query)
    counts = Counter(row["evidence"]["effective"]["state"] for row in rows)
    body += f'<p><a href="{url(root,"scopes",snapshot=name,mode="device",persona=persona,device=device)}">Review selected AP</a></p>'
    body += access_summary([("SSID identities",len(rows)),
                            ("effective bodies",counts["observed"]),
                            ("effective evidence gaps",sum(n for k,n in counts.items() if k not in ("observed","count_confirmed_absent"))),
                            ("different bodies",sum(row["comparison"]=="different_body" for row in rows))])
    body += result_count(all_rows, rows)
    body += '<section><h2>SSID configuration evidence</h2><p>Saved collection: '+e(pretty(result["views"]["local"]["state"]))+'; effective collection: '+e(pretty(result["views"]["effective"]["state"]))+'. Count evidence: '+("confirmed" if result["views"]["local"]["count_confirmed"] else "unverified")+' / '+("confirmed" if result["views"]["effective"]["count_confirmed"] else "unverified")+'.</p>'
    def link(row):
        return url(root,"scopes",snapshot=name,mode="wireless",persona=persona,device=device,identity=row["identity"],evidence_state=query.get("evidence_state",""),body_comparison=query.get("body_comparison",""),fleet_cohort=query.get("fleet_cohort",""))+"#wireless-detail"
    body += table(("SSID identity","Saved","Effective","Body comparison","Direct reference observations","Review"),[
        tr(e(row["identity"]),e(pretty(row["evidence"]["local"]["state"])),e(pretty(row["evidence"]["effective"]["state"])),
           e(pretty(row["comparison"])),str(len(row["references"])),f'<a href="{link(row)}">Inspect SSID</a>')
        for row in rows],search=True)+'</section>'
    if identity:
        selected = next((row for row in rows if row["identity"]==identity),None)
        if selected is None:
            raise ValueError("Unknown observed SSID identity")
        body += '<section id="wireless-detail"><h2>'+e(identity)+' · Access configuration</h2>'
        for side, title in (("local","Saved"),("effective","Effective")):
            evidence=selected["evidence"][side]
            body += '<h3>'+title+' evidence</h3><p>'+e(pretty(evidence["state"]))+'</p>'
            if evidence["collection_body"] is not None:
                body += property_table(evidence["collection_body"])
            if evidence["annotations"]:
                body += '<details><summary>Collection source annotations</summary>'+property_table(evidence["annotations"])+'</details>'
            if evidence["individual_body"] is not None:
                body += '<details><summary>Independent individual body</summary>'+property_table(evidence["individual_body"])+'</details>'
        body += '<h3>Direct access references</h3><p>Role, VLAN, authentication and other reference candidates retain their exact source view and field. No missing target is inferred from an unavailable read.</p>'
        body += table(("Source view","Field","Target module","Target","Evidence"),[
            tr(e(pretty(ref.get("source_view","effective"))),e(" / ".join(map(str,ref.get("path",[])))),
               e(module_label(ref["target_module"])),e(target_label(ref)),e(pretty(ref["status"])))
            for ref in selected["references"]],search=True)
        from .wireless_review import wireless_access_chain
        chain=wireless_access_chain(bundle,persona,device,identity,workspace.advanced_snapshot(bundle)["references"])
        body += '<h3>Downstream access chain</h3><p>Only qualified edges in this AP’s effective context are traversed. Neither a resolved chain nor a missing dependency establishes client access behavior.</p>'
        if chain["root_state"]!="observed":
            body += '<p>Effective SSID root is not qualified for traversal.</p>'
        body += table(("Reachable profile","Depth","Observed path"),[
            tr(e(module_label(p["module"])+" / "+p["identity"]),str(p["depth"]),
               e(" → ".join([identity]+[target_label(ref) for ref in p["edges"]])))
            for p in chain["paths"]],search=True)
        body += '<h4>Unqualified boundaries</h4>'+table(("Last qualified profile","Next target","Evidence"),[
            tr(e(module_label(p["module"])+" / "+p["identity"]),
               e(module_label(p["unqualified_edge"]["target_module"])+" / "+target_label(p["unqualified_edge"])),
               e(pretty(p["unqualified_edge"]["status"]))) for p in chain["boundaries"]],search=True)
        if chain["cycles"]:
            body += '<p>'+str(len(chain["cycles"]))+' captured dependency cycle witnesses require review.</p>'
        if chain["truncated"]:
            body += '<p class="note">Access chain review limit reached. Additional evidence may exist.</p>'
        fleet_target = url(root,"scopes",snapshot=name,mode="wireless",persona=persona,fleet_identity=identity,fleet_cohort=query.get("fleet_cohort",""))
        body += f'<p><a href="{fleet_target}#wireless-fleet-comparison">Compare this SSID across access points</a></p>'
        body += f'<p><a class="button" href="{url(root,"impact",snapshot=name,module="wlan-ssids",identity=identity,persona=persona,scope=device,direction="dependencies")}">Trace downstream access dependencies</a></p></section>'
    body += '<section><h2>Access dependency collection coverage</h2><p>These are captured module observations, not proof that a module applies to this AP or SSID.</p>'+table(
        ("Module","Effective collection","Observed identities","Count evidence"),[
        tr(e(module_label(row["module"])),e(pretty(row["state"])),str(row["observed_identities"]) if row["observed_identities"] is not None else "Unavailable",
           "Confirmed" if row["count_confirmed"] else "Unverified") for row in result["access_coverage"]])+'</section>'
    body += '<details><summary>Configuration only; client access unverified</summary><p>SSID and reference evidence does not establish authentication, authorization, broadcast availability or forwarding.</p></details>'
    return page("Scopes",body+'</div>',workspace.nav(name), context_title="Wireless access",extra_css=ACCESS_REVIEW_CSS)
