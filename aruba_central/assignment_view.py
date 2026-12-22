"""Bulk Library assignment review with recipient-level evidence."""
from collections import Counter, defaultdict
from .assignment_review import filter_assignment_review, ASSIGNMENT_FILTERS
from .workspace_ui import e, page, intro, metrics, badge, table, tr, inspect, raw, diff_table, pretty, module_label, persona_label, copy_button, finding_actions, remediation_text, inline_diff, data_notes, icon
from .workspace_views import load, select, url
from .history_view import private_export


def assignments_view(workspace, query):
    if query.get("mode") == "batch":
        from .assignment_batch_view import assignment_batch_view
        return assignment_batch_view(workspace, query)
    if query.get("mode") == "plan":
        from .assignment_plan_view import assignment_plan_view
        return assignment_plan_view(workspace, query)
    loaded, empty = load(workspace, query, "Library assignments", "assignments")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    library = bundle.get("library") or {}
    modules = set(library.get("modules", {}))
    modules.update(str(a["profile-type"]) for a in (library.get("assignments") or {}).get("rows", []) if isinstance(a, dict) and a.get("profile-type"))
    functions = set(bundle["results"])
    functions.update(str(a["device-function"]) for a in (library.get("assignments") or {}).get("rows", [])
                     if isinstance(a, dict) and type(a.get("device-function")) in (str, int) and str(a["device-function"]))
    module, persona, identity = (query.get(k, "") for k in ("module", "persona", "identity"))
    state = query.get("state", "all")
    scope = query.get("scope", "")
    result = filter_assignment_review(workspace.assignment_snapshot(bundle), module, persona, identity, state, scope=scope)
    rows = result["rows"]
    from .review_dispositions import snapshot_binding
    binding = snapshot_binding(workspace, name, bundle)
    if query.get("detail") or query.get("export") or query.get("evidence"):
        if query.get("binding") != binding:
            raise ValueError("Assignment evidence or snapshot changed; reopen the worklist")
        if query.get("export") == "1":
            body = intro("Export private assignment review", "Full filtered captured assignment evidence. Keep this data private.", picker)
            body += private_export("library-assignment-review", {"snapshot": name, "report": result})
            return page("Library assignments", body, workspace.nav(name))
        kind = query.get("detail") or query.get("evidence")
        if kind not in ("assignment", "overlap"):
            raise ValueError("Unknown assignment evidence type")
        try:
            index = int(query.get("index", ""))
        except (TypeError, ValueError):
            raise ValueError("Invalid assignment evidence selector") from None
        records = rows if kind == "assignment" else result["overlaps"]
        if not 0 <= index < len(records):
            raise ValueError("Unknown assignment evidence")
        row = records[index]
        content = assignment_detail(row) if kind == "assignment" else raw(row)
        if query.get("evidence"):
            return page("Assignment evidence", intro("Assignment evidence", row["identity"], picker) + content, workspace.nav(name))
        return '<template data-advisor-evidence><div class="inspector-title"><h2>' + e(row["identity"]) + '</h2></div>' + content + '</template>'
    common = {"snapshot": name, "module": module, "persona": persona, "identity": identity, "state": state, "scope": scope, "binding": binding}
    def control(kind, index):
        endpoint = url(root, "assignments", **common, detail=kind, index=index)
        href = url(root, "assignments", **common, evidence=kind, index=index)
        return (f'<button type="button" class="quiet inspect-trigger" data-inspect data-inspect-url="{endpoint}">Review</button>'
                f'<noscript><a href="{href}">Review</a></noscript>')
    body = intro("Library assignments", "Review assignments, recipients and overlapping scopes.", picker)
    planning = f'<p class="workspace-actions"><a class="button" href="{url(root, "assignments", snapshot=name, mode="plan")}">Plan bulk assignments</a> <a class="button" href="{url(root, "assignments", snapshot=name, mode="batch")}">Plan multiple Library profiles</a></p>'
    conflict_count = sum(bool(r.get("library_individual_conflict") or any(d.get("individual_conflict") for d in r["recipients"])) for r in rows)
    unresolved = sum(not row["scope_resolved"] for row in rows)
    invalid = len(result["invalid_rows"])
    summary = [("observed assignments", len(rows)), ("unresolved scope" if unresolved == 1 else "unresolved scopes", unresolved),
               ("overlapping observations", len(result["overlaps"])), ("invalid capture record" if invalid == 1 else "invalid capture records", invalid),
               ("individual evidence conflicts", conflict_count),
               ("conflicting inventory bodies", sum(r.get("inventory_body_conflict",False) for r in rows))]
    summary_html = " · ".join(f'<strong>{value}</strong> {label}' for index,(label,value) in enumerate(summary) if index==0 or value)
    body += data_notes("Summary counts cover the scope filters.", "Showing a page of matching assignments does not change those scope counts.")
    diagnostic_html = ""
    scope_counts=Counter(r["scope_resolution"] for r in rows if not r["scope_resolved"])
    if scope_counts:
        diagnostic_html += '<section><h2>Why assignment scopes are unresolved</h2><p>Exact scope IDs in another function are diagnostic evidence only. They do not establish recipients in the requested function.</p>'+table(("Reason","Assignments"),[
            tr(f'<a href="{url(root, "assignments", snapshot=name, module=module, persona=persona, identity=identity, scope=scope, state=reason)}">{e(pretty(reason))}</a>',str(count)) for reason,count in sorted(scope_counts.items())])+'</section>'
    if scope_counts:
        groups = defaultdict(list)
        for row in rows:
            if not row["scope_resolved"]:
                groups[(row["persona"], row["scope"])].append(row)
        group_rows = []
        for (function, sid), members in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
            states = Counter(r.get("assignment_evidence_state", "not_collected") for r in members)
            exact = states["identity_observed"] + states["body_difference_observed"]
            contexts = sorted({c["persona"] for r in members for c in r.get("other_scope_contexts", [])})
            link = url(root, "assignments", snapshot=name, module=module, persona=function, identity=identity, scope=sid, state=state)
            group_rows.append(tr(e(persona_label(function)), e(sid), e(pretty(members[0]["scope_resolution"])) + '<small>' + e(pretty(members[0].get("function_context","unknown"))) + '</small>',
                str(len(members)), str(len({r["module"] for r in members})), str(exact),
                e(", ".join(persona_label(p) for p in contexts) or "None observed"), f'<a href="{link}">Inspect assignments</a>'))
        diagnostic_html += '<section><h2>Unresolved scope groups</h2><p>'+str(len(groups))+' distinct function/scope pairs. An exact individual identity confirms an assignment observation, not the device recipients.</p>'+table(("Function","Scope ID","Reason","Assignments","Modules","Exact individual identities","Other observed functions",""), group_rows, search=True)+'</section>'
    # Search the complete filtered assignment set before bounding rendered rows.
    # Inspector indices remain relative to the original filtered result so
    # paging and searching cannot rebind an evidence link to another profile.
    keyword=query.get("assignment_q","")
    if len(keyword)>200:
        raise ValueError("Invalid assignment search")
    terms=keyword.casefold().split()
    selected=[(index,row) for index,row in enumerate(rows)
              if all(term in " ".join(str(row.get(k,"")) for k in ("module","identity","persona","scope","scope_name","scope_kind","scope_resolution","function_context","assignment_evidence_state")).casefold() for term in terms)]
    try:
        offset=int(query.get("assignment_offset","0"))
    except (TypeError,ValueError):
        raise ValueError("Invalid assignment page") from None
    if offset<0 or offset%50 or (offset and offset>=len(selected)):
        raise ValueError("Invalid assignment page")
    controls = (f'<form class="filter-bar compact-toolbar" method="get" action="{e(root + "assignments")}"><input type="hidden" name="snapshot" value="{e(name)}">'
             + select("module", [("", "All modules")] + [(m, module_label(m)) for m in sorted(modules)], module, "Module")
             + select("persona", [("", "All functions")] + [(p, persona_label(p)) for p in sorted(functions)], persona, "Device function")
             + f'<label>Search assignments<span class="search-field">{icon("search")}<input name="assignment_q" maxlength="200" value="{e(keyword)}"></span></label>'
             + '<details class="secondary-review-filters"><summary>Exact identity and evidence'
             + (f' ({sum((bool(identity),bool(scope),state!="all"))} active)' if identity or scope or state!="all" else "")
             + '</summary><div class="filter-bar">'
             + f'<label>Exact profile name<input name="identity" value="{e(identity)}" maxlength="512"></label>'
             + f'<label>Exact scope ID<input name="scope" value="{e(scope)}" maxlength="128"></label>'
             + select("state", list(ASSIGNMENT_FILTERS.items()), state, "Evidence") + '</div></details>'
             + '<button type="submit">Filter</button>'
             + f'<a href="{url(root,"assignments",snapshot=name)}">Reset</a></form>')
    pager = ""
    for label,position in (("Previous",offset-50),("Next",offset+50)):
        if 0<=position<len(selected):
            pager+=f'<a class="button" href="{url(root,"assignments",**common,assignment_q=keyword,assignment_offset=position)}">{label}</a> '
    if pager:
        controls += '<p>' + pager + '</p>'
    listing = []
    for index, row in selected[offset:offset+50]:
        counts = Counter(d["status"] for d in row["recipients"])
        profile = '<strong>' + e(row["identity"]) + '</strong>'
        findings = []
        if not row["library_present"]:
            findings.append("Not checked vs Library")
        if row.get("assignment_evidence_state") != "identity_observed":
            findings.append("device read missing")
        if row.get("inventory_body_conflict"):
            findings.append("Conflicting inventory bodies")
        from .vlan_operational_review import assignment_operational_attention
        monitoring_gaps = sum(assignment_operational_attention(d) for d in row["recipients"])
        if monitoring_gaps:
            findings.append(str(monitoring_gaps) + " configured VLANs not observed in monitoring")
        if row.get("library_individual_conflict") or any(d.get("individual_conflict") for d in row["recipients"]):
            findings.append("Individual evidence conflict")
        if findings:
            profile += '<span class="row-context">' + e("; ".join(findings)) + '</span>'
        scope_label = e(row["scope_name"])
        if not row["scope_resolved"]:
            scope_label += ' · Scope unresolved: ' + e(pretty(row["scope_resolution"]))
        listing.append(tr(e(module_label(row["module"])), profile, e(persona_label(row["persona"])),
                          scope_label, ('<span class="muted" title="Unknown" aria-label="Unknown">—</span>' if str(row["scope_kind"]).lower() == "unknown" else e(pretty(row["scope_kind"]))), str(row["known_count"]) if row["scope_resolved"] else '<span class="muted" title="Unknown" aria-label="Unknown">—</span>',
                          str(row["unknown_count"]) if row["scope_resolved"] else '<span class="muted" title="Unknown" aria-label="Unknown">—</span>',
                          str(counts["matching_shared"]) if row["scope_resolved"] else '<span class="muted" title="Unknown" aria-label="Unknown">—</span>',
                          str(counts["different_body"]) if row["scope_resolved"] else '<span class="muted" title="Unknown" aria-label="Unknown">—</span>',
                          str(counts["not_visible"]) if row["scope_resolved"] else '<span class="muted" title="Unknown" aria-label="Unknown">—</span>',
                          str(counts["unverified"] + counts["matching_source_unverified"] + counts["individual_evidence_conflict"] + counts["individual_only"] + counts["ambiguous_collection"]) if row["scope_resolved"] else '<span class="muted" title="Unknown" aria-label="Unknown">—</span>',
                          finding_actions(control("assignment", index), copy_button(remediation_text(
                              row["identity"], module_label(row["module"]), row["scope_name"],
                              "Different recipients: " + str(counts["different_body"]),
                              "Review Library versus device settings before any assignment change.")))))
    shown = f'{offset+1 if selected else 0}–{min(offset+50,len(selected))} of {len(selected)} matching assignments'
    body += '<section id="assignment-worklist"><div class="worklist-summary"><h2>Assignment worklist</h2><p class="compact-review-summary">' + summary_html + ' · ' + shown + '</p></div>' + controls + table(("Module", "Profile", "Function", "Scope", "Type", "Known recipients", "Unknown membership", "Shared matches", "Different", "Not visible", "Unverified", ""), listing, search=True, default_hidden=("Shared matches",), local_search=False, show_loaded_count=False) + '</section>'
    body += planning
    body += '<details open><summary>Supporting assignment evidence</summary>' + diagnostic_html
    body += '<section><h2>Overlapping assignment observations</h2><details class="context-help"><summary>Overlaps may be intentional, not proven conflicts</summary><p>Complete groups include other profile names outside the filter. Atomic modules are grouped by module; overlap does not establish precedence.</p></details>'
    body += table(("Function", "Device", "Module", "Identity", "Assignments", ""), [
        tr(e(persona_label(row["persona"])), e(row["device"]), e(module_label(row["module"])), e(row["identity"]),
           str(len(row["assignments"])), control("overlap", index))
        for index, row in enumerate(result["overlaps"])], search=True) + '</section>'
    body += '</details><details><summary>Capture limitations and private report</summary><p>Assignment capture: ' + e(pretty(result["capture_status"])) + '. Counts are observed lower bounds. Unknown membership is not non-membership. Invalid records are capture-wide because their selectors are incomplete.</p>' + raw(result["invalid_rows"]) + f'<p><a class="button" href="{url(root, "assignments", **common, export="1")}">Export private report JSON</a></p></details>'
    return page("Library assignments", body, workspace.nav(name))


def assignment_detail(row):
    detail = '<h3>Individual assignment evidence</h3><p>'+e(pretty(row.get("assignment_evidence_state", "not_collected")))+'</p><p>Exact assignment identity does not establish device membership. A body difference is a recorded discrepancy, not proof of changed deployment.</p>'
    if row.get("individual_assignment_observations"):
        detail += raw(row["individual_assignment_observations"])
    if row.get("inventory_body_conflict"):
        detail += '<h3>Conflicting inventory observations</h3><p class="note">The same assignment identity has different captured bodies. No body is selected as authoritative.</p>'+raw(row["conflicting_inventory_observations"])
    if not row["scope_resolved"]:
        detail += '<p>Scope resolution: '+e(pretty(row["scope_resolution"]))+'</p><p>Function context: '+e(pretty(row.get("function_context","unknown")))+'</p><p>Missing inventory observations do not establish absence of devices or assignments.</p>'
        if row["other_scope_contexts"]:
            detail += '<h3>Other function observations for this exact scope ID</h3><p>Not verified assignment recipients.</p>'+table(("Function","Type","Scope"),[
                tr(e(persona_label(c["persona"])),e(pretty(c["kind"])),e(c["name"])) for c in row["other_scope_contexts"]])
    if row.get("library_individual_conflict"):
        detail += '<h3>Conflicting Library evidence</h3>' + raw(row["library_individual_conflict"])
    detail += table(("Device", "Result", ""), [
        tr(e(d["device"]), badge(pretty(d["status"])) + (('<small>' + badge("Individual evidence conflict", "warn") + '</small>') if d.get("individual_conflict") else ""),
           '<div class="inline-compare">' + inline_diff(d.get("differences"), "Library", "Effective device") + '</div>' + inspect(d["device"], '<p>Collection: ' + e(pretty(d.get("collection_status", "not_collected"))) + '; records: ' + str(d.get("collection_records", 0)) + '; count: ' + ("Confirmed" if d.get("count_confirmed") else "Unverified") + '. Individual: ' + e(pretty(d.get("individual_status", "not_collected"))) + '.</p>' + diff_table(d["differences"], "Library", "Effective device") + raw(d), "Compare"))
        for d in row["recipients"]], search=True)
    operational = [d for d in row["recipients"] if "operational_vlan" in d]
    if operational:
        detail += '<h3>Captured operational VLAN observations</h3><p>Configuration visibility and monitoring are independent observations. Missing monitoring records do not prove deployment failure; capture times and response completeness may differ.</p>' + table(("Device", "Configuration", "Monitoring", "Port membership"), [
            tr(e(d["device"]), e(pretty(d["status"])), e(pretty(d["operational_vlan"]["status"])), e(pretty(d["operational_vlan"]["port_state"]))) for d in operational])
    return detail + '<p>Library definition captured: ' + e(str(row["library_present"])) + '</p>' + raw(row)
