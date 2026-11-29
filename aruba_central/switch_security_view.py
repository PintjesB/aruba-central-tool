"""Private review of captured first-hop security configuration."""
from collections import Counter
from .central_tool import PERSONAS
from .switch_security_review import FIELDS, switch_security_review
from .workspace_ui import e, page, intro, metrics, table, tr, pretty, module_label, setting_value
from .workspace_views import load, url, scope_filter_form, device_options, select


def switch_security_view(workspace, query):
    loaded, empty = load(workspace, query, "Scopes", "scopes")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    body = intro("Switch security evidence", "Review captured system, VLAN and interface security settings without inferring omitted defaults.", picker)
    body += f'<p><a href="{url(root, "scopes", snapshot=name)}">Return to inventory</a></p>'
    functions = {p: v for p, v in bundle["results"].items() if p in PERSONAS}
    if not functions:
        return page("Switch security evidence", body + '<section class="empty">No switch functions captured.</section>', workspace.nav(name), context_title="Switch security")
    persona = query.get("persona") or sorted(functions)[0]
    if persona not in functions:
        raise ValueError("Unknown switch function")
    device, module, field, state = (query.get(k, "") for k in ("device", "module", "field", "security_state"))
    if module and module not in FIELDS or field and field not in {f for fields in FIELDS.values() for f in fields}:
        raise ValueError("Unknown security setting selector")
    states = {"": "All field observations", "observed": "Explicit settings observed", "unavailable": "Unavailable or unqualified", "conflict": "Individual read conflict"}
    if state not in states:
        raise ValueError("Unknown evidence filter")
    controls = scope_filter_form(root, "scopes", name, {"results": functions}, persona,
        (("device", "Switch", device, lambda entry: device_options(entry, "Select switch")),),
        submit="Review security", extra_fields=(("mode", "Workspace", "security", [("security", "Switch security")]),
        ("module", "Profile family", module, [("", "All profile families")] + [(m, module_label(m)) for m in FIELDS]),
        ("field", "Security setting", field, [("", "All settings")] + [(f, pretty(f)) for f in sorted({f for fields in FIELDS.values() for f in fields})]),
        ("security_state", "Evidence", state, list(states.items()))))
    controls = controls.replace('class="button reset-link" href="' + url(root, "scopes", snapshot=name) + '"',
        'class="button reset-link" href="' + url(root, "scopes", snapshot=name, mode="security") + '"')
    body += '<section>' + controls + '<p class="note">A returned object does not establish enabled protection. Missing fields, empty objects and null values remain distinct. Saved and effective collections and direct individual responses are independent observations. No operational or security compliance verdict is made.</p></section>'
    if not device:
        return page("Switch security evidence", body, workspace.nav(name), context_title="Switch security")
    result = switch_security_review(bundle, persona, device)
    body += f'<p><a href="{url(root, "scopes", snapshot=name, mode="device", persona=persona, device=device)}">Review selected switch</a></p>'
    body += '<section><h2>Captured profile families</h2>' + table(("Module", "Observed profile identities", "Saved collection", "Effective collection"), [
        tr(e(module_label(row["module"])), str(row["identities"]),
           e(pretty(row["local_status"])) + '<small>' + ("Count confirmed" if row["local_count_confirmed"] else "Count unverified") + '</small>',
           e(pretty(row["effective_status"])) + '<small>' + ("Count confirmed" if row["effective_count_confirmed"] else "Count unverified") + '</small>')
        for row in result["modules"]]) + '</section>'
    def observed(row):
        return any(v[source]["state"] == "settings_observed" for v in row["observations"].values() for source in ("collection", "individual"))
    rows = [row for row in result["rows"] if (not module or row["module"] == module) and (not field or row["field"] == field)]
    body += metrics([("Field observations", len(rows), "Selected profile families and settings"),
                     ("Explicit settings observed", sum(observed(r) for r in rows), "At least one captured nonempty object"),
                     ("No explicit settings observed", sum(not observed(r) for r in rows), "Not proof of disabled protection"),
                     ("Individual read conflicts", sum(r["conflict"] for r in rows), "Literal collection / direct field differences")])
    rows = [r for r in rows if not state or state == "conflict" and r["conflict"] or state == "observed" and observed(r) or state == "unavailable" and not observed(r)]
    def evidence(row, side):
        source = row["observations"][side]
        def render(v):
            return e(pretty(v["state"])) + (setting_value(v["value"]) if "value" in v else "")
        return "<small>Collection</small>" + render(source["collection"]) + "<small>Individual: " + e(pretty(source["individual_status"])) + "</small>" + (render(source["individual"]) if source["individual_status"] == "identity_observed" else "")
    body += '<section><h2>Exact security setting evidence</h2>' + table(("Profile family", "Identity", "Setting", "Saved", "Effective", "Review"), [
        tr(e(module_label(row["module"])), e(row["identity"]), e(pretty(row["field"])),
           evidence(row, "local"), evidence(row, "effective"),
           ("<strong>Individual read conflict</strong><small>Review both sources</small>" if row["conflict"] else "")
           + f'<a href="{url(root, "report", snapshot=name, persona=persona, module=row["module"], scope=device, identity=row["identity"], view="all")}">Open profile</a>')
        for row in sorted(rows, key=lambda r: (not r["conflict"], not observed(r), r["module"], r["identity"], r["field"]))], search=True) + '</section>'
    return page("Switch security evidence", body, workspace.nav(name), context_title="Switch security")
