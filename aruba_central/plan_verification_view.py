"""Local browser entry point and summary for an entire saved review plan."""
import json
from collections import Counter
from .workspace_ui import e, page, intro, metrics, table, tr, badge, pretty
from .workspace_views import url, select
from .history_view import private_export


def plan_form(workspace, root, snapshot):
    return (f'<section><h2>Verify an exported consolidation plan</h2>'
            '<p>Choose a standalone selection manifest, original preview or reconstructed plan. Only its selection manifest is sent to the local workspace. The original capture must still match exactly; no deployment or rollback is executed.</p>'
            f'<form method="post" id="verify-exported-plan" action="{e(root + "verify-plan")}">'
            f'<input type="hidden" name="snapshot" value="{e(snapshot)}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}">'
            '<input type="hidden" name="manifest"><div class="filter-bar">'
            '<label>Original private plan JSON<input id="verification-file" type="file" accept=".json,application/json" required></label>'
            '<label>Review purpose<select name="operation"><option value="verify">Verify observed outcome after manual changes</option><option value="revalidate">Revalidate captured plan before manual changes</option></select></label>'
            '<label><span><input type="checkbox" name="confirmed" value="yes" required> Both captures belong to the same tenant</span></label>'
            '<button type="submit">Verify entire plan</button></div><p id="verification-error" role="alert" hidden></p></form>'
            '<noscript><p>Use the offline plan_verification CLI if JavaScript is disabled.</p></noscript>'
            """<script>
(()=>{
const form=document.getElementById('verify-exported-plan');
const input=document.getElementById('verification-file');
const error=document.getElementById('verification-error');
const button=form.querySelector('button[type=submit]');
form.addEventListener('submit',async event=>{
 event.preventDefault();
 error.hidden=true;button.disabled=true;
 try{
  const file=input.files[0];
  if(!file||file.size>32*1024*1024)throw Error('Choose a private plan JSON no larger than 32 MB.');
  const data=JSON.parse(await file.text());
  const manifest=data&&data.kind==='consolidation_selection'?data:data&&data.selection_manifest;
  if(!manifest||manifest.kind!=='consolidation_selection')throw Error('The file has no original selection manifest.');
  form.elements.manifest.value=JSON.stringify(manifest);
  if(new URLSearchParams(new FormData(form)).toString().length>24576)throw Error('Selection exceeds the local form limit; use the offline CLI.');
  form.submit();
 }catch(exc){
  error.textContent='Unable to read the original selection manifest. Check the JSON file and size, or use the offline CLI.';
  error.hidden=false;button.disabled=false;
 }
});
})();
</script></section>""")


def continue_review(workspace, report, current, *, operation):
    """Reuse the independently reconstructed manifest; never reuse approval."""
    from .config_app import audit_files
    manifest=report["selection_manifest"]
    original=manifest["snapshot"]
    root="/"+workspace.token+"/"
    candidates=[(p.name,p.name) for p in audit_files(workspace.directory) if p.name!=original]
    if not candidates:
        return '<section><h2>Continue review</h2><p>No other saved capture available.</p></section>'
    payload=json.dumps(manifest,ensure_ascii=True,separators=(",",":"))
    # The existing POST handler independently validates size, manifest,
    # tenant continuity, snapshot binding and capture chronology.
    # Match the browser's form encoding, including percent-encoding overhead.
    from urllib.parse import urlencode
    def fits(name):
        fields={"csrf": workspace.csrf, "manifest": payload, "operation": operation,
                "snapshot": name, "confirmed": "yes"}
        encoded=urlencode(fields).replace("~", "%7E").replace("%2A", "*")
        return len(encoded)<=24576
    eligible=[(name,label) for name,label in candidates if fits(name)]
    if not eligible:
        return '<section><h2>Continue review</h2><p>Encoded selection exceeds the browser form limit. Use the offline CLI.</p></section>'
    limited=len(eligible)!=len(candidates)
    candidates=eligible
    if current not in {name for name,_ in candidates}:
        current=candidates[0][0]
    label="Verify observed outcome" if operation=="verify" else "Revalidate captured plan"
    return ('<section><h2>Continue the same review</h2><p>Original capture: '+e(original)+'</p>'
            +f'<form method="post" class="filter-bar" action="{e(root+"verify-plan")}" data-plan-continuation>'
            +f'<input type="hidden" name="csrf" value="{e(workspace.csrf)}">'
            +f'<input type="hidden" name="manifest" value="{e(payload)}">'
            +f'<input type="hidden" name="operation" value="{e(operation)}">'
            +select("snapshot",candidates,current,"Comparison capture")
            +'<label><span><input type="checkbox" name="confirmed" value="yes" required> Confirm same tenant</span></label>'
            +f'<button type="submit">{e(label)}</button></form>'
            +'<small>Choose a strictly newer capture than the original. Evidence is reconstructed again; no file re-upload or change authorization.</small>'
            +('<p class="note">Some capture choices exceed the encoded form limit. Use the offline CLI for those captures.</p>' if limited else '')+'</section>')


def prerequisite_change_detail(diff):
    """Compact evidence summary, with full before/after observations in export."""
    def target(row):
        ranges=row.get("before",[]) or row.get("after",[])
        ranges=ranges[0].get("target_member_ranges") if ranges else None
        value=row.get("target")
        if ranges:
            value=", ".join(str(a) if a==b else str(a)+"–"+str(b) for a,b in ranges)
        return e(row["target_module"]+" / "+str(value if value is not None else "Unqualified"))+'<small>'+e(" / ".join(map(str,row["path"])))+'</small>'
    def context(value):
        if value is None:
            return "Not in review"
        return e(", ".join(pretty(role) for role in value["roles"]))+'<small>'+("Membership observed" if value["membership_known"] else "Membership unverified")+'</small>'
    detail='<p>'+str(diff["total"])+' changed reference observations; '+str(diff.get("context_total",0))+' changed context observations.</p>'
    if diff["rows"]:
        detail+=table(("Context","Target / configured field","Before","After"),[
            tr(e(r["persona"]+" / "+(r["scope"] or "Library")),target(r),e(pretty(r["before_status"])),e(pretty(r["after_status"])))
            for r in diff["rows"]])
    if diff.get("context_changes"):
        detail+='<h4>Destination and recipient context changes</h4>'+table(("Context","Before","After"),[
            tr(e(r["persona"]+" / "+(r["scope"] or "Library")),context(r["before"]),context(r["after"]))
            for r in diff["context_changes"]])
    if diff.get("downstream_total"):
        detail+='<h4>Downstream prerequisite changes</h4><p>'+str(diff["downstream_total"])+' changed dependency observations.</p>'+table(("Context","Source profile","Target / configured field","Before","After"),[
            tr(e(r["persona"]+" / "+(r["scope"] or "Library")),e(r["source_module"]+" / "+r["source"]),target(r),e(pretty(r["before_status"])),e(pretty(r["after_status"])))
            for r in diff["downstream_changes"]])
    if diff["truncated"] or diff.get("context_truncated") or diff.get("downstream_truncated"):
        detail+='<p class="note">Review limit reached; see private evidence.</p>'
    return detail


def plan_result(workspace, report):
    root = "/" + workspace.token + "/"
    name = report["after_snapshot"]
    before = report["selection_manifest"]["snapshot"]
    body = intro("Remediation verification", "Entire exported plan: observed before/after evidence.", "")
    body += metrics([("Reviewed proposals", len(report["reports"]), "Original validated selection"),
                     ("Workflows", len(report["proposal_counts"]), "Distinct proposal actions"),
                     ("Deployment qualification", "Not established", "Capture comparison only")])
    body += '<section><h2>Plan verification results</h2><p>Each proposal is checked independently. Collateral changes can include other selected proposals; counts must not be summed as unique impact.</p>'
    listing = []
    for item in report["reports"]:
        detail = item["report"]
        action = item["action"]
        candidate = detail["candidate"]
        states = Counter(row["status"] for row in detail["rows"])
        source_states = Counter(row["status"] for row in detail.get("source_rows", []))
        summary = "<br>".join(e(pretty(key)) + ": " + str(n) for key,n in sorted(states.items())) or "No recipient observations"
        cleanup = "<br>".join(e(pretty(key)) + ": " + str(n) for key,n in sorted(source_states.items())) or "See recipient evidence"
        args = ["override", item["id"]] if action == "remove_override" else ["promotion", item["id"], detail["destination"]]
        href = url(root, "remediation", snapshot=name, previous=before, confirmed="yes", candidate=json.dumps(args))
        destination = ("Observed" if detail.get("destination_and_assignments_observed") else "Unverified") if action != "remove_override" else "Not applicable"
        listing.append(tr(e(pretty(action)), e(candidate["module"]), e(candidate["identity"]), e(candidate["persona"]),
                          summary, cleanup, e(destination), str(len(detail["collateral"]["records"])),
                          f'<a href="{href}">Reopen individual verification</a>'))
    body += table(("Action","Module","Profile","Function","Recipient outcomes","Source cleanup","Destination evidence","Collateral observations","Evidence"),listing,search=True)
    body += '<h3>Prerequisite evidence after manual changes</h3><p>Compare the original proposed profile’s prerequisites at the original destination and recipient contexts. This is not a claim about current membership, deployment or resultant policy.</p>'
    body += table(("Profile","Before reference observations","After reference observations","Changed observations","Review"),[
        tr(e(item["report"]["candidate"]["module"]+" / "+item["report"]["candidate"]["identity"]),
           str(len(item["prerequisite_review"]["before"]["references"])),
           str(len(item["prerequisite_review"]["after"]["references"])),
           str(item["prerequisite_review"]["changes"]["total"]),
           '<details><summary>Inspect changes</summary>'+prerequisite_change_detail(item["prerequisite_review"]["changes"])
           +'</details>') for item in report["reports"]],search=True)
    body += '</section><section><h2>Combined collateral review</h2><p>Each affected module is compared outside all exact profile/device pairs already covered by the selected proposals. These counts are not the sum of the individual collateral reports.</p>'
    body += table(("Module","Proposals","Device/function pairs","Count-confirmed unchanged","Unverified views","Unverified device identities","Other observations"),[
        tr(e(item["module"]),str(item["proposal_count"]),str(item["counts"].get("device_function_pairs",0)),
           str(item["counts"].get("unchanged_count_confirmed_pairs",0)),str(item["counts"].get("unverified_view_pairs",0)),
           str(item["counts"].get("unverified_device_pairs",0)),str(len(item["records"])))
        for item in report.get("combined_collateral",[])])
    body += '<p>Full combined collateral observations are in the private export.</p>'
    body += '<p class="note">Original and newer captures were bound during verification. Reopening a proposal recalculates evidence from the currently saved snapshots.</p>'
    body += private_export("private_plan_verification", report) + '</section>'
    body += continue_review(workspace,report,name,operation="revalidate")
    body += f'<p><a href="{url(root,"remediation",snapshot=name)}">Return to remediation verification</a></p>'
    return page("Remediation verification",body,workspace.nav(name))


def preflight_result(workspace, report):
    root = "/" + workspace.token + "/"
    name = report["current_snapshot"]
    body = intro("Remediation verification", "Captured-plan revalidation before manual changes.", "")
    body += metrics([("Selected proposals", len(report["rows"]), "Original review manifest"),
                     ("Exact observed evidence retained", sum(r["status"] == "observed_evidence_unchanged" for r in report["rows"]), "Not deployment qualification"),
                     ("Combined review evidence", "Unchanged" if report["observed_review_matches"] else "Review required", "No authorization to apply")])
    body += '<section><h2>Captured plan revalidation results</h2><p>Any changed, missing or contradictory captured evidence requires a new review. Matching evidence does not establish freshness at the live API, complete dependencies, permissions, rollback, or actual deployment behavior.</p>'
    original = report["selection_manifest"]["snapshot"]
    def reason_detail(row):
        content = "<br>".join(e(pretty(reason)) for reason in row["reasons"]) or "No observed differences"
        changes = row.get("profile_evidence_changes", [])
        prerequisites = row.get("prerequisite_evidence", {}).get("changes", [])
        transitive = row.get("transitive_prerequisite_evidence", {})
        assignment = row.get("assignment_evidence_changes")
        compatibility = row.get("destination_prerequisite_changes")
        if changes or prerequisites or transitive.get("changes") or transitive.get("removed_or_changed_edges") or transitive.get("added_or_changed_edges") or transitive.get("truncated") or assignment or compatibility:
            content += '<details class="evidence-disclosure"><summary>Changed evidence</summary>'
            if changes:
                content += '<p><strong>Profile observations</strong></p><ul>'
                for change in changes[:20]:
                    content += '<li>'+e(change["persona"]+" / "+(change["scope"] or "Library")+" / "+pretty(change["view"]))+'</li>'
                content += '</ul>'
                if len(changes)>20:
                    content += '<small>'+str(len(changes)-20)+' more profile observations in private export.</small>'
            if prerequisites:
                content += '<p><strong>Prerequisite targets</strong></p><ul>'
                for change in prerequisites[:20]:
                    href = url(root,"impact",snapshot=name,persona=change["persona"],module=change["module"],identity=change["identity"])
                    content += f'<li><a href="{href}">{e(change["module"]+" / "+change["identity"])}</a> · '+e(change["persona"])+'<small>'+str(len(change["observations"]))+' changed observations</small></li>'
                content += '</ul>'
                if len(prerequisites)>20:
                    content += '<small>'+str(len(prerequisites)-20)+' more prerequisite targets in private export.</small>'
            if transitive:
                content += '<p><strong>Transitive prerequisite graph</strong></p><p>'+str(transitive["before_edges"])+' / '+str(transitive["after_edges"])+' observed edges before / after; '+str(transitive["target_contexts_checked"])+' target contexts compared.</p>'
                content += '<p>'+str(len(transitive["removed_or_changed_edges"]))+' removed or changed edges; '+str(len(transitive["added_or_changed_edges"]))+' added or changed edges.</p>'
                if transitive["changes"]:
                    content += '<ul>'
                    for change in transitive["changes"][:20]:
                        href=url(root,"impact",snapshot=name,persona=change["persona"],module=change["module"],identity=change["identity"])
                        content += f'<li><a href="{href}">{e(change["module"]+" / "+change["identity"])}</a> · '+e(change["persona"])+'<small>'+str(len(change["observations"]))+' changed observations</small></li>'
                    content += '</ul>'
                if transitive["truncated"]:
                    content += '<p class="note">Graph traversal limit reached; additional prerequisite evidence requires review.</p>'
            if assignment:
                href=url(root,"assignments",snapshot=name,persona=row["persona"],module=row["module"],identity=row["identity"])
                content += '<p><strong>Library assignment evidence</strong></p><p>Changed sections: '+e(", ".join(pretty(key) for key in assignment["changed_sections"]))+f'. <a href="{href}">Review current assignments</a></p>'
            if compatibility:
                from .destination_review import destination_changes
                diff=destination_changes(compatibility["before"],compatibility["after"])
                content += '<p><strong>Destination prerequisite changes</strong></p>'+prerequisite_change_detail(diff)
            content += '<small>Full before/after evidence is retained in the private export.</small></details>'
        return content
    def investigation_links(row):
        before = url(root,"advisor",snapshot=original,finding=row["action"],group=row["id"])
        current = url(root,"impact",snapshot=name,persona=row["persona"],module=row["module"],identity=row["identity"])
        return f'<a href="{before}">Original proposal</a><small><a href="{current}">Current dependency evidence</a></small>'
    body += table(("Action","Module","Profile","Function","Outcome","Reasons","Investigate"),[
        tr(e(pretty(r["action"])),e(r["module"]),e(r["identity"]),e(r["persona"]),badge(pretty(r["status"])),
           reason_detail(r), investigation_links(r))
        for r in report["rows"]],search=True)
    if report["combined_reasons"]:
        body += '<h3>Combined review blockers</h3><p>' + e(", ".join(pretty(r) for r in report["combined_reasons"])) + '</p>'
    body += private_export("private_plan_preflight",report) + '</section>'
    selection=report.get("revalidated_selection")
    if selection is not None:
        body+='<section><h2>Reuse revalidated selection</h2><p>Save a new independent project bound to this newer capture. Existing captured evidence matched; this is not live approval or deployment authorization.</p>'
        body+=f'<form method="post" action="{e(root+"save-project")}"><input type="hidden" name="csrf" value="{e(workspace.csrf)}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="manifest" value="{e(json.dumps(selection,ensure_ascii=False))}"><label>Project name<input name="name" maxlength="100" required></label><label>Review notes<textarea name="note" maxlength="2000"></textarea></label><button>Save revalidated project</button></form></section>'
    body += continue_review(workspace,report,name,operation="verify")
    body += f'<p><a href="{url(root,"remediation",snapshot=name)}">Return to remediation verification</a></p>'
    return page("Remediation verification",body,workspace.nav(name))
