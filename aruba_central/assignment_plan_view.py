"""Private, review-only Library assignment planning in the existing workspace."""
from collections import Counter, defaultdict
from .assignment_plan import assignment_plan_preview
from .consolidation import placement_index
from .workspace_ui import e, page, intro, metrics, review_table, tr, pretty, module_label, persona_label, choice_list
from .workspace_views import load, select, url


def assignment_plan_view(workspace, query):
    loaded, empty = load(workspace, query, "Library assignments", "assignments", presets=False)
    if empty:
        return empty
    root, name, bundle, picker = loaded
    body = intro("Bulk assignment planning", "Select an existing Library profile and one or more destination scopes. Review observed recipients and placement overlaps.", picker)
    body += f'<p><a href="{url(root, "assignments", snapshot=name)}">Return to observed assignments</a></p>'
    personas = sorted(bundle["results"])
    if not personas:
        return page("Bulk assignment planning", body, workspace.nav(name), context_title="Bulk assignment planning")
    persona = query.get("persona") or personas[0]
    if persona not in personas:
        raise ValueError("Unknown device function")
    library = (bundle.get("library") or {}).get("modules", {})
    modules = {m: v["profiles"] for m, v in library.items() if v.get("status") == "list_parsed"
               and isinstance(v.get("profiles"), dict) and v["profiles"]}
    module, identity = query.get("module", ""), query.get("identity", "")
    if module and module not in modules:
        raise ValueError("Unknown or unqualified Library collection")
    entry = bundle["results"][persona]
    _, scopes, names, recipient_sets = placement_index(entry["scopes"])
    targets = [sid.strip() for sid in query.get("scope_ids", "").split(",")] if query.get("scope_ids") else []
    allowed = {sid for sid, s in scopes.items() if s["kind"] in ("global", "collection", "site", "group", "device")}
    if any(sid not in allowed for sid in targets) or len(targets) > 100 or len(set(targets)) != len(targets):
        raise ValueError("Unknown, duplicate or excessive assignment destinations")
    common = {"snapshot": name, "mode": "plan", "persona": persona, "module": module, "identity": identity}
    if not (module and identity and targets) or query.get("edit") == "1":
        controls = (f'<form class="single-placement-form" data-placement-form style="display:grid;grid-template-columns:minmax(0,1fr);align-items:stretch" method="get" action="{e(root + "assignments")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="plan">'
                    '<div class="filter-bar">' + select("persona", [(p, persona_label(p)) for p in personas], persona, "Device function")
                    + select("module", [("", "Select Library collection")] + [(m, module_label(m)) for m in sorted(modules)], module, "Library collection")
                    + f'<label>Exact Library identity<input name="identity" value="{e(identity)}" maxlength="512" list="assignment-plan-identities"></label>'
                    + '<datalist id="assignment-plan-identities">' + "".join(f'<option value="{e(i)}"></option>' for i in sorted(modules.get(module, {}))) + '</datalist>'
                    + '</div>'
                    + f'<details class="context-help"><summary>Exact destination IDs</summary><label>Selected scope IDs (comma separated)<input id="assignment-plan-targets" name="scope_ids" value="{e(",".join(targets))}" maxlength="4096"></label></details>')
        scope_groups = defaultdict(list)
        scope_name_counts = Counter((scopes[sid]["kind"], names[sid]) for sid in allowed)
        for sid in sorted(allowed, key=lambda sid: (scopes[sid]["kind"] == "device", scopes[sid]["kind"], names[sid].casefold(), sid)):
            known, unknown = recipient_sets[sid]
            display = names[sid]
            if scope_name_counts[(scopes[sid]["kind"], display)] > 1:
                display += " (" + sid + ")"
            scope_groups[pretty(scopes[sid]["kind"])].append((sid, "Select "+names[sid]+" ("+sid+")", display,
                f"{len(known)} known · {len(unknown)} unknown", sid in targets))
        editor = '<h2>Proposed destinations</h2>'
        body += '<section class="placement-selection">' + editor + controls + '<div style="width:min(100%,660px)">' + choice_list(
            list(scope_groups.items()), label="Proposed destinations", attribute="data-assignment-target", placeholder="Find a scope") + '</div>'
        body += '<div class="toolbar"><button id="single-placement-review" type="submit">Preview selected scopes</button><span id="single-placement-count" class="muted" aria-live="polite"></span> <a class="button" href="' + url(root, "assignments", **common) + '">Clear destinations</a></div><p data-placement-feedback class="placement-feedback" role="status" hidden></p></form>'
        body += """<script>
    (function(){
    const field=document.getElementById('assignment-plan-targets');
    const boxes=Array.from(document.querySelectorAll('[data-assignment-target]'));
    const form=field.form;
    const originalPersona=form.elements.namedItem('persona').value;
    const originalModule=form.elements.namedItem('module').value;
    const identities=document.getElementById('assignment-plan-identities');
    const originalIdentities=Array.from(identities.children);
    const valid=new Set(boxes.map(b=>b.dataset.assignmentTarget));
    function read(){const keys=field.value.split(',').map(x=>x.trim()).filter(Boolean),set=new Set(keys);
     return keys.length===set.size&&keys.length<=100&&keys.every(key=>valid.has(key))?set:null;}
    function sync(){const ids=read(),stale=form.elements.namedItem('persona').value!==originalPersona;
     boxes.forEach(b=>{b.checked=!!ids?.has(b.dataset.assignmentTarget);b.disabled=stale||(!!ids&&ids.size>=100&&!b.checked);});
     document.getElementById('single-placement-count').textContent=ids?ids.size+' selected':'Invalid selection';
     const review=document.getElementById('single-placement-review');
     const module=form.elements.namedItem('module').value;
     const changedModule=module!==originalModule;
     review.textContent=stale?'Load destinations':changedModule?'Load profiles':'Preview selected scopes';
     review.disabled=!ids||(!stale&&!changedModule&&(!ids.size||!module||!form.elements.namedItem('identity').value.trim()));
     const status=form.querySelector('[data-placement-feedback]');
     status.textContent=!ids?'Invalid destination identifiers. Correct the exact selection or clear it.':stale?'Load destinations for the selected function.':changedModule?'Load profiles from the selected collection.':ids.size>=100?'Maximum 100 destinations selected. Deselect a destination to add another.':'';
     status.hidden=!status.textContent;
    }
    form.elements.namedItem('persona').addEventListener('change',()=>{
     field.value='';
     const stale=form.elements.namedItem('persona').value!==originalPersona;
     field.readOnly=stale;sync();
    });
    form.elements.namedItem('module').addEventListener('change',()=>{
     form.elements.namedItem('identity').value='';
     identities.replaceChildren(...(form.elements.namedItem('module').value===originalModule?originalIdentities:[]));
     sync();
    });
    boxes.forEach(b=>b.addEventListener('change',()=>{const ids=read()||new Set();if(b.checked){if(ids.size>=100){b.checked=false;return;}ids.add(b.dataset.assignmentTarget);}else ids.delete(b.dataset.assignmentTarget);field.value=Array.from(ids).join(',');sync();}));
    field.addEventListener('input',sync);form.elements.namedItem('identity').addEventListener('input',sync);sync();
    })();
    </script>"""
        body += '<p class="note">Review only. Scope applicability, complete membership, precedence, permissions and deployment are unverified.</p>' + '</section>'
        if query.get("export"):
            raise ValueError("Select a complete assignment review before exporting")
        return page("Bulk assignment planning", body, workspace.nav(name), context_title="Bulk assignment planning")
    result = assignment_plan_preview(bundle, persona, module, identity, targets)
    from .management_review_export import management_export
    selection = {"mode": "plan", "persona": persona, "module": module, "identity": identity, "scope_ids": ",".join(sorted(targets))}
    exported, export_content = management_export(workspace, root, name, bundle, picker, "assignments", selection, result, query,
        kind="library-assignment-review", title="Bulk assignment planning")
    if exported:
        return export_content
    body = intro("Assignment review", f"{module_label(module)} / {identity} · {len(targets)} selected scope" + ("s" if len(targets) != 1 else ""), picker)
    body += '<div data-placement-results data-no-section-index><div class="workspace-actions">'
    body += f'<a class="button primary" href="{url(root,"assignments",snapshot=name,**selection,edit="1")}">Change selection</a>' + export_content + '</div>'
    body += '<p class="note">Review only. Membership, precedence, applicability and deployment remain unverified.</p>'
    counts = Counter(row["status"] for row in result["recipients"])
    summary = [f'<strong>{len(result["recipients"])}</strong> observed recipients',
               f'<strong>{len(result["additional_observed_recipients"])}</strong> additional recipients']
    attention = [(len(result["unknown_members"]), "unknown membership"),
                 (counts["different_body"], "different effective settings"),
                 (sum(counts[k] for k in ("unqualified","individual_only","individual_evidence_conflict","ambiguous_collection")), "unqualified effective evidence"),
                 (sum(r["multiple_proposed_targets"] for r in result["recipients"]), "overlapping targets")]
    summary.extend(f'<strong>{value}</strong> {label}' for value, label in attention if value)
    body += '<div class="assignment-summary">' + " · ".join(summary) + '</div>'
    if result["conflicting_assignment_identities"]:
        body += '<section class="review-decision"><h2>Conflicting assignment records</h2><p>Multiple different bodies share the same exact assignment identity. Observed placement does not establish a qualified assignment; resolve the contradiction before further review.</p>'+review_table(
            ("Scope","Function","Module","Profile"),[
                tr(e(names.get(sid,sid)),e(persona_label(function)),e(module_label(resource)),e(profile))
                for sid,function,resource,profile in result["conflicting_assignment_identities"]])+'</section>'
    if result["library_individual_conflict"]:
        body += '<section class="review-decision"><strong>Library collection and individual profile evidence disagree.</strong> Review before planning a change.</section>'
    body += '<section><h2>Recipient review</h2><p>Review differences and overlapping placements. Matching settings do not prove assignment source.</p>' + review_table(
        ("Device", "Selected destinations", "Effective settings", "Existing assignment", "Existing placements", "Review"),
        [tr(e(row["name"]), e(", ".join(names[sid] for sid in row["targets"])), e(pretty(row["status"])),
            "Observed" if row["existing_same_profile_recipient"] else "Not observed",
            e(", ".join(names.get(p["scope"], p["scope"]) + " / " + p["identity"] for p in row["existing_placements"]) or "None observed")
            + ("<small>Other atomic profile observed</small>" if row["other_atomic_profile_observed"] else ""),
            (f'<a href="{url(root, "report", snapshot=name, persona=persona, module=module, scope=row["device"], identity=identity, view="all")}">Inspect device evidence</a>'
             if module in entry["modules"] else f'<a href="{url(root, "scopes", snapshot=name, mode="device", persona=persona, device=row["device"])}">Review device coverage</a>'))
         for row in sorted(result["recipients"], key=lambda row: (row["status"] == "matching_body", not row["multiple_proposed_targets"], row["name"].casefold()))], search=True) + '</section>'
    body += '<details class="assignment-support"><summary>Supporting evidence: placement, definitions and dependencies</summary><section><h2>Scope placement review</h2>' + review_table(("Destination", "Type", "Same assignment", "Known devices", "Unknown membership", "Evidence"), [
        tr(e(row["name"]), e(pretty(row["kind"])), "Observed" if row["assignment_observed"] else "Not observed",
           str(row["known_members"]), str(row["unknown_members"]),
           f'<a href="{url(root, "assignments", snapshot=name, persona=persona, module=module, identity=identity, scope=row["scope"])}">Observed assignments</a>')
        for row in result["targets"]], search=True) + '</section>'
    local_rows = []
    for target in result["targets"]:
        local_rows.append((target["scope"], target["name"], "Selected destination", target["local_definition_review"]))
    for recipient in result["recipients"]:
        if recipient["device"] not in {target["scope"] for target in result["targets"]}:
            local_rows.append((recipient["device"], recipient["name"], "Recipient device", recipient["local_definition_review"]))
    body += '<section><h2>Committed definition review</h2><details class="context-help"><summary>Local definitions and coexistence limits</summary><p>Matching local settings do not prove coexistence with a shared assignment. Other identities in an atomic module require replacement review.</p></details>'
    local_counts = Counter(obs["state"] for _, _, _, review in local_rows for obs in review["observations"])
    body += metrics([("Different local bodies", local_counts["different_local_body"], "Same identity, different captured settings"),
                     ("Other atomic identities", local_counts["other_atomic_identity_observed"], "Potential replacement requires review"),
                     ("Matching local bodies", local_counts["matching_local_body"], "Coexistence unverified"),
                     ("Unqualified or disputed", sum(local_counts[k] for k in ("unqualified", "individual_only", "individual_evidence_conflict", "ambiguous_collection")), "Do not treat as absence")])
    body += review_table(("Scope", "Context", "Identity", "Committed evidence", "Read qualification", "Review"), [
        tr(e(label), e(kind), e(obs["identity"]), e(pretty(obs["state"])),
           e(pretty(review["collection_status"])) + "<small>" + ("Count confirmed" if review["count_confirmed"] else "Count unverified") + "</small>",
           (f'<a href="{url(root, "report", snapshot=name, persona=persona, module=module, scope=sid, identity=obs["identity"], view="all")}">Open scope evidence</a>'
            if module in entry["modules"] else "Module capture unavailable"))
        for sid, label, kind, review in local_rows for obs in review["observations"]], search=True) + '</section>'
    dependencies = result["dependencies"]
    dep_counts = Counter(row["status"] for row in dependencies["rows"])
    from .vlan_membership import target_label
    body += '<section><h2>Destination dependency evidence</h2><details class="context-help"><summary>Reference interpretation and traversal limits</summary><p>References are evaluated separately against each known destination device. Named VLAN mappings can differ. Matching settings do not prove usable configuration. Traversal follows qualified captured downstream bodies, which can differ from Library settings; unqualified targets, sets and repeated nodes stop traversal. This is not a prospective configuration or completeness claim.</p></details>'
    body += metrics([("Observed reference candidates", len(dependencies["rows"]), "Device / field observations"),
                     ("Target observed", dep_counts["observed"], "Current collection identity"),
                     ("Unresolved or not observed", dep_counts["unresolved"] + dep_counts["not_observed"] + dep_counts["individual_only"], "Includes incomplete collection evidence"),
                     ("Evidence conflicts", dep_counts["evidence_conflict"], "Library or recipient collection disagrees with individual read")])
    if dependencies["truncated_devices"]:
        body += '<p class="note">Traversal limit reached for ' + str(len(dependencies["truncated_devices"])) + ' devices. Review these devices separately; additional dependencies may exist.</p>'
    body += review_table(("Device", "Reference chain", "Source field", "Target module", "Target", "Evidence", "Library comparison", "Reference semantics", "Review"), [
        tr(e(row["name"]), e(" → ".join(module_label(m) + " / " + i for m, i in row["chain"])) + "<small>" + e(pretty(row["source_context"])) + " · " + e(pretty(row["traversal"])) + "</small>", e(" / ".join(map(str, row["path"]))), e(module_label(row["target_module"])), e(target_label(row)),
           e(pretty(row["status"])) + "<small>" + e(pretty(row["target_evidence"])) + "</small>",
           e(pretty(row["library_comparison"])), e(pretty(row["semantics"])),
           (f'<a href="{url(root, "report", snapshot=name, persona=persona, module=row["target_module"], scope=row["device"], identity=row["target"], view="all")}">Open target</a>'
            if row["target"] is not None and row["target_module"] in entry["modules"] else
            f'<a href="{url(root, "scopes", snapshot=name, mode="device", persona=persona, device=row["device"])}">Review device coverage</a>'))
        for row in sorted(dependencies["rows"], key=lambda r: (r["status"] == "observed", r["name"], r["target_module"], target_label(r)))], search=True) + '</section>'
    if result["unknown_members"]:
        body += '<section><h2>Unresolved destination membership</h2>' + review_table(("Device", "Evidence"), [
            tr(e(names[sid]), f'<a href="{url(root, "scopes", snapshot=name, mode="device", persona=persona, device=sid)}">Review device</a>')
            for sid in result["unknown_members"]], search=True) + '</section>'
    body += '<section><h2>Capture limitations</h2><p>Unresolved relevant existing assignment scopes: ' + str(len(result["unresolved_existing_placements"])) + '. Invalid assignment records in capture: ' + str(result["invalid_assignment_records"]) + '. Existing same-profile assignments with unknown device membership: ' + str(len(result["existing_same_profile_unknown"])) + ' distinct devices. These observations do not establish assignment completeness.</p><p>No operations generated. Review supported scope and module semantics, exact membership, current assignments and deployment before any change.</p></section>'
    return page("Bulk assignment planning", body+"</details></div>", workspace.nav(name), context_title="Assignment review")
