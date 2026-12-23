"""Read-only group review in the existing private scope workspace."""
from collections import Counter
from .group_review import group_inventory, rename_review, group_move_review
from .membership_review import membership_review
from .workspace_ui import e, page, intro, metrics, table, tr, pretty, module_label
from .workspace_views import load, scope_filter_form, device_options, url, select


def group_review_view(workspace, query):
    loaded, empty = load(workspace, query, "Scopes", "scopes", presets=False)
    if empty:
        return empty
    root, name, bundle, picker = loaded
    body = intro("Device groups", "", picker)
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
    task=query.get("group_task","")
    if task not in ("","plan"):raise ValueError("Unknown group task")
    plan=task=="plan" or bool(device or proposed or query.get("group_module"))
    context={"snapshot":name,"mode":"groups","persona":persona}
    browse=url(root,"scopes",**context)
    if plan:
        back=url(root,"scopes",**context,**({"group":group} if group else {}))
        body=intro("Review group changes","",picker)
        body+=f'<p><a href="{back}">Return to device groups</a></p>'
        controls=scope_filter_form(root,"scopes",name,bundle,persona,
            (("group","Destination group",group,group_options),
             ("device","Device to move",device,lambda entry:device_options(entry,"No move selected"))),
            submit="Review group",extra_fields=(("mode","Workspace","groups",[("groups","Device groups")]),))
        controls=controls.replace('<button type="submit">Review group</button>',
            '<input type="hidden" name="group_task" value="plan">'
            +f'<label>Proposed group name<input name="proposed_name" maxlength="128" value="{e(proposed)}" placeholder="Leave unchanged"></label>'
            +'<button type="submit">Review group</button>')
        controls=controls.replace(url(root,"scopes",snapshot=name,mode="groups")+'"',url(root,"scopes",**context,group_task="plan")+'"')
        body+='<div class="group-task-controls">'+controls+'</div>'
    elif group:
        body=intro(label(groups[group]),"",picker,lead="See which devices belong to this group and what it configures.")
        body+=f'<p><a href="{browse}">Return to device groups</a></p>'
    else:
        controls=scope_filter_form(root,"scopes",name,bundle,persona,(),submit="Show groups",
            extra_fields=(("mode","Workspace","groups",[("groups","Device groups")]),))
        controls=controls.replace('<a class="button reset-link" href="'+url(root,"scopes",snapshot=name,mode="groups")+'">Reset</a>',"")
        controls=controls.replace('class="filter-bar"','class="filter-bar auto-select"',1).replace('<button type="submit">Show groups</button>','<noscript><button type="submit">Show groups</button></noscript>')
        body+='<div class="group-task-controls group-browse-controls">'+controls+'</div>'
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
    if not plan and not group:
        body+='<div id="captured-group-worklist" data-no-section-index class="group-worklist"><h2 class="sr-only">Captured groups</h2>'
        body+=table(("Group","Scope ID","Function members","Inventory members","Central device count","Count comparison",""),rows,search=True,mobile_records=True)
        body+='<details class="context-help"><summary>Count definitions</summary><p>Function members: captured configuration. Inventory members: observed explicit IDs across functions. Central count: scope metadata. Matching counts do not establish completeness.</p></details></div>'
        if inventory["unknown"]:
            body+='<div class="group-unresolved"><h2>Unresolved membership</h2>'+table(("Device","Evidence"),[
                tr(e(label(devices[sid])),f'<a href="{url(root,"scopes",snapshot=name,mode="device",persona=persona,device=sid)}">Review device</a>')
                for sid in inventory["unknown"]],search=True)+'</div>'
        body+=f'<p><a href="{url(root,"scopes",**context,group_task="plan")}">Review a rename or membership change</a></p>'
    if group and not plan:
        body+='<div id="group-members" data-no-section-index><h2>Captured members</h2>'
        body+=table(("Observed device","Evidence"),[
            tr(e(label(devices[sid])),f'<a href="{url(root,"scopes",snapshot=name,mode="device",persona=persona,device=sid)}">Review device</a>')
            for sid in inventory["members"][group]],search=True)
        body+='<p class="filter-hint">Selected device function only.</p>'
        body+=f'<div class="workspace-actions"><a class="button" href="{url(root,"scopes",**context,group=group,group_task="plan")}">Review group changes</a> <a href="{url(root,"report",snapshot=name,persona=persona,scope=group)}">Configuration</a> <a href="{url(root,"assignments",snapshot=name,persona=persona,scope=group)}">Library assignments</a></div></div>'
    if group:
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
            body += '<p class="filter-hint">Captured comparison only. Future effective configuration is not verified.</p>'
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
            body += '<p class="group-count">'+ " · ".join('<strong>'+str(counts[key])+'</strong> '+label for key,label in (("different","different"),("source_only","source only"),("target_only","target only"),("unqualified","unqualified"),("individual_evidence_conflict","individual conflicts")))+'</p>'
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
    return page("Device groups", body, workspace.nav(name), extra_css=".group-task-controls{margin-bottom:16px}.group-task-controls.group-browse-controls .filter-bar label{flex:0 1 270px}.group-count{font-size:13px;margin:0 0 12px}.group-unresolved{margin:24px 0 16px}.group-worklist .context-help{margin-top:10px}.group-worklist [data-export-csv],.group-unresolved [data-export-csv]{background:transparent;border-color:transparent;color:var(--accent);padding:4px 8px;min-height:30px;font-weight:500}.group-worklist .table-options,.group-unresolved .table-options{gap:6px}.group-worklist .table-toolbar,.group-unresolved .table-toolbar{margin-bottom:6px}", context_title="Device groups")
