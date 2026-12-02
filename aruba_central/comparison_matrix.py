"""Side-by-side captured configuration comparison across scopes."""
from .central_tool import canonical, profile_body
from .workspace_ui import e, page, intro, table, tr, setting_value, badge, property_table, raw
from .standard_evidence import conflicting_profiles
from .workspace_views import load, scope_filter_form, module_options, url


def comparison_matrix(bundle, persona, module, identity, scopes, *, view="effective", depth="top"):
    if depth not in ("top", "nested"):
        raise ValueError("Unknown comparison depth")
    if view not in ("local", "effective") or not 2 <= len(scopes) <= 5 or len(set(scopes)) != len(scopes):
        raise ValueError("Select two to five distinct scopes and a valid view")
    entry = bundle["results"][persona]
    names = {s["id"]: s for s in entry["scopes"]}
    if module not in entry["modules"] or any(sid not in names for sid in scopes):
        raise ValueError("Unknown comparison scope or module")
    from collections import defaultdict
    observations = defaultdict(list)
    for record in entry["modules"][module]["scope_results"]:
        observations[record["scope"]].append(record.get(view + "_view", {}))
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {})
    columns = []
    for sid in scopes:
        records = observations[sid]
        capture = records[0] if len(records) == 1 else {}
        if capture.get("pagination_status") not in (None, "complete", "pagination_exhausted"):
            capture = {**capture, "count_confirmed": False}
        observed = capture.get("profiles", {}).get(identity) if capture.get("status") == "list_parsed" else None
        body = profile_body(observed) if isinstance(observed, dict) else None
        counted = capture.get("status") == "list_parsed" and capture.get("count_confirmed") is True
        individual = direct.get(sid, {}).get(module, {}).get(identity, {}).get(view, {})
        individual_body = profile_body(individual["profile"]) if individual.get("status") == "identity_observed" and isinstance(individual.get("profile"), dict) else None
        conflict = conflicting_profiles(bundle, persona, module, sid, capture, {identity}, side=view).get(identity)
        state = ("individual_conflict" if conflict else "ambiguous_collection" if len(records) > 1
                 else "observed" if body is not None else "individual_only" if individual_body is not None
                 else "confirmed_absent" if counted else "unqualified")
        columns.append({"scope": sid, "name": names[sid].get("name") or sid, "kind": names[sid]["kind"],
                        "state": state, "body": body if state == "observed" else None,
                        "count_confirmed": counted, "collection_body": body, "individual_body": individual_body,
                        "individual_status": individual.get("status", "not_collected"),
                        "collection_conflict": conflict, "collection_records": len(records)})
    rows = []
    def compare_fields(path, cells):
        observed = [cell["value"] for cell in cells if cell["state"] == "observed"]
        # Descend only through compatible nonempty mappings. A list remains
        # an ordered value. A scalar, empty object or type conflict remains
        # visible at its parent instead of disappearing into child rows.
        if depth == "nested" and observed and all(isinstance(v, dict) and v for v in observed):
            keys = sorted({key for value in observed for key in value})
            for key in keys:
                child = [{"state": "observed", "value": cell["value"][key]}
                         if cell["state"] == "observed" and key in cell["value"]
                         else {"state": "not_returned" if cell["state"] == "observed" else cell["state"]}
                         for cell in cells]
                compare_fields((*path, key), child)
            return
        values = {canonical(value) for value in observed}
        state = ("different" if len(values) > 1 else "matching" if all(cell["state"] == "observed" for cell in cells)
                 else "unqualified")
        # JSON Pointer keeps literal dots and slash-containing field names distinct.
        field = path[0] if depth == "top" else "/" + "/".join(k.replace("~", "~0").replace("/", "~1") for k in path)
        rows.append({"field": field, "state": state, "cells": cells})
    keys = sorted({key for col in columns for key in (col["body"] or {})})
    for key in keys:
        cells = [{"state": "observed", "value": col["body"][key]} if col["body"] is not None and key in col["body"]
                 else {"state": "not_returned" if col["body"] is not None else col["state"]} for col in columns]
        compare_fields((key,), cells)
    return {"columns": columns, "rows": rows, "safe_to_apply": False}


def matrix_view(workspace, query):
    loaded, empty = load(workspace, query, "Compare devices", "compare")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    personas = sorted(bundle["results"])
    body = intro("Multi-scope comparison", "Compare the same captured profile across two to five devices or configuration scopes.", picker)
    body += f'<p><a href="{url(root, "compare", snapshot=name)}">Return to two-device comparison</a></p>'
    if not personas:
        return page("Compare devices", body, workspace.nav(name), context_title="Multi-scope comparison")
    persona = query.get("persona", personas[0])
    if persona not in personas:
        raise ValueError("Unknown device function")
    module, identity, view = (query.get(k, default) for k, default in (("module", ""), ("identity", ""), ("view", "effective")))
    depth = query.get("depth", "top")
    if depth not in ("top", "nested"):
        raise ValueError("Unknown comparison depth")
    slots = [query.get("scope" + str(i), "") for i in range(1, 6)]
    def scope_options(entry):
        return [("", "Select scope")] + [(s["id"], s["kind"].title() + " / " + (s.get("name") or s["id"])) for s in entry["scopes"]]
    from .workspace_views import select
    controls = scope_filter_form(root, "compare", name, bundle, persona,
        tuple(("scope" + str(i), "Scope " + str(i), value, scope_options) for i, value in enumerate(slots, 1)) +
        (("module", "Configuration module", module, lambda entry: module_options(entry, "Select module")),),
        submit="Compare scopes", extra_fields=(("mode", "Comparison", "matrix", [("matrix", "Multi-scope")]),
        ("view", "Configuration view", view, [("effective", "Effective"), ("local", "Saved local")])),
        secondary_fields=("scope3","scope4","scope5"), secondary_label="Add up to three more scopes")
    # Suggest only observed identities, while retaining manual entry for absence checks.
    entry = bundle["results"][persona]
    scopes = [sid for sid in slots if sid]
    if module and module not in entry["modules"]:
        raise ValueError("Unknown module")
    if view not in ("local", "effective"):
        raise ValueError("Unknown configuration view")
    observed = set()
    if module:
        for record in entry["modules"][module]["scope_results"]:
            if scopes and record["scope"] not in scopes:
                continue
            capture = record.get(view + "_view", {})
            if capture.get("status") == "list_parsed":
                observed.update(capture.get("profiles", {}))
    if module:
        direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {})
        known_scopes = {s["id"] for s in entry["scopes"]}
        for sid, modules in direct.items():
            if sid not in known_scopes or (scopes and sid not in scopes):
                continue
            observed.update(identity for identity, sides in modules.get(module, {}).items()
                            if sides.get(view, {}).get("status") == "identity_observed"
                            and isinstance(sides[view].get("profile"), dict))
    options = "".join(f'<option value="{e(value)}"></option>' for value in sorted(observed))
    controls = controls.replace('<button type="submit">Compare scopes</button>',
        f'<label>Exact profile identity<input name="identity" list="matrix-identities" value="{e(identity)}" maxlength="512"></label>'
        f'<datalist id="matrix-identities">{options}</datalist><input type="hidden" name="depth" value="{e(depth)}"><button type="submit">Compare scopes</button>')
    controls = controls.replace('class="button reset-link" href="' + url(root, "compare", snapshot=name) + '"',
        'class="button reset-link" href="' + url(root, "compare", snapshot=name, mode="matrix") + '"')
    controls += '<p class="filter-hint">Submit scopes and a module to load captured profile suggestions. Manual identities remain valid for absence checks.</p>'
    scopes = [sid for sid in slots if sid]
    ready = bool(module and identity and 2 <= len(scopes) <= 5 and len(set(scopes)) == len(scopes))
    if ready:
        body += '<details id="matrix-comparison-selection"><summary>Change comparison</summary>' + controls + '</details>'
    else:
        body += '<section id="matrix-comparison-selection">' + controls + '</section>'
    body += '<details class="context-help"><summary>Comparison evidence limits</summary><p>Use the same device function and profile identity. Missing fields, confirmed profile absence and unavailable reads are distinct. This compares collection evidence and retains independent profile observations, not deployed behavior or a removal simulation.</p></details>'
    if module and identity and scopes:
        if len(scopes) < 2 or len(set(scopes)) != len(scopes):
            body += '<section class="empty">Select at least two distinct scopes.</section>'
        else:
            result = comparison_matrix(bundle, persona, module, identity, scopes, view=view, depth=depth)
            labels = {"observed": "Profile observed", "confirmed_absent": "Profile absent (count confirmed)",
                      "unqualified": "Read or presence unqualified", "not_returned": "Field not returned",
                      "individual_conflict": "Conflicting profile evidence", "individual_only": "Individual identity only",
                      "ambiguous_collection": "Duplicate collection observations"}
            headers = ("Setting", "Comparison") + tuple(c["kind"].title() + " / " + c["name"] for c in result["columns"])
            rows = [tr("Profile evidence", "", *(badge(labels[c["state"]]) for c in result["columns"])),
                    tr("Collection count", "", *(e("Confirmed" if c["count_confirmed"] else "Unverified") for c in result["columns"]))]
            counts = {state: sum(row["state"] == state for row in result["rows"]) for state in ("matching", "different", "unqualified")}
            differences_only = query.get("fields", "") == "differences"
            params = {"mode": "matrix", "persona": persona, "module": module, "identity": identity, "view": view, "depth": depth,
                      **{"scope" + str(i): sid for i, sid in enumerate(slots, 1) if sid}}
            body += '<section><h2>Comparison summary</h2><p>' + e(
                f'{counts["different"]} differing · {counts["matching"]} matching · {counts["unqualified"]} insufficient comparison') + '</p>'
            body += f'<a class="button" href="{url(root, "compare", snapshot=name, **params, fields="" if differences_only else "differences")}">{"Show all fields" if differences_only else "Hide matching fields"}</a> '
            depth_params = {**params, "depth": "nested" if depth == "top" else "top"}
            body += f'<a class="button" href="{url(root, "compare", snapshot=name, **depth_params, fields="differences" if differences_only else "")}">{"Expand nested settings" if depth == "top" else "Show top-level settings"}</a></section>'
            if depth == "nested":
                body += '<p class="note">Nested object fields use JSON Pointer paths. Lists remain ordered values; incompatible structures are compared at their parent field.</p>'
            for row in result["rows"]:
                if differences_only and row["state"] == "matching":
                    continue
                cells = [setting_value(c["value"]) if c["state"] == "observed" else badge(labels[c["state"]]) for c in row["cells"]]
                rows.append(tr(e(row["field"]), badge({"matching": "Observed values match", "different": "Observed values differ",
                    "unqualified": "Insufficient comparison"}[row["state"]]), *cells))
            body += '<section><h2>Profile comparison: ' + e(identity) + '</h2>' + table(headers, rows, search=False, style="setting-table") + '</section>'
            independent = [c for c in result["columns"] if c["state"] in ("individual_conflict", "individual_only", "ambiguous_collection")]
            if independent:
                body += '<section><h2>Independent profile evidence</h2><p>Disputed or individual-only profiles do not participate in qualified field matching. Review the literal observations separately.</p>'
                for column in independent:
                    body += '<h3>' + e(column["name"]) + ' · ' + e(labels[column["state"]]) + '</h3>'
                    body += '<p>Collection observations: ' + str(column["collection_records"]) + '. Individual status: ' + e(column["individual_status"]) + '</p>'
                    if column["collection_body"] is not None:
                        body += '<h4>Captured collection body</h4>' + property_table(column["collection_body"])
                    if column["individual_body"] is not None:
                        body += '<h4>Captured individual body</h4>' + property_table(column["individual_body"])
                    if column["collection_conflict"]:
                        body += raw(column["collection_conflict"], "Exact contradiction evidence")
                body += '</section>'
    return page("Compare devices", body, workspace.nav(name), context_title="Multi-scope comparison")
