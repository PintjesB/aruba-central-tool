"""Read-only group review in the existing private scope workspace."""
from collections import Counter
from .group_review import group_inventory, rename_review, group_move_review
from .membership_review import membership_review
from .workspace_ui import e, page, intro, metrics, table, tr, pretty, module_label
from .workspace_views import load, scope_filter_form, device_options, url, select


def group_review_view(workspace, query):
    loaded, empty = load(workspace, query, "Scopes", "scopes")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    body = intro("Device groups", "Review captured membership, proposed names and the configuration differences between device groups.", picker)
    body += f'<p><a href="{url(root, "scopes", snapshot=name)}">Return to scope inventory</a></p>'
    personas = sorted(bundle["results"])
    if not personas:
        return page("Device groups", body, workspace.nav(name), context_title="Device groups")
    persona = query.get("persona", personas[0])
    if persona not in personas:
        raise ValueError("Unknown device function")
    group, device, proposed = (query.get(key, "") for key in ("group", "device", "proposed_name"))
    inventory = group_inventory(bundle, persona)
    groups = inventory["groups"]
    devices = inventory["devices"]
    if group and group not in groups or device and device not in devices:
        raise ValueError("Unknown group or device")
    def label(row):
        return row.get("name") or row["id"]
    def group_options(entry):
        return [("", "Select device group")] + sorted(
            [(s["id"], label(s)) for s in entry["scopes"] if s["kind"] == "group"],
            key=lambda item: (item[1].casefold(), item[0]))
    controls = scope_filter_form(root, "scopes", name, bundle, persona,
        (("group", "Group to review / destination", group, group_options),
         ("device", "Optional device to move", device, lambda entry: device_options(entry, "No move selected"))),
        submit="Review group", extra_fields=(("mode", "Workspace", "groups", [("groups", "Device groups")]),))
    device_field=select("device",device_options(bundle["results"][persona],"No move selected"),device,"Optional device to move")
    controls=controls.replace(device_field,"",1)
    planning=('<details class="group-planning-options"'+(' open' if device or proposed else '')+'><summary>Optional rename or membership review</summary><div class="filter-bar">'
              +device_field+f'<label>Proposed group name<input name="proposed_name" maxlength="128" value="{e(proposed)}"></label></div></details>')
    controls=controls.replace('<button type="submit">Review group</button>',planning+'<button type="submit">Review group</button>')
    controls = controls.replace('class="button reset-link" href="' + url(root, "scopes", snapshot=name) + '"',
        'class="button reset-link" href="' + url(root, "scopes", snapshot=name, mode="groups") + '"')
    body += '<section>'+controls+'</section><p><strong>'+str(len(groups))+'</strong> captured groups · <strong>'+str(len(devices)-len(inventory["unknown"]))+'</strong> resolved members · <strong>'+str(len(inventory["unknown"]))+'</strong> unresolved</p>'
    body += '<style>.group-planning-options{flex:1 1 100%;min-width:0}.group-planning-options[open]>summary{margin-bottom:8px}.group-planning-options>.filter-bar{gap:8px 12px}</style>'
    membership = membership_review(bundle)
    count_rows = {row["scope"]: row for row in membership["rows"] if row["kind"] == "group"}
    rows = []
    for sid, row in sorted(groups.items(), key=lambda item: (label(item[1]).casefold(), item[0])):
        counts = count_rows.get(sid, {})
        def number(key):
            return str(counts[key]) if counts.get(key) is not None else "Unavailable"
        rows.append(tr(e(label(row)), e(sid), str(len(inventory["members"][sid])),
                       number("observed"), number("reported"), e(pretty(counts.get("state", "unavailable"))),
                       f'<a href="{url(root, "scopes", snapshot=name, mode="groups", persona=persona, group=sid)}">Review group</a>'))
    body += '<section id="captured-group-worklist" data-no-section-index><h2>Captured groups</h2>' + table(("Group", "Scope ID", "Function members", "Inventory members", "Central device count", "Count comparison", ""), rows, search=True) + '<details><summary>Interpret membership counts</summary><p>Function members are the selected configuration capture. Inventory members use explicit IDs across all saved inventory records, including uncollected functions. Reported deviceCount comes from scope metadata. Equal counts do not prove complete or current membership. Unresolved membership is not proof of an unassigned device. No group changes are performed; comparisons do not predict effective configuration after a move.</p></details></section>'
    if inventory["unknown"]:
        body += '<section><h2>Unresolved membership</h2>' + table(("Device", "Evidence"), [
            tr(e(label(devices[sid])), f'<a href="{url(root, "scopes", snapshot=name, mode="device", persona=persona, device=sid)}">Review device</a>')
            for sid in inventory["unknown"]], search=True) + '</section>'
    if group:
        body += '<section><h2>Members of ' + e(label(groups[group])) + '</h2>'
        body += f'<p><a href="{url(root, "report", snapshot=name, persona=persona, scope=group)}">Open group configuration</a> · <a href="{url(root, "assignments", snapshot=name, persona=persona, scope=group)}">Observed Library assignments</a></p>'
        body += table(("Observed device", "Evidence"), [
            tr(e(label(devices[sid])), f'<a href="{url(root, "scopes", snapshot=name, mode="device", persona=persona, device=sid)}">Review device</a>')
            for sid in inventory["members"][group]], search=True)
        body += '<p class="note">Members are limited to this captured device function. Other functions and unresolved inventory may contain additional members.</p></section>'
        if proposed:
            review = rename_review(bundle, persona, group, proposed)
            body += '<section><h2>Rename review</h2>' + table(("Current name", "Proposed name"), [
                tr(e(review["current"] or "Unavailable"), e(review["proposed"]))])
            if review["conflicts"]:
                body += '<p class="note">Observed case-insensitive name collision with another group:</p>' + table(
                    ("Group scope", "Captured name"), [tr(e(sid), e(value)) for sid, value in review["conflicts"]])
            elif review["observed_name_unchanged"]:
                body += '<p>The proposed name is unchanged.</p>'
            else:
                body += '<p>No matching name was observed on another captured group.</p>'
            if len(review["observed_names"]) > 1:
                body += '<p class="note">The selected group ID has inconsistent names across captured functions.</p>'
            body += '<p class="note">Name availability, allowed characters, permissions and rename behavior are not verified. No rename request is generated.</p></section>'
    if query.get("export") and not group:
        raise ValueError("Select a group before exporting")
    if group:
        from .management_review_export import management_export
        selection = {"mode": "groups", "persona": persona, "group": group, "device": device, "proposed_name": proposed}
        report = {"group": groups[group], "observed_members": [devices[sid] for sid in inventory["members"][group]],
                  "unresolved_membership": inventory["unknown"], "count_evidence": count_rows.get(group),
                  "rename": rename_review(bundle, persona, group, proposed) if proposed else None,
                  "movement": group_move_review(bundle, persona, device, group) if device else None,
                  "complete": False, "safe_to_apply": False}
        exported, export_content = management_export(workspace, root, name, bundle, picker, "scopes", selection, report, query,
            kind="device-group-review", title="Device groups")
        if exported:
            return export_content
        body += export_content
    if group and device:
        result = report["movement"]
        body += '<section><h2>Membership change review</h2>' + table(("Device", "Current group", "Proposed group"), [
            tr(e(label(devices[device])), e(label(groups[result["source"]])) if result["source"] in groups else "Unavailable", e(label(groups[group])))])
        if result["status"] != "captured_group_comparison":
            body += '<p class="note">' + ("Current group membership is unresolved; comparison withheld." if result["status"] == "source_unresolved"
                                          else "Device already belongs to the selected group.") + '</p></section>'
        else:
            body += '<p class="note">Review observed group definitions that may be relevant to this move. Global, site, collection, device overrides, actual precedence and deployment must still be checked. Device local bodies are shown for group identities requiring review; a saved body does not prove the future override winner. Raw-only modules and device-only settings are not covered by this comparison.</p>'
            source = result["source"]
            module = query.get("group_module", "")
            view = query.get("group_view", "effective")
            if view not in ("local", "effective") or module and module not in {row["module"] for row in result["modules"]}:
                raise ValueError("Unknown group comparison selector")
            counts = Counter()
            module_rows = []
            params = {"snapshot": name, "mode": "groups", "persona": persona, "group": group, "device": device, "proposed_name": proposed}
            for row in result["modules"]:
                c = row["counts"]
                counts.update(c)
                module_rows.append(tr(e(module_label(row["module"])), e(pretty(row["view"])),
                    str(c.get("matching", 0)), str(c.get("different", 0)), str(c.get("source_only", 0)),
                    str(c.get("target_only", 0)), str(c.get("unqualified", 0)), str(c.get("individual_evidence_conflict", 0)),
                    str(row["device_local_evidence_counts"].get("observed", 0)),
                    ("Both count confirmed" if row["count_confirmed"] else "Count unverified") +
                    '<small>' + e(pretty(row["source_status"]) + " / " + pretty(row["target_status"])) + '</small>',
                    f'<a href="{url(root, "scopes", **params, group_module=row["module"], group_view=row["view"])}#group-identities">Inspect profiles</a>'))
            body += metrics([("Differing observed profiles", counts["different"], "Saved and effective comparisons"),
                             ("Source-only / target-only", f'{counts["source_only"]} / {counts["target_only"]}', "Opposite collection count confirmed"),
                             ("Unqualified identities", counts["unqualified"], "Missing or incomplete evidence"),
                             ("Individual evidence conflicts", counts["individual_evidence_conflict"], "Collection and keyed observations disagree")])
            body += table(("Module", "View", "Match", "Different", "Source only", "Target only", "Unqualified", "Individual conflicts", "Device local bodies", "Read qualification", ""), module_rows, search=True) + '</section>'
            if module:
                selected = next(row for row in result["modules"] if row["module"] == module and row["view"] == view)
                body += '<section id="group-identities"><h2>' + e(module_label(module) + " / " + pretty(view)) + '</h2>' + table(
                    ("Exact profile identity", "Observed comparison", "Device saved", "Device effective", "Device vs source group", "Device vs destination group", "Evidence"),
                    [tr(e(row["identity"]), e(pretty(row["state"])) + ("<small>Conflicting scopes: " + e(", ".join(label(groups[sid]) for sid in row["conflicting_scopes"])) + "</small>" if row["conflicting_scopes"] else "") + ("<small>Individual-only scopes: " + e(", ".join(label(groups[sid]) for sid in row["individual_only_scopes"])) + "</small>" if row["individual_only_scopes"] else ""), e(pretty(row["device_context"]["local"]["state"])), e(pretty(row["device_context"]["effective"]["state"])),
                       e(pretty(row["device_group_comparison"]["source_group"])), e(pretty(row["device_group_comparison"]["destination_group"])),
                       f'<a href="{url(root, "compare", snapshot=name, mode="matrix", persona=persona, module=module, identity=row["identity"], view=view, scope1=source, scope2=group, scope3=device, depth="nested")}">Compare source, target and device</a>')
                     for row in selected["identities"]], search=True) + '</section>'
            body += '<section><h2>Observed group Library assignments</h2><p>Assignment coverage is incomplete. An assignment observed on only one group is not proof that it is absent on the other or will be removed on move.</p>' + table(
                ("Profile type", "Identity", "Observed placement", "Evidence"),
                [tr(e(module_label(row["module"])), e(row["identity"]), e(pretty(row["state"])),
                    f'<a href="{url(root, "assignments", snapshot=name, persona=persona, module=row["module"], identity=row["identity"])}">Review assignments</a>')
                 for row in result["assignments"]], search=True) + '</section>'
    return page("Device groups", body, workspace.nav(name), context_title="Device groups")
