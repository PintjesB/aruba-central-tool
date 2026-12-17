"""Customer assessment with linked review queues and private JSON report."""
from .workspace_ui import e, page, intro, metrics, table, tr, module_label, persona_label, badge, pretty
from .workspace_views import load, url
from .history_view import private_export


def assessment_view(workspace, query):
    if query.get("mode") == "profile-template":
        from .profile_template_view import profile_template_view
        return profile_template_view(workspace,query)
    if query.get("mode") == "consistency":
        from .family_consistency_view import consistency_view
        return consistency_view(workspace,query)
    if query.get("mode") == "projects":
        from .engineering_projects_view import projects_view
        return projects_view(workspace,query)
    if query.get("mode") == "audit-collections":
        from .audit_rule_collection_view import collection_view
        return collection_view(workspace,query)
    if query.get("mode") == "combined-optimizer":
        from .combined_optimizer_view import combined_optimizer_view
        return combined_optimizer_view(workspace,query)
    if query.get("mode") == "optimizer":
        from .placement_optimizer_view import optimizer_view
        return optimizer_view(workspace,query)
    if query.get("mode") == "audit-rules":
        from .config_audit_rules_view import audit_rules_view
        return audit_rules_view(workspace,query)
    if query.get("mode") == "identities":
        from .identity_review_view import identity_view
        return identity_view(workspace,query)
    if query.get("mode") == "keyed":
        from .keyed_evidence_view import keyed_view
        return keyed_view(workspace, query)
    if query.get("mode") == "history":
        from .optimization_history import history_view
        return history_view(workspace, query)
    if query.get("mode") == "architecture":
        from .architecture_report_view import architecture_report_view
        return architecture_report_view(workspace,query)
    if query.get("mode") == "customer-report":
        from .customer_assessment import report_view
        return report_view(workspace, query)
    if query.get("mode") == "health":
        from .configuration_health import health_view
        return health_view(workspace, query)
    loaded, empty = load(workspace, query, "Configuration assessment", "assessment", presets=False)
    if empty:
        return empty
    root, name, bundle, picker = loaded
    from .optimization_worklist import reduction_scenario, preview_blocker_reasons, BLOCKER_GUIDANCE, promotion_destination_guidance
    report = workspace.assessment_snapshot(bundle)
    coverage = report["coverage"]
    engineering, consolidation, assignments, variants = (report[k] for k in ("engineering", "consolidation", "assignments", "variants"))
    rules, sequences = report["policy_rules"], report["policy_sequences"]
    expected = coverage.get("expected", 0)
    parsed = coverage.get("parsed", 0)
    confirmed = coverage.get("count_confirmed", 0)
    body = '<script>document.documentElement.classList.add("assessment-first-page");</script>' + intro("Configuration assessment", "", picker)
    related_tools = '<details class="assessment-tools"><summary>Related assessment tools</summary><nav class="assessment-nav" aria-label="Assessment views">' + " ".join(
        f'<a class="button" href="{url(root, "assessment", snapshot=name, mode=mode)}">{e(label)}</a>'
        for mode, label in (("profile-template","Profile field templates"), ("consistency","Configuration consistency"), ("health", "Scope health"), ("keyed", "Individual API evidence"),
                            ("history", "Workload history"), ("customer-report", "Customer report"),
                            ("optimizer", "Placement optimizer"), ("combined-optimizer", "Combined scenario"), ("audit-rules", "Custom audit"), ("audit-collections", "Audit collections"), ("projects", "Engineering projects"), ("architecture", "Architecture documentation"))) + '</nav></details>'
    def linked(label, value, next_step, route, **params):
        return tr(f'<strong>{e(label)}</strong>', str(value), e(next_step),
                  f'<a href="{url(root, route, snapshot=name, **params)}">Open worklist</a>')
    evidence = [
        linked("Individual profile discrepancies", "Review", "Inspect unresolved schemas and exact field differences", "assessment", mode="keyed"),
        linked("Similar exact profile identities", report["identity_collisions"]["groups"], "Inspect case or whitespace collisions without merging names", "assessment", mode="identities"),
        linked("Unparsed scope views", expected-parsed, "Collect or interpret configuration evidence", "coverage"),
        linked("Ambiguous collection views",coverage.get("ambiguous_views",0),"Resolve duplicate scope or collection identities; included in unparsed views","coverage"),
        linked("Individual-only identity mismatches",report["identity_collisions"].get("individual_only_groups",0),"Inspect returned names without assuming collection aliases","assessment",mode="identities",state="individual_only"),
        linked("Parsed views without confirmed count", parsed-confirmed, "Verify missing collection counts", "coverage"),
        linked("Unresolved dependency records", engineering["unresolved_references"], "Compact VLAN sets count once; individual membership evidence is retained", "advanced", workflow="references"),
        linked("Conditional NAC enforcement observations", engineering["conditional_nac_observations"], "Review potential role and VLAN consumers separately from device references", "nac"),
        linked("Contradictory dependency observations", engineering["conflicting_reference_observations"], "Review differences without assuming conflicting responses are equivalent", "advanced", workflow="references", ref_state="conflicting_observation"),
        linked("Contradictory policy bodies", rules["individual_conflict_groups"], "Inspect contradictory individual and collection evidence", "advanced", workflow="rules"),
        linked("Assignments with unresolved scope", assignments["unknown_scopes"], "Verify membership and scope identity", "assignments", state="scope_unresolved"),
        linked("Policy groups with unsupported rule evidence", rules["groups_with_unsupported_rules"], "Qualify rule schemas and predicates", "advanced", workflow="rules"),
        linked("Unqualified policy sequences", sequences["unqualified_order"], "Verify policy group structure and order", "advanced", workflow="rules"),
        linked("Unqualified sequence targets", sequences["unqualified_targets"], "Verify policy visibility in the captured scope", "advanced", workflow="rules"),
        linked("Conditional security policy previews", rules.get("conditional_preview_groups",0), "Review captured rule structure without assigning a missing policy type", "advanced", workflow="rules"),
        linked("Distinct Library-only candidate bodies", sequences.get("library_preview_distinct_candidate_bodies",0), "Separate repeated definition comparisons from effective findings", "advanced", workflow="rules")]
    if engineering.get("reference_distinct_named_targets_without_positive_context", 0):
        evidence.append(linked("Distinct unresolved named targets without positive alternative evidence",
            engineering["reference_distinct_named_targets_without_positive_context"],
            str(engineering["reference_named_observations_without_positive_context"]) + " configuration reference observations; inspect exact targets",
            "advanced", workflow="references", ref_state="unresolved", ref_context="no_positive_context", ref_target_kind="scalar"))
    evidence_breakdown = [
        linked("Unresolved member-equivalent observations", engineering.get("unresolved_member_equivalents",engineering["unresolved_references"]), "Expanded equivalent count; not unique defects or graph records", "advanced", workflow="references"),
        linked("Compact VLAN membership records", engineering.get("compact_membership_fields",0), "Exact membership intervals, separate from unknown identities", "advanced", workflow="references"),
        linked("Incomplete target collection", engineering["reference_target_collection_incomplete"], "Verify the target collection count or retrieve complete evidence", "advanced", workflow="references", ref_evidence="target_collection_incomplete"),
        linked("Unavailable or unqualified target view", engineering["reference_target_view_unqualified"], "Inspect missing or unsupported target collection views", "advanced", workflow="references", ref_evidence="target_view_unqualified"),
        linked("Count-confirmed target absence", engineering["reference_target_count_confirmed_absence"], "Raw target observations, not a count of missing required definitions", "advanced", workflow="references", ref_evidence="count_confirmed_absence"),
        linked("Direct or unclassified absent targets", engineering.get("reference_absence_direct_or_unclassified",0), "Review exact reference against the captured target scope", "advanced", workflow="references", ref_evidence="count_confirmed_absence", ref_semantics="direct_or_unclassified"),
        linked("Absent allowed VLAN members", engineering.get("reference_absence_vlan_allowed_member",0), "Permitted membership does not require every ID to exist", "advanced", workflow="references", ref_evidence="count_confirmed_absence", ref_semantics="vlan_allowed_member"),
        linked("Absent VLAN selection pool members", engineering.get("reference_absence_vlan_selection_member",0), "Review pool configuration and actual applicability", "advanced", workflow="references", ref_evidence="count_confirmed_absence", ref_semantics="vlan_selection_member"),
        linked("Absent STP membership observations", engineering.get("reference_absence_vlan_stp_member",0), "Review STP configuration rather than treating every member as a missing VLAN", "advanced", workflow="references", ref_evidence="count_confirmed_absence", ref_semantics="vlan_stp_member"),
        linked("Distinct configured set fields with absent members", engineering.get("reference_absent_set_source_fields",0), "Count source fields separately from expanded member observations", "advanced", workflow="references", ref_evidence="count_confirmed_absence"),
        linked("Contradictory scope evidence", engineering["precedence_conflicts"], "Review the exact contradictory source chain", "advanced", workflow="shadow"),
        linked("Contradictory saved/effective port evidence", engineering["port_conversion_conflicts"], "Resolve contradictions before preparing a conversion", "advanced", workflow="ports"),
        linked("Contradictory Library candidate observations", engineering["port_library_conflicts"], "Reconcile Library definitions before selecting a target", "advanced", workflow="ports"),
        linked("Contradictory port profile visibility observations", engineering["port_visibility_conflicts"], "Verify matching profile visibility on affected devices", "advanced", workflow="ports"),
        linked("Assignment function not collected", assignments["function_not_collected"], "Check the assigned device function", "assignments", state="function_not_collected"),
        linked("Assignment scope observed in another function", assignments["scope_observed_other_function"], "Inspect other-function scope evidence without inferring recipients", "assignments", state="scope_observed_other_function"),
        linked("Assignment scope not observed", assignments["scope_not_observed"], "Establish the assigned scope identity", "assignments", state="scope_not_observed")]
    count_discrepancies=(
        ("server_count_consistent_omission","Count-consistent server-group omission","Other fields and ordered server list match; raw response difference remains blocking"),
        ("server_count_list_unavailable","Server-group count without server list","Confirm server membership independently; an absent list is not empty"),
        ("server_count_mismatch","Server-group count mismatch","Review the count against the observed list"))
    for kind,label,hint in count_discrepancies:
        count=engineering.get("reference_conflict_"+kind,0)
        if count:
            evidence_breakdown.append(linked(label,count,hint,"advanced",workflow="references",ref_state="conflicting_observation",ref_conflict_kind=kind))
    from .keyed_evidence_view import SERVER_COUNT_CATEGORIES
    individual_count_rows = [
        linked(label, report.get("server_group_individual_evidence", {}).get(kind, 0),
               "Inspect exact collection and individual response difference",
               "assessment", mode="keyed", module="server-groups", category=kind)
        for kind, label in SERVER_COUNT_CATEGORIES.items()]
    opportunities = [
        linked("Matching override candidates", report["actions"].get("remove_override", 0), "Verify nearest inherited definition", "advisor", finding="remove_override"),
        linked("Repeated local profile groups", report["actions"].get("promote_local", 0), "Review intended placement", "advisor", finding="promote_local"),
        linked("Matching Library groups", report["actions"].get("reuse_library", 0), "Verify assignment and local removal", "advisor", finding="reuse_library"),
        linked("Duplicate Library groups", engineering["duplicate_groups"], "Choose retained profile by observed usage", "advanced", workflow="duplicates"),
        linked("Repeated port groups", engineering["repeated_port_groups"], "Compare saved and effective port settings", "advanced", workflow="ports"),
        linked("Divergent policy variants", variants["groups"], "Compare settings and intentional exceptions", "advanced", workflow="variants"),
        linked("Overlapping assignment observations", assignments["overlaps"], "Review effective source and overlap", "assignments", state="overlap"),
        linked("Policy bodies with rule observations", rules["groups_with_findings"], "Review duplicate and broader earlier matches", "advanced", workflow="rules"),
        linked("Cross-policy match candidates", sequences["cross_policy_candidates"], "Review ordered policy groups and role applicability", "advanced", workflow="rules")]
    categories = {"remove_override": "Redundant override review", "promote_local": "Repeated local profiles",
                  "reuse_library": "Reuse Library profile", "duplicates": "Duplicate Library names",
                  "ports": "Repeated port settings"}
    worklist = workspace.optimization_worklist(bundle)
    findings_by_id = {f['id']:f for f in workspace.consolidation_snapshot(bundle)}
    category = query.get("category", "")
    if category and category not in categories:
        raise ValueError("Unknown optimization category")
    from .workspace_views import select
    from .workspace_ui import inspect
    from .review_dispositions import STATES, snapshot_binding, finding_key, read_dispositions
    from .assessment_overview import review_overview, overview_panel, prioritized_reviews
    binding = snapshot_binding(workspace, name, bundle)
    state_filter = query.get("state", "")
    if state_filter and state_filter not in STATES:
        raise ValueError("Unknown review state")
    return_fields = (f'<input type="hidden" name="return_category" value="{e(category)}">'
                     f'<input type="hidden" name="return_state" value="{e(state_filter)}">')
    records = [(row, finding_key(binding, row)) for row in worklist]
    dispositions = read_dispositions(workspace.directory, (key for _, key in records))
    records = [(row, key, dispositions[key]) for row, key in records]
    overview = review_overview(records)
    records = prioritized_reviews(records)
    def review_row(row, key, disposition):
        reduction = reduction_scenario(row)
        unit = reduction["unit"].removesuffix("s") if reduction["count"] == 1 else reduction["unit"]
        reduction_label = f'{reduction["count"]} {unit}' if reduction["count"] is not None else "Not estimated"
        reduction_cell = f'<span title="{e(reduction["reason"])}">{e(reduction_label)}</span>'
        if state_filter and disposition["state"] != state_filter:
            return None
        finding_label = f'<strong>{e(row["profile"])}</strong> · {e(categories[row["category"]])}'
        context = e(module_label(row["module"])) + " / " + e(persona_label(row["persona"]))
        workload = f'<strong>{row["instances"]}</strong> {e(row["unit"])}'
        impact = f'<strong>{row["known"]}</strong> observed' + (f' / {row["unknown"]} unknown' if row["unknown"] else " / unknown not assessed" if row["unknown"] is None else "")
        next_step = e(row["next_step"])
        finding = findings_by_id.get(row["params"].get("group"),{})
        guidance = ""
        if row["next_step"] == "Evidence blocks preview":
            reasons = preview_blocker_reasons(finding) or ["other_evidence"]
            short_reasons = {
                "protected_routing": "Protected SVI",
                "contradictory_reads": "Conflicting reads",
                "destination_conflict": "Destination conflict",
                "different_fallback": "Different inherited settings",
                "unqualified_fallback": "Inheritance unverified",
                "other_evidence": "Evidence required",
            }
            next_step = '<strong title="Preview blocked">Blocked:</strong> ' + e("; ".join(short_reasons[reason] for reason in reasons))
            guidance = '<section><h3>Preview blocked</h3><ul>' + "".join(
                '<li>'+e(BLOCKER_GUIDANCE[reason])+'</li>' for reason in reasons) + '</ul>'
            if "protected_routing" in reasons:
                guidance += f'<p><a href="{url(root,"scopes",snapshot=name,persona=row["persona"],mode="routing")}">Open routing workbench</a></p>'
            if "contradictory_reads" in reasons:
                guidance += f'<p><a href="{url(root,"assessment",snapshot=name,mode="keyed",persona=row["persona"],module=row["module"])}">Review individual evidence</a></p>'
            guidance += '</section>'
        destination = promotion_destination_guidance(finding)
        if destination:
            labels = []
            if destination["library_blocked"]:
                labels.append("Library excluded")
            if destination["blocked_scopes"]:
                labels.append(str(destination["blocked_scopes"])+" scoped destinations excluded")
            labels.append(str(destination["remaining_scope_options"])+" remaining scoped options")
            next_step += ' · ' + e("; ".join(labels))
            reasons = [label for key,label in (("contradictory_reads","Conflicting individual reads"),
                       ("different_definitions","Different committed definitions"),
                       ("ambiguous_collections","Ambiguous collections")) if destination[key]]
            guidance += '<section><h3>Destination eligibility</h3><p>'+e("; ".join(labels+reasons))+'</p></section>'
        loader = (f'<span data-single-review data-key="{e(key)}" data-state="{e(disposition["state"])}"'
                  f' data-note="{e(disposition["note"])}"></span>')
        review = inspect("Set status", guidance + loader, STATES[disposition["state"]])
        actions = f'<a href="{url(root, row["route"], snapshot=name, **row["params"])}" aria-label="Review finding">Review</a>'
        return tr(f'<input type="checkbox" data-bulk-key="{e(key)}" aria-label="Select {e(row["profile"])}">',
                  finding_label, context, workload, reduction_cell, impact, next_step, review, actions)
    body += f'<div id="optimization-worklist" data-no-section-index data-snapshot-binding="{e(binding)}">'
    count_help = '<details><summary>How to interpret the counts</summary><p>Within each review status, reviewable proposals precede blocked previews. Unknown impact is not zero. Conditional reduction counts exclude assignments and must not be summed across overlapping proposals. Hover over a reduction for its assumptions. Recipient counts represent source recipients for local copies, observed shared deployments for Library names, and captured devices for ports. No reduction is guaranteed.</p></details>'
    filters = (f'<form class="filter-bar assessment-filters" data-mobile-sort-slot method="get" action="{e(root + "assessment")}"><input type="hidden" name="snapshot" value="{e(name)}">'
             + select("category", [("", f'All categories ({overview["total"]})')] + [(key, f'{label} ({overview["categories"].get(key, {}).get("total", 0)})') for key, label in categories.items()], category, "Category")
             + select("state", [("", f'All review statuses ({overview["total"]})')] + [(key, f'{label} ({overview["states"].get(key, 0)})') for key, label in STATES.items()], state_filter, "Review status")
             + '<button type="submit">Filter</button></form>')
    review_rows = [review_row(row, key, disposition) for row, key, disposition in records if not category or row["category"] == category]
    selection_panel = ('<div id="bulk-review-controls" class="bulk-review-controls" hidden>'
                       '<div class="bulk-review-summary"><span id="bulk-selection" aria-live="polite"></span>'
                       '<button type="button" id="bulk-clear" class="quiet">Clear selection</button></div>'
                       f'<form id="assessment-ticket-form" method="post" action="{e(root + "operations")}">'
                       f'<input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}">'
                       f'<input type="hidden" name="binding" value="{e(binding)}"><input type="hidden" name="mode" value="ticket">'
                       '<input type="hidden" name="action" value="choose">'
                       '<span id="assessment-ticket-findings" hidden></span>'
                       '<button type="submit" class="quiet" id="assessment-ticket" title="Build from up to 30 findings">Build change ticket</button></form>'
                       '<details id="bulk-review-details"><summary>Review selected findings</summary>'
                       f'<form id="bulk-review-form" method="post" action="{e(root + "bulk-review-disposition")}">'
                       f'<input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}">'
                       '<input type="hidden" name="keys" value="[]">'
                       + return_fields
                       + select("state", list(STATES.items()), "reviewed", "New review status").replace('id="state"', 'id="bulk-state"')
                       + '<label>Notes<select name="replace_notes"><option value="no">Preserve existing notes</option><option value="yes">Replace with shared note</option></select></label>'
                       '<label>Shared note<input name="note" maxlength="500"></label>'
                       '<label><input type="checkbox" name="confirmed" value="yes" required>Confirm local status update only</label>'
                       '<button type="submit" id="bulk-review-submit" disabled>Update selected findings</button></form>'
                       '<p class="note" id="bulk-review-help">Maximum 200 findings per update. Selections persist across table pages and searches. Existing notes are preserved by default. Category and review-status filters remain active after saving; updated findings may leave the filtered list. No Central changes or approvals.</p></details></div>')
    # Share a single inert form template. Each inspector receives a new clone
    # and is still validated against the exact captured finding on submission.
    body += (f'<template id="single-review-form"><form method="post" action="{e(root + "review-disposition")}">'
             f'<input type="hidden" name="csrf" value="{e(workspace.csrf)}">'
             f'<input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="key">'
             + return_fields
             + '<label>Review status<select name="state">' + "".join(
                 f'<option value="{e(value)}">{e(label)}</option>' for value, label in STATES.items())
             + '</select></label><label>Review note<input name="note" maxlength="500"></label>'
             '<button type="submit">Save review status</button></form>'
             '<p class="note">Local review record only. It is not approval or change authorization. '
             'A changed snapshot requires review again.</p></template>')
    body += '<div id="bulk-review-table">' + table(("", "Finding", "Context", "Copies / records", "Conditional reduction", "Recipients", "Next step", "Review status", "Actions"),
                   [row for row in review_rows if row is not None], search=True, style="compact-review-table", force_search=True,
                   toolbar_prefix=filters, view_options=False, sticky_action=False, before_rows=selection_panel, mobile_sort=True, initially_paged=True, order_visible_page=True,
                   toolbar_actions='<button type="button" id="bulk-select-page">Select visible page</button>') + '</div>'
    body += '</div><script>' + BULK_REVIEW_JS + '</script>'
    body += '<details class="assessment-support"><summary>Supporting evidence and related tools</summary>'
    body += count_help + overview_panel(overview, categories, STATES)
    body += related_tools
    body += '<details><summary>Related optimization worklists</summary>' + table(("Review queue", "Observed count", "Next step", ""), opportunities) + '</details>'
    body += '<details class="assessment-diagnostics" id="assessment-evidence"><summary>Technical evidence and collection limitations</summary><p class="note">These observations support engineering review. Counts may overlap; incomplete data is not a defect.</p>'
    body += metrics([("Parsed scope views", f"{parsed}/{expected}", "Saved and effective reads"),
                     ("Count-confirmed views", f"{confirmed}/{expected}", "Captured collection evidence")])
    body += '<section><h2>Evidence to resolve</h2>' + table(("Review queue", "Observed count", "Next step", ""), evidence) + '</section>'
    body += '<section><h2>Evidence gap breakdown</h2><details class="context-help"><summary>Overlapping evidence counts, not unique defects</summary><p>Target evidence filters apply to the complete captured reference worklist.</p></details>' + table(("Evidence gap", "Observed count", "Next step", ""), evidence_breakdown) + "</section>"
    body += '<section><h2>Server-group individual API discrepancies</h2><p>Counts refer to individual GET observations, not dependency references. One observation may affect many references. All discrepancies remain blocking evidence.</p>'+table(("Evidence","Individual observations","Next step",""),individual_count_rows)+'</section>'
    service_rows=[
        ("Explicit TCP/UDP service definitions",rules.get("service_literal_service_observed",0),"Explicit port comparison or list"),
        ("Explicit IP protocol-only definitions",rules.get("service_protocol_only_observed",0),"No port or ALG semantics inferred"),
        ("Service definitions requiring interpretation",rules.get("service_service_schema_unqualified",0),"Omitted operators, ALG or other unsupported shapes"),
        ("Literal transport clauses",rules.get("transport_literal_clauses_observed",0),"Explicitly captured source/destination comparisons"),
        ("Unqualified transport port clauses",rules.get("transport_port_clause_unqualified",0),"Missing or unsupported operators")]
    body += '<section><h2>Policy definition evidence</h2><p>Service observations may repeat across captured locations. Transport rows are grouped policy body records. Neither count establishes effective rule matching.</p>'+table(("Evidence","Observations","Interpretation",""),[
        linked(label,count,hint,"advanced",workflow="rules",policy_filter=selector)
        for (label,count,hint),selector in zip(service_rows,(
            "service:literal_service_observed","service:protocol_only_observed","service:service_schema_unqualified",
            "transport:literal_clauses_observed","transport:port_clause_unqualified"))])+'</section>'
    from .policy_network_group_review import NETWORK_GROUP_STATES
    body += '<section><h2>Network group evidence</h2><p>Captured policy reference occurrences, not unique defects or verified address sets.</p>'+table(("Evidence","Observations","Next step",""),[
        linked(pretty(state),rules.get("network_group_"+state,0),"Inspect exact group definitions and exclusion chain","advanced",workflow="rules",policy_filter="network_group:"+state)
        for state in NETWORK_GROUP_STATES])+'</section>'
    from .policy_clause_evidence import CLAUSE_FILTERS, clause_review_counts
    if "policy_clause_gaps" in report:
        clause_counts = clause_review_counts(report["policy_clause_gaps"])
        body += '<section><h2>Vendor contract review</h2><p>Conditional single-port previews assume an omitted EQ operator, which is not verified. ALG configurations require separate interpretation. No packet predicate or migration is qualified.</p>'+table(("Evidence","Observations","Next step",""),[
            linked(label,clause_counts[selector],"Inspect captured fields and unverified interpretation","advanced",workflow="rules",policy_filter=selector)
            for selector,label in CLAUSE_FILTERS.items()])+'</section>'
    body += '</details>'
    body += '<section><h2>Assessment scope</h2><p>Counts describe independent worklists and may overlap. They must not be summed as unique defects, affected devices or safe removals. No health score is inferred from missing or partial evidence.</p>'
    body += '<p>' + e(str(consolidation["reviewable"])) + ' consolidation groups are selectable for preview; ' + e(str(engineering["ports_in_groups"])) + ' ports occur in repeated-setting groups.</p>'
    checkpoint = report["checkpoint"]
    if checkpoint.get("enabled"):
        reused = checkpoint.get("reused_pairs", 0) + sum(checkpoint.get("additional_observations_reused", {}).values())
        body += "<p>" + e(str(reused)) + " checkpoint observations reused (scope pairs and additional reads). " + ("Mixed-time evidence; not valid for remediation verification." if checkpoint.get("mixed_capture_times") else "No earlier observations reused.") + "</p>"
    body += f'<p><a class="button" href="{url(root, "assessment", snapshot=name, mode="customer-report")}">Open customer assessment report</a></p>'
    body += private_export("configuration-assessment", {"snapshot": name, "assessment": report}) + '</section></details>'
    from .assessment_overview import OVERVIEW_CSS
    return page("Configuration assessment", body, workspace.nav(name), extra_css=OVERVIEW_CSS)


BULK_REVIEW_JS = r"""
(() => {
 const singleReview=document.getElementById('single-review-form');
 const originalReviews=new WeakMap();
 document.addEventListener('workspace-inspector-loaded',()=>{
   const target=document.querySelector('#workspace-inspector-body [data-single-review]');
   if(!target)return;
   const content=singleReview.content.cloneNode(true);
   const review=content.querySelector('form'),fields=review.elements;
   fields.key.value=target.dataset.key;
   fields.state.value=target.dataset.state;
   fields.note.value=target.dataset.note;
   originalReviews.set(review,{state:fields.state.value,note:fields.note.value});
   target.replaceWith(content);
 });
 document.addEventListener('workspace-inspector-before-close',event=>{
   const review=[...event.target.querySelectorAll('form')].find(form=>originalReviews.has(form));
   if(!review)return;
   const original=originalReviews.get(review),fields=review.elements;
   if(fields.state.value===original.state&&fields.note.value===original.note)return;
   if(!window.confirm('Discard unsaved review changes?'))event.preventDefault();
 });
 const form = document.querySelector('#bulk-review-form');
 const boxes = Array.from(document.querySelectorAll('#bulk-review-table [data-bulk-key]'));
 const submit = document.querySelector('#bulk-review-submit');
 const count = document.querySelector('#bulk-selection');
 const confirmed = form.elements.confirmed;
 const panel = document.querySelector('#bulk-review-controls');
 const ticket = document.querySelector('#assessment-ticket');
 const ticketFindings = document.querySelector('#assessment-ticket-findings');
 const detail = document.querySelector('#bulk-review-details');
 const visible = box => !box.closest('tr').hidden;
 function update() {
   const selected = boxes.filter(box => box.checked);
   const hidden = selected.filter(box => !visible(box)).length;
   panel.hidden = selected.length === 0;
   if(panel.hidden)detail.open=false;
   document.querySelector('#bulk-select-page').hidden = !boxes.some(visible);
   count.textContent = selected.length + ' selected · ' + (selected.length-hidden) + ' on visible page' + (hidden ? ' (' + hidden + ' outside visible page)' : '') + (selected.length > 200 ? ' · maximum 200' : '');
   form.elements.keys.value = JSON.stringify(selected.map(box => box.dataset.bulkKey));
   submit.disabled = !selected.length || selected.length > 200 || !confirmed.checked;
   ticket.disabled = !selected.length || selected.length > 30;
   ticketFindings.replaceChildren(...selected.slice(0,30).map(box=>{
     const input=document.createElement('input');input.type='hidden';input.name='findings';input.value=box.dataset.bulkKey;
     return input;
   }));
 }
 for (const box of boxes) box.addEventListener('change', () => { confirmed.checked = false; update(); });
 document.querySelector('#bulk-select-page').addEventListener('click', () => {
   for (const box of boxes.filter(visible)) box.checked = true;
   confirmed.checked = false; update();
 });
 document.querySelector('#bulk-clear').addEventListener('click', () => {
   for (const box of boxes) box.checked = false;
   confirmed.checked = false; update();
   const selectPage=document.querySelector('#bulk-select-page');
   if(!selectPage.hidden)selectPage.focus();
   else document.querySelector('#bulk-review-table [data-table-search]')?.focus();
 });
 form.addEventListener('change', event => { if (event.target !== confirmed) confirmed.checked = false; update(); });
 new MutationObserver(records=>{if(records.some(record=>record.target.tagName==='TR'))update();}).observe(document.querySelector('#bulk-review-table'), {subtree:true, attributes:true, attributeFilter:['hidden']});
 update();
})();
"""
