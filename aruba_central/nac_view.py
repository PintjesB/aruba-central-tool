"""Private NAC registration and tag inspection."""
from .workspace_ui import e, page, intro, metrics, table, tr, badge, pretty, inspect, property_table, copy_button, finding_actions, remediation_text
from .workspace_views import load, list_items, url
from .history_view import private_export
from .nac_review import nac_review


def nac_view(workspace, query):
    loaded, empty = load(workspace, query, "NAC identities", "nac")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    report = nac_review(bundle)
    from .review_dispositions import snapshot_binding
    binding = snapshot_binding(workspace, name, bundle)
    if "registration" in query or "policy" in query or query.get("export") == "1":
        if query.get("binding") != binding:
            raise ValueError("NAC evidence or snapshot changed; reopen the worklist")
    if "registration" in query:
        try:
            index = int(query["registration"])
        except (TypeError, ValueError):
            raise ValueError("Invalid registration selector") from None
        if not 0 <= index < len(report["rows"]):
            raise ValueError("Unknown captured registration")
        row = report["rows"][index]
        body = intro("Registration evidence", "Exact captured registration; not a live authorization result.", picker)
        body += f'<p><a href="{url(root, "nac", snapshot=name)}#nac-registrations">Back to MAC registration worklist</a></p>'
        body += '<section><h2>' + e(row["display_name"] or row["id"] or "Captured registration") + '</h2>' + registration_detail(row) + '</section>'
        return page("NAC identities", body, workspace.nav(name))
    from .nac_authorization import policy_review
    from .nac_binding_review import nac_bindings, context_label, visibility_summary
    policies = policy_review(bundle)
    bindings = nac_bindings(bundle, report, policies)
    if query.get("export") == "1":
        body = intro("Export private NAC report", "Full captured registration, authorization and binding review. Keep this data private.", picker)
        body += f'<p><a href="{url(root, "nac", snapshot=name)}">Back to NAC overview</a></p>'
        body += '<section><p>Registration and static tag association do not establish live authentication, authorization, effective role or VLAN. Named MPSK secret collection is excluded.</p>' + private_export("nac-registration-review", {"snapshot": name, "report": report, "authorization": policies, "bindings": bindings}) + '</section>'
        return page("NAC identities", body, workspace.nav(name))
    from .nac_policy_review import policy_context_link, policy_review_view, role_evidence_label
    if "policy" in query:
        return policy_review_view(root, name, binding, picker, workspace.nav(name), policies, bindings,
                                  query["policy"], query.get("rule"))
    selected = query.get("tag")
    if selected is not None:
        from .nac_tag_review import tag_review_view
        return tag_review_view(root, name, picker, workspace.nav(name), report, bindings, selected, binding)
    rows = report["rows"]
    body = intro("NAC identities", "", picker)
    tasks = [("nac-registrations","MAC registrations"),("nac-policies","Authorization policies"),
             ("nac-tags","Static tags"),("nac-vlan","VLAN enforcement"),
             ("nac-roles","Role enforcement"),("nac-services","Service inventory")]
    if policies["authentication"]:
        tasks.insert(2, ("nac-authentication","Authentication profiles"))
    body += '<nav class="verification-tabs nac-task-nav" data-page-section-nav aria-label="NAC worklists">' + " ".join(
        f'<a href="#{anchor}">{label}</a>' for anchor,label in tasks) + '</nav>'
    navigation = body
    body = '<p class="compact-review-summary">' + f'<strong>{len(rows)}</strong> registrations'
    if report["duplicate_mac_groups"]:
        body += f' · <strong>{len(report["duplicate_mac_groups"])}</strong> duplicate MAC groups'
    body += '</p>'
    if not report["count_confirmed"]:
        body += '<p class="note">Registration count not confirmed. Missing identities or tags are not evidence of absence.</p>'
    services = bundle.get("nac_service_inventory")
    service_html = ""
    service_html += '<section id="nac-services"><h2>Service inventory</h2>'
    if not services:
        service_html += '<p class="muted">Not collected in this snapshot. Available in new Deep captures.</p>'
    else:
        service_rows = []
        for row in services.get("operations", []):
            if row.get("operation") in ("cnac-dpp-reg", "cnac-job"):
                service_rows.append(tr(e(row["operation"]), e(pretty(row["status"])), e(row["rows"]),
                    e(row["total"] if row["total"] is not None else "Unavailable"),
                    "Confirmed" if row.get("count_confirmed") is True else "Unverified",
                    "Yes" if row.get("next_cursor_present") else "No"))
        service_html += table(("Collection", "Read state", "Observed rows", "Reported total", "Count", "Next cursor"), service_rows)
        detail_rows = [tr(e(row["operation"]), str(row["attempted"]),
                           e(", ".join(f"{pretty(k)}: {v}" for k, v in sorted(row["outcomes"].items())) or "No observed identity queried"))
                       for row in services.get("operations", []) if row.get("operation") in ("cnac-dpp-reg/:id", "cnac-job/:job-id/status")]
        service_html += table(("Individual operation", "Attempts", "Evidence"), detail_rows)
        service_html += '<p class="note">Bounded first-page reads and up to two observed identity checks per endpoint. No raw registration credentials, job payloads or downloads are retained. An unverified count does not establish absence. Populated schema and full pagination remain unqualified.</p>'
    service_html += '<h3>Capture evidence</h3>' + table(("Collection","Read state"), [
        tr("Authorization policies", e(pretty(policies["policy_capture_status"]))),
        tr("Authentication profiles", e(pretty(policies["auth_capture_status"]))),
        tr("Identity stores", e(pretty(policies["store_capture_status"]))),
        tr("Observed policy order", "Verified" if policies["policy_order_verified"] else "Unverified"),
        tr("Count-confirmed policy order", "Verified" if policies.get("complete_policy_order_observed",False) else "Unverified")])
    service_html += f'<p><a href="{url(root, "nac", snapshot=name, export="1", binding=binding)}">Full private NAC report</a></p></section>'
    body += '<section id="nac-registrations"><h2>MAC registration worklist</h2>'
    listing = []
    duplicates = {v["mac"] for v in report["duplicate_mac_groups"]}
    def registration_priority(item):
        index,row=item
        return (row["mac"] not in duplicates and bool(row["mac"]),
                -sum(ref["status"] in ("ambiguous","unresolved") for ref in row["references"]),
                str(row["display_name"] or "").casefold(),index)
    body += '<p class="filter-hint">Duplicates, invalid identities and unresolved tags first. Registration state is not a live authentication result.</p>'
    for index, row in sorted(enumerate(rows),key=registration_priority):
        tag_status = "Not returned" if not row["tags_observed"] else ", ".join(str(ref["value"]) for ref in row["references"]) or "Explicitly empty"
        unresolved = sum(ref["status"] in ("ambiguous", "unresolved") for ref in row["references"])
        findings = (["Duplicate MAC"] if row["mac"] in duplicates else ["Invalid or missing MAC"] if not row["mac"] else [])
        if unresolved:
            findings.append(f"{unresolved} unresolved tags")
        finding = " · ".join(e(value) for value in findings) or "No identity finding"
        listing.append(tr(f'<strong>{e(row["display_name"] or "")}</strong>', e(row["record"].get("macAddress") or "Unavailable"),
                          finding, "Enabled" if row["enabled"] is True else "Disabled" if row["enabled"] is False else "Unknown",
                          e(tag_status),
                          finding_actions(
                              f'<a href="{url(root, "nac", snapshot=name, registration=index, binding=binding)}">Review registration</a>',
                              copy_button(remediation_text(row["display_name"] or row["id"] or "Captured registration",
                                                           row["record"].get("macAddress") or "Unavailable", finding,
                                                           "Review the captured registration. This is not a live authorization result.")))))
    body += table(("Name", "MAC address", "Review finding", "State", "Static tags", ""), listing, search=True) + '</section>'
    registration_html = body + '<p><a class="context-task-link" href="' + url(root,"scopes",snapshot=name,mode="practical",workflow="client") + '">Investigate client</a></p>'
    body = '<section id="nac-tags"><h2>Static tag definitions</h2><details class="context-help"><summary>Observed registration usage only</summary><p>Counts are exact captured registration values, not a complete policy-use inventory. Name matches do not establish immutable identity.</p></details>'
    body += table(("Tag ID", "Name", "ID occurrences", "Name occurrences", ""), [
        tr(e(identity), f'<a href="{url(root, "nac", snapshot=name, tag=identity)}">{e(profile.get("name") or identity)}</a>', str(report["tag_usage"].get(identity, 0)),
           str(report["tag_usage"].get(profile.get("name") or "", 0)),
           inspect("Static tag evidence", property_table(profile), "Inspect")) for identity, profile in report["tag_definitions"].items()], search=True) + '</section>'
    tag_html = body
    if report["duplicate_mac_groups"]:
        registration_html += '<details open><summary>Duplicate registration identities</summary>' + table(("Normalized MAC", "Registration IDs"), [
            tr(e(row["mac"]), list_items(row["ids"])) for row in report["duplicate_mac_groups"]]) + '</details>'
    body = ""
    def refs(value):
        return table(("Identity store reference", "Evidence"), [
            tr(e(row["identity"]), badge(pretty(row["status"]))) for row in value["references"]]) if value["status"] == "observed" else '<p>Identity store list not qualified.</p>'
    def attrs(values):
        return table(("Attribute type", "Name", "Value", "Source"), [
            tr(e(v["kind"]), e(v["name"]), e(v["value"]), e(v["source"])) for v in values])
    auth_html = ""
    if policies["authentication"]:
        auth_html = '<section id="nac-authentication"><h2>Authentication profiles</h2>' + table(("Name", "Method", "Networks", ""), [
            tr(e(p["name"]), e(p["type"]), property_table(p["networks"]),
               inspect("Authentication evidence", refs(p["identity_stores"]), "Review stores"))
            for p in policies["authentication"]], search=True) + '</section>'
    body = '<section id="nac-policies"><h2>Authorization policies</h2>'
    if not policies.get("complete_policy_order_observed", False):
        body += '<p class="note">Policy collection or evaluation order is incomplete. Do not infer missing policies.</p>'
    body += '<p class="muted">Captured policies; live authorization unverified.</p>'
    from .nac_condition_review import condition_relationships
    condition_preview = condition_relationships(policies,differences_only=True,limit=1)
    if condition_preview["pairs"] or condition_preview["truncated"]:
        body += f'<p><a href="{url(root,"nac",snapshot=name,condition_review="differences",binding=binding)}#nac-condition-differences">Review condition differences</a></p>'
    if query.get("condition_review")=="differences":
        if query.get("binding")!=binding:raise ValueError("NAC evidence or snapshot changed; reopen the worklist")
        comparisons=condition_relationships(policies,differences_only=True,limit=200)
        body+='<section id="nac-condition-differences"><h3>Identical literal conditions, different candidate attributes</h3><p>Pairs have identical captured policy/store/rule conditions and different qualified candidate attributes. Disabled or unknown enable states remain separate. No rule selection or behavioral equivalence is established.</p>'
        def occurrence(row):
            return f'<a href="{url(root,"nac",snapshot=name,policy=row["policy_id"],rule=row["rule_index"],binding=binding)}">{e(row["policy_id"]+" / "+str(row["rule_index"]+1))}</a>'
        body+=table(("First occurrence","Second occurrence","Both explicitly enabled"),[tr(occurrence(row["left"]),occurrence(row["right"]),e(str(row["both_explicitly_enabled"]))) for row in comparisons["pairs"]],search=True)
        if comparisons["truncated"]:body+='<p class="note">Comparison budget reached; additional differences may exist.</p>'
        body+='</section>'
    policy_rows = []
    for p in policies["policies"]:
        detail = '<h3>Policy preconditions</h3>' + property_table(p["conditions"]) + '<h3>Identity stores</h3>' + refs(p["identity_stores"])
        detail += '<h3>Default enforcement attributes</h3>' + attrs(p["default_attributes"]) + list_items(p["default_gaps"])
        detail += '<h3>Rule evaluation order</h3><p>Order observed: ' + e(str(p["rule_order_verified"])) + '</p>'
        for rule in p["rules"]:
            detail += '<h4>Rule position ' + e(rule["position"]) + ' (captured #' + str(rule["captured_index"]+1) + ')</h4><p>Enabled: ' + e(str(rule["enabled"])) + ' · ' + e(pretty(rule["status"])) + '</p>'
            detail += property_table(rule["conditions"]) + '<h4>Explicit rule attributes</h4>' + attrs(rule["attributes"])
            if rule["gaps"]:
                detail += '<p class="note">Combined enforcement unqualified. Explicit attributes above are partial observations.</p>' + list_items(rule["gaps"])
            else:
                detail += '<h4>Conditional default + rule attributes</h4>' + attrs(rule["combined_candidate_attributes"])
        policy_rows.append(tr(e(p["position"]), f'<a href="{url(root, "nac", snapshot=name, policy=p["id"], binding=binding)}">{e(p["name"] or p["id"])}</a>', e(p["type"]), e(str(p["enabled"])),
                              str(len(p["rules"])), inspect("Authorization policy evidence", detail, "Review rules")))
    body += table(("Position", "Policy", "Type", "Enabled", "Observed rules", ""), policy_rows, search=True, view_options=False) + '</section>'
    policy_html = body
    body = '<details open><summary>Tag and policy cross-reference</summary><details class="context-help"><summary>Exact condition matches are candidates, not authorization results</summary><p>Matching values do not establish attribute semantics or rule applicability.</p></details>'
    body += table(("Tag", "Registered identity count", "Condition observations", ""), [
        tr(f'<a href="{url(root, "nac", snapshot=name, tag=tag["id"])}">{e(tag["name"] or tag["id"])}</a>', str(tag["registered_id_count"]), str(len(tag["condition_observations"])),
           inspect("Tag condition evidence", table(("Policy", "Rule", "Attribute", "Operator", "Value"), [
               tr(e(v["policy"]), policy_context_link(root, name, binding, v),
                  e(v["attribute"]), e(v["operator"]), e(v["value"])) for v in tag["condition_observations"]]), "Review"))
        for tag in bindings["tag_summary"]], search=True) + '</details>'
    tag_html += body
    body = '<section id="nac-vlan"><h2>Configured VLAN enforcement</h2><details class="context-help"><summary>Configured VLAN visibility, not client authorization</summary><p>A missing VLAN does not prove that a switch is affected. Client location and actual authorization are unverified.</p></details>'
    vlan_rows = []
    for target in bindings["vlan_targets"]:
        visibility = bindings["vlan_visibility"].get(target["vlan_id"], [])
        counts = visibility_summary(visibility)
        details = table(("Function", "Switch", "VLAN name", "Visibility"), [
            tr(e(v["persona"]), e(v["device"]), e(v["name"] or ""), badge(pretty(v["status"]))) for v in visibility], search=True)
        vlan_rows.append(tr(e(target["policy"]), policy_context_link(root, name, binding, target, "Default"),
                            e(target["value"]), badge(pretty(target["status"])), str(counts["observed"]),
                            str(counts["absent"]), str(counts["other"]),
                            inspect("Switch VLAN evidence", details, "Review")))
    body += table(("Policy", "Rule position", "VLAN attribute", "Evidence", "Observed", "Confirmed absent", "Other evidence", ""), vlan_rows, search=True) + '</section>'
    vlan_html = body
    role_review=bindings["role_enforcement"]
    body='<section id="nac-roles"><h2>Role enforcement evidence</h2><details class="context-help"><summary>Role visibility, not client authorization</summary><p>Explicit ATTR_ARUBA_ROLE and Aruba-User-Role attributes remain distinct from exact role-name candidates. Partial enforcement means the full rule output is not qualified. Similar names are not aliases; applicability is unverified.</p></details>'
    role_rows=[]
    for target in role_review["targets"]:
        evidence=role_review["visibility"][target["role_identity"]]
        counts=visibility_summary(evidence["devices"])
        detail=('<p>Library: '+e(pretty(evidence["library_status"]))+'</p><p>Other exact names differing in case: '+e(", ".join(evidence["similar_exact_names"]) or "None observed")+'</p>'
                +table(("Function","Device","Role visibility","Library body comparison"),[
                    tr(e(r["persona"]),e(r["device"]),badge(pretty(r["status"])),e(pretty(r["library_comparison"]))) for r in evidence["devices"]],search=True))
        role_rows.append(tr(e(target["policy"]),policy_context_link(root,name,binding,target,"Default"),e(target["name"]),e(target["role_identity"]),
                             badge(role_evidence_label(target)),str(counts["observed"]),str(counts["absent"]),
                             str(counts["other"]),inspect("Role evidence",detail,"Review")))
    body+=table(("Policy","Rule","Attribute","Exact value","Evidence","Observed","Confirmed absent","Other evidence",""),role_rows,search=True)+'</section>'
    role_html = body
    panels = (("nac-registrations",registration_html), ("nac-policies",policy_html),
              ("nac-tags",tag_html), ("nac-vlan",vlan_html), ("nac-roles",role_html), ("nac-services",service_html))
    if auth_html:
        panels += (("nac-authentication",auth_html),)
    body = navigation + "".join(f'<div data-nac-task="{key}">{content}</div>' for key,content in panels)
    body += """<script>
(function(){
 const tasks=Array.from(document.querySelectorAll('[data-nac-task]'));
 const nav=document.querySelector('.nac-task-nav');
 function activate(){
  const target=document.getElementById(location.hash.slice(1));
  const selected=target?.closest('[data-nac-task]')?.dataset.nacTask||'nac-registrations';
  for(const task of tasks)task.hidden=task.dataset.nacTask!==selected;
  for(const link of nav.querySelectorAll('a')){
   if(link.hash==='#'+selected)link.setAttribute('aria-current','page');
   else link.removeAttribute('aria-current');
  }
 }
 nav.addEventListener('click',event=>{
  const link=event.target.closest('a');
  if(!link)return;
  event.preventDefault();
  if(location.hash!==link.hash)history.pushState(null,'',link.hash);
  activate();
  window.scrollTo({top:0,behavior:'instant'});
 });
 window.addEventListener('hashchange',activate);
 window.addEventListener('popstate',activate);
 activate();
})();
</script>"""
    return page("NAC identities", body, workspace.nav(name), extra_css=".nac-task-nav{gap:2px 12px}.nac-task-nav a{min-height:32px;display:inline-flex;align-items:center}[data-nac-task][hidden]{display:none!important}")


def registration_detail(row):
    return ('<h3>Static tag evidence</h3>' + table(("Registration value", "Resolution", "Candidate tag IDs"), [
        tr(e(ref["value"]), badge(pretty(ref["status"])), list_items(ref["candidates"])) for ref in row["references"]])
        + '<h3>Captured registration record</h3>' + property_table(row["record"]))
