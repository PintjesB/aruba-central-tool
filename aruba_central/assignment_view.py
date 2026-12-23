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
    planning = f'<p class="workspace-actions"><a class="button" href="{url(root, "assignments", snapshot=name, mode="plan")}">Plan one assignment</a> <a class="button" href="{url(root, "assignments", snapshot=name, mode="batch")}">Plan several assignments</a></p>'
    conflict_count = sum(bool(r.get("library_individual_conflict") or any(d.get("individual_conflict") for d in r["recipients"])) for r in rows)
    unresolved = sum(not row["scope_resolved"] for row in rows)
    invalid = len(result["invalid_rows"])
    summary = [("assignment" if len(rows) == 1 else "assignments", len(rows)),
               ("with a scope this snapshot cannot match", unresolved),
               ("overlapping", len(result["overlaps"])),
               ("unreadable assignment record" if invalid == 1 else "unreadable assignment records", invalid),
               ("with conflicting profile reads", conflict_count),
               ("with conflicting assignment records", sum(r.get("inventory_body_conflict",False) for r in rows))]
    summary_html = " · ".join(f'<strong>{value}</strong> {label}' for index,(label,value) in enumerate(summary) if index==0 or value)
    body += data_notes("Summary counts cover the scope filters.", "Showing a page of matching assignments does not change those scope counts.")
    diagnostic_html = ""
    if unresolved:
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
            group_rows.append(tr(e(persona_label(function)), e(sid), f'<a href="{url(root, "assignments", snapshot=name, module=module, persona=persona, identity=identity, scope=scope, state=members[0]["scope_resolution"])}">' + e(ASSIGNMENT_FILTERS.get(members[0]["scope_resolution"], pretty(members[0]["scope_resolution"]))) + '</a>' + '<small>' + e(pretty(members[0].get("function_context","unknown"))) + '</small>',
                str(len(members)), str(len({r["module"] for r in members})), str(exact),
                e(", ".join(persona_label(p) for p in contexts) or "None seen"), f'<a href="{link}">Show assignments</a>'))
        diagnostic_html += ('<section><h2>Scopes this snapshot cannot match</h2><p>' + str(len(groups)) + (' scope' if len(groups) == 1 else ' scopes')
            + ' could not be matched for the assigned device function, so the devices reached are unknown. A scope found under another function does not show who receives the profile.</p>'
            + table(("Device function","Scope ID","Why","Assignments","Profile types","Confirmed one by one","Scope found under",""), group_rows, search=True,
                    default_hidden=("Profile types","Confirmed one by one")) + '</section>')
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
             + select("module", [("", "All types")] + [(m, module_label(m)) for m in sorted(modules)], module, "Profile type")
             + select("persona", [("", "All functions")] + [(p, persona_label(p)) for p in sorted(functions)], persona, "Device function")
             + f'<label>Search assignments<span class="search-field">{icon("search")}<input name="assignment_q" maxlength="200" value="{e(keyword)}"></span></label>'
             + '<details class="secondary-review-filters"><summary>More filters'
             + (f' ({sum((bool(identity),bool(scope),state!="all"))} active)' if identity or scope or state!="all" else "")
             + '</summary><div class="filter-bar">'
             + f'<label>Profile name (exact)<input name="identity" value="{e(identity)}" maxlength="512"></label>'
             + f'<label>Scope ID (exact)<input name="scope" value="{e(scope)}" maxlength="128"></label>'
             + select("state", list(ASSIGNMENT_FILTERS.items()), state, "Result") + '</div></details>'
             + '<button type="submit">Filter</button>'
             + f'<a href="{url(root,"assignments",snapshot=name)}">Reset</a></form>')
    pager = ""
    for label,position in (("Previous",offset-50),("Next",offset+50)):
        if 0<=position<len(selected):
            pager+=f'<a class="button" href="{url(root,"assignments",**common,assignment_q=keyword,assignment_offset=position)}">{label}</a> '
    if pager:
        controls += '<p>' + pager + '</p>'
    unknown = '<span class="muted">Unknown</span>'
    from .vlan_operational_review import assignment_operational_attention
    listing = []
    for index, row in selected[offset:offset+50]:
        counts = Counter(d["status"] for d in row["recipients"])
        resolved = row["scope_resolved"]
        unconfirmed = sum(counts[key] for key in ("unverified","matching_source_unverified","individual_evidence_conflict","individual_only","ambiguous_collection"))
        gaps = sum(assignment_operational_attention(d) for d in row["recipients"])
        conflict = row.get("library_individual_conflict") or any(d.get("individual_conflict") for d in row["recipients"])
        # Say the outcome first; the separate counts stay available under View.
        if not resolved:
            result_text = badge("Scope unresolved", "warn")
            context = [ASSIGNMENT_FILTERS.get(row["scope_resolution"], pretty(row["scope_resolution"]))]
        else:
            outcomes = [badge(f"{count} {label}", tone) for count, label, tone in (
                (counts["different_body"], "different", "warn"), (counts["not_visible"], "without the profile", "warn"),
                (unconfirmed, "not confirmed", "neutral"),
                (counts["matching_shared"], "matching", "good")) if count]
            result_text = " ".join(outcomes) or badge("No known devices")
            context = []
        if not row["library_present"]:
            context.append("Library profile not captured, so not compared")
        if row.get("inventory_body_conflict"):
            context.append("Conflicting assignment records")
        if conflict:
            context.append("Conflicting profile reads")
        if gaps:
            context.append(f"{gaps} configured VLANs not observed in monitoring")
        if context:
            result_text += '<span class="row-context">' + e("; ".join(context)) + '</span>'
        kind = unknown if str(row["scope_kind"]).lower() == "unknown" else e(pretty(row["scope_kind"]))
        devices = str(row["known_count"]) if resolved else unknown
        if resolved and row["unknown_count"]:
            devices += f'<span class="row-context">{row["unknown_count"]} more may be in this scope</span>'
        def count(value):
            return str(value) if resolved else unknown
        listing.append(tr(
            '<strong>' + e(row["identity"]) + '</strong><span class="row-context">' + e(module_label(row["module"])) + '</span>',
            e(row["scope_name"]) + ('' if kind == unknown else '<span class="row-context">' + kind + '</span>'),
            e(persona_label(row["persona"])), devices, result_text,
            count(row["unknown_count"]), count(counts["matching_shared"]), count(counts["different_body"]),
            count(counts["not_visible"]), count(unconfirmed),
            e(pretty(row.get("assignment_evidence_state", "not_collected"))),
            finding_actions(control("assignment", index), copy_button(remediation_text(
                row["identity"], module_label(row["module"]), row["scope_name"],
                "Different recipients: " + str(counts["different_body"]),
                "Review Library versus device settings before any assignment change.")))))
    shown = f'{offset+1 if selected else 0}–{min(offset+50,len(selected))} of {len(selected)} matching assignments'
    detail_columns = ("Membership unknown", "Matching", "Different", "Without the profile", "Not confirmed", "Assignment read")
    filtered = bool(module or persona or identity or scope or keyword or state != "all")
    body += ('<section id="assignment-worklist"><h2 class="sr-only">Assignments</h2><p class="compact-review-summary">' + summary_html + '</p>' + controls
             + f'<p class="filter-hint">Showing {shown}</p>'
             + table(("Profile", "Assigned to", "Device function", "Devices", "Result", *detail_columns, ""), listing, search=True,
                     default_hidden=detail_columns, local_search=False, show_loaded_count=False,
                     empty_text="No assignments match these filters." if filtered else
                     "No Library assignments were captured. This does not show that none exist.") + '</section>')
    body += planning
    body += diagnostic_html
    if result["overlaps"]:
        body += '<section><h2>Devices that get the same profile more than once</h2><p>An overlap can be intentional. This does not show which assignment wins.</p>'
        body += table(("Device", "Profile", "Profile type", "Device function", "Assignments", ""), [
            tr('<strong>' + e(row["device"]) + '</strong>', e(row["identity"]), e(module_label(row["module"])), e(persona_label(row["persona"])),
               str(len(row["assignments"])), control("overlap", index))
            for index, row in enumerate(result["overlaps"])], search=True) + '</section>'
    body += '<details><summary>Capture details and private report</summary><p>Assignment capture: ' + e(pretty(result["capture_status"])) + '. Counts are observed lower bounds. Unknown membership is not non-membership. Invalid records are capture-wide because their selectors are incomplete.</p>' + raw(result["invalid_rows"]) + f'<p><a class="button" href="{url(root, "assignments", **common, export="1")}">Export private report JSON</a></p></details>'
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
