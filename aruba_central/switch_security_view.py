"""Private review of captured first-hop security configuration."""
from collections import Counter
from .central_tool import PERSONAS
from .switch_security_review import FIELDS, switch_security_review
from .workspace_ui import e, page, intro, metrics, table, tr, pretty, module_label, setting_value, data_notes

SECURITY_LABELS = {
    "dhcpv4-snooping": "DHCPv4 snooping",
    "dhcpv6-snooping": "DHCPv6 snooping",
    "dynamic-arp-inspection": "Dynamic ARP inspection",
    "nd-snooping": "ND snooping",
    "ip-source-lockdown": "IP source lockdown",
    "destination-guard": "Destination guard",
    "port-security": "Port security",
}


def security_label(field):
    return SECURITY_LABELS.get(field, pretty(field))
from .workspace_views import load, url, scope_filter_form, device_options, select


def switch_security_view(workspace, query):
    loaded, empty = load(workspace, query, "Scopes", "scopes")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    body = intro("Switch security", "", picker)
    body += data_notes(
        "A returned object does not establish enabled protection. Missing fields, empty objects and null values remain distinct. Saved and effective collections and direct individual responses are independent observations. No operational or security compliance verdict is made.",
        "Select All field observations to include missing or unqualified data.",
    )
    functions = {p: v for p, v in bundle["results"].items() if p in PERSONAS}
    if not functions:
        return page("Switch security", body + '<section class="empty">No switch functions captured.</section>', workspace.nav(name), context_title="Switch security")
    persona = query.get("persona") or sorted(functions)[0]
    if persona not in functions:
        raise ValueError("Unknown switch function")
    device, module, field = (query.get(k, "") for k in ("device", "module", "field"))
    state = query.get("security_state", "all") or "all"
    if module and module not in FIELDS or field and field not in {f for fields in FIELDS.values() for f in fields}:
        raise ValueError("Unknown security setting selector")
    states = {"useful": "Observed settings or conflicts", "all": "All field observations", "observed": "Explicit settings observed", "unavailable": "Unavailable or unqualified", "conflict": "Individual read conflict"}
    if state not in states:
        raise ValueError("Unknown evidence filter")
    controls = scope_filter_form(root, "scopes", name, {"results": functions}, persona,
        (("device", "Switch", device, lambda entry: device_options(entry, "Select switch")),),
        submit="Show security", extra_fields=(("mode", "Workspace", "security", [("security", "Switch security")]),
        ("module", "Profile family", module, [("", "All profile families")] + [(m, module_label(m)) for m in FIELDS]),
        ("field", "Security setting", field, [("", "All settings")] + [(f, security_label(f)) for f in sorted({f for fields in FIELDS.values() for f in fields})]),
        ("security_state", "Evidence", state, list(states.items()))))
    controls = controls.replace('class="button reset-link" href="' + url(root, "scopes", snapshot=name) + '"',
        'class="button reset-link" href="' + url(root, "scopes", snapshot=name, mode="security") + '"')
    body += '<section class="compact-toolbar-shell">' + controls + '</section>'
    if not device:
        from .tool_start import device_start
        body += device_start(root, "scopes", name, persona, functions[persona], noun="switch", action="Show security", params={"mode": "security"})
        return page("Switch security", body, workspace.nav(name), context_title="Switch security")
    result = switch_security_review(bundle, persona, device)
    body = body.replace('data-scope-filters=', f'data-scope-filters=', 1)
    body = body.replace('<div class="page-intro"><div><h1>Switch security</h1></div>', '<div class="page-intro"><div><h1>Switch security</h1></div><a href="' + url(root, "scopes", snapshot=name, mode="device", persona=persona, device=device) + '">Review selected switch</a>', 1)
    family_details = '<details class="security-family-evidence" open><summary>Captured profile families and collection evidence</summary>' + table(("Module", "Observed profile identities", "Saved collection", "Effective collection"), [
        tr(e(module_label(row["module"])), str(row["identities"]),
           e(pretty(row["local_status"])) + '<small>' + ("Count confirmed" if row["local_count_confirmed"] else "Count unverified") + '</small>',
           e(pretty(row["effective_status"])) + '<small>' + ("Count confirmed" if row["effective_count_confirmed"] else "Count unverified") + '</small>')
        for row in result["modules"]]) + '</details>'
    def observed(row):
        return any(v[source]["state"] == "settings_observed" for v in row["observations"].values() for source in ("collection", "individual"))
    rows = [row for row in result["rows"] if (not module or row["module"] == module) and (not field or row["field"] == field)]
    total = len(rows)
    explicit = sum(observed(r) for r in rows)
    missing = sum(not observed(r) for r in rows)
    conflicts = sum(r["conflict"] for r in rows)
    rows = [r for r in rows if state == "all"
            or state == "useful" and (r["conflict"] or observed(r))
            or state == "conflict" and r["conflict"]
            or state == "observed" and observed(r)
            or state == "unavailable" and not observed(r)]
    security_summary = f'{len(rows)} records · {explicit} explicit · {missing} missing · {conflicts} conflicts'
    def evidence(row, side):
        source = row["observations"][side]
        def render(v):
            return e(pretty(v["state"])) + (setting_value(v["value"]) if "value" in v else "")
        return "<small>Collection</small>" + render(source["collection"]) + "<small>Individual: " + e(pretty(source["individual_status"])) + "</small>" + (render(source["individual"]) if source["individual_status"] == "identity_observed" else "")
    body += '<section class="security-evidence"><h2>Exact security setting evidence</h2>' + table(("Profile family", "Identity", "Setting", "Saved", "Effective", "Review"), [
        tr(e(module_label(row["module"])), e(row["identity"]), e(security_label(row["field"])),
           evidence(row, "local"), evidence(row, "effective"),
           ("<strong>Individual read conflict</strong><small>Review both sources</small>" if row["conflict"] else "")
           + f'<a href="{url(root, "report", snapshot=name, persona=persona, module=row["module"], scope=device, identity=row["identity"], view="all")}">Open profile</a>')
        for row in sorted(rows, key=lambda r: (not r["conflict"], not observed(r), r["module"], r["identity"], r["field"]))], search=True, show_loaded_count=False, toolbar_actions=f'<span class="compact-review-summary">{e(security_summary)}</span>') + '</section>'
    return page("Switch security", body + family_details, workspace.nav(name), context_title="Switch security")
