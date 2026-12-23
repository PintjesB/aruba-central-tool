"""Read-only scope membership evidence across captured inventory functions."""
from collections import Counter
from .membership_review import membership_review
from .workspace_ui import e, page, intro, metrics, table, tr, pretty, persona_label
from .workspace_views import load, select, url


def membership_review_view(workspace, query):
    loaded, empty = load(workspace, query, "Scopes", "scopes")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    report = membership_review(bundle)
    body = intro("Site and group members", "Reconcile captured inventory membership with Central-reported counts.", picker)
    body += f'<p><a href="{url(root,"scopes",snapshot=name)}">Return to inventory</a></p>'
    kinds = ("site", "group", "collection")
    states = ("observed_count_matches", "observed_below_reported", "observed_above_reported",
              "count_unavailable", "scope_identity_conflict")
    kind, state, scope = (query.get(k, "") for k in ("kind", "membership_state", "scope"))
    if kind not in ("", *kinds) or state not in ("", *states):
        raise ValueError("Unknown membership filter")
    body += (f'<section><form method="get" class="filter-bar" action="{e(root+"scopes")}">'
             f'<input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="membership">'
             + select("kind", [("", "All scope kinds")] + [(k, pretty(k)) for k in kinds], kind, "Scope kind")
             + select("membership_state", [("", "All states")] + [(s, pretty(s)) for s in states], state, "Evidence")
             + '<button type="submit">Filter membership</button></form></section>')
    from .coverage_evidence import evidence_link
    from .review_dispositions import snapshot_binding
    binding = snapshot_binding(workspace, name, bundle)
    def hierarchy_cell(row):
        read = row["hierarchy_read"]
        detail = e(pretty(read["state"]))
        if read["endpoint_version"]:
            detail += "<small>" + e(read["endpoint_version"]) + (" / HTTP " + str(read["http_error"]) if read["http_error"] else "") + "</small>"
        if read["indices"]:
            detail += "<small>" + " · ".join(evidence_link(root, name, binding, "hierarchy", index, "Read " + str(n)) for n, index in enumerate(read["indices"], 1)) + "</small>"
        return detail
    counts = Counter(row["state"] for row in report["rows"])
    differences=counts["observed_below_reported"]+counts["observed_above_reported"]
    unqualified=counts["count_unavailable"]+counts["scope_identity_conflict"]
    body += '<p><strong>'+str(differences)+'</strong> count differences · <strong>'+str(unqualified)+'</strong> unqualified · <strong>'+str(counts["observed_count_matches"])+'</strong> count matches</p>'
    if not report["inventory_available"]:
        body += '<p class="note">Inventory was not saved in this capture. Membership counts are unavailable, not zero.</p>'
    support='<details><summary>Inventory coverage and parent evidence</summary>'+table(("Evidence","Observed"),[
        tr("Qualified inventory identities",str(report["qualified_inventory_identities"]) if report["inventory_available"] else "Unavailable"),
        tr("Unqualified inventory records",str(report["unqualified_inventory_records"]) if report["inventory_available"] else "Unavailable")])
    if report["inventory_available"]:
        support += '<p>Unresolved inventory membership by kind: ' + e(", ".join(pretty(k)+": "+str(report["unknown_membership_by_kind"].get(k,0)) for k in kinds)) + '.</p>'
        states = report["collection_membership_evidence"]
        labels = {"resolved": "Resolved parent scope", "parent_field_null": "Explicit null parent field",
                  "parent_field_missing": "Parent field missing", "parent_field_invalid": "Invalid parent field",
                  "parent_scope_unresolved": "Parent scope unresolved", "site_unresolved": "Site unresolved"}
        if states:
            support += '<section><h2>Site collection parent evidence</h2><p>Counts describe captured device membership observations. Explicit null is not authoritative proof of absence and does not qualify inheritance or removal.</p>' + table(
                ("Evidence", "Inventory devices"), [tr(e(labels[state]), str(count)) for state, count in sorted(states.items())]) + '</section>'
    else:
        support += '<p class="note">Inventory was not saved in this capture. Membership counts are unavailable, not zero.</p>'
    support+='</details>'
    def number(value):
        return str(value) if value is not None else "Unavailable"
    rows = [row for row in report["rows"] if (not kind or row["kind"] == kind) and (not state or row["state"] == state)]
    priority={"observed_below_reported":0,"observed_above_reported":0,"scope_identity_conflict":1,"count_unavailable":1,"observed_count_matches":2}
    rows.sort(key=lambda row:priority.get(row["state"],3))
    body += '<section id="scope-membership-worklist" data-no-section-index><h2>Scope count comparisons</h2>'+table(
        ("Scope","Kind","Inventory members","Configuration members","Central count","Evidence","Hierarchy read","Review"),[
            tr(e(row["name"]), e(pretty(row["kind"])), number(row["observed"]),
               number(row["captured_configuration_members"]) if row["observed"] is not None else "Unavailable",
               number(row["reported"]),e(pretty(row["state"])),hierarchy_cell(row),
               f'<a href="{url(root,"scopes",snapshot=name,mode="membership",kind=row["kind"],scope=row["scope"])}#membership-detail">Inspect members</a>')
            for row in rows],search=True)+'<details><summary>Interpret membership counts</summary><p>Inventory members include all qualified observed device identities; captured configuration members are the subset represented in a device-function capture. Neither count proves current or complete membership. Independent hierarchy reads are linked by exact scope kind and ID; response receipt does not establish parent relationships.</p></details></section>'
    body += support
    if scope:
        selected = [row for row in report["rows"] if row["kind"] == kind and row["scope"] == scope]
        if len(selected) != 1:
            raise ValueError("Unknown or ambiguous membership scope")
        row = selected[0]
        from .central_tool import scope_id
        devices = {}
        for item in bundle.get("inventory") or []:
            raw = item.get("inventory") if isinstance(item,dict) else None
            if not isinstance(raw,dict):
                continue
            try:
                sid = scope_id(raw)
            except ValueError:
                continue
            if sid in row["observed_members"]:
                devices[sid] = raw
        captured = {}
        for persona, entry in bundle["results"].items():
            for s in entry["scopes"]:
                if s["kind"] == "device":
                    captured.setdefault(s["id"], []).append(persona)
        body += '<section id="membership-detail"><h2>'+e(row["name"])+' · observed members</h2>'
        if row["observed"] is None:
            body += '<p class="note">Membership evidence is unavailable or ambiguous.</p>'
        else:
            body += table(("Device","Scope ID","Configuration capture","Evidence"),[
                tr(e(devices.get(sid,{}).get("deviceName") or sid),e(sid),
                   e(", ".join(persona_label(p) for p in captured.get(sid,[])) or "Not captured"),
                   " · ".join(f'<a href="{url(root,"scopes",snapshot=name,mode="device",persona=p,device=sid)}">Review {e(persona_label(p))}</a>' for p in captured.get(sid,[])))
                for sid in row["observed_members"]],search=True)
        body += '</section>'
    return page("Scopes", body, workspace.nav(name), context_title="Site and group members")
