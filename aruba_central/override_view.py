"""Device-first review of committed local settings against Global."""
from collections import Counter
from .central_tool import canonical, profile_body, PERSONAS, vlan_comparison_evidence, comparison_fields, field_differences
from .consolidation import scope_memberships, REUSABLE
from .inheritance_review import nearest_fallback, unique_scope_views
from .workspace_ui import (e, page, intro, badge, raw, table, tr, inspect, diff_table, property_table,
                          module_label, persona_label, pretty, copy_button, finding_actions, remediation_text,
                          READ_ONLY_NOTE, setting_value, data_notes)
from .workspace_views import load, url, select, title_profile, vlan_explanation, operational_vlan_context, vlan_instance_context, scope_filter_form, device_options, module_options

RESULTS = {
    "identical": "Matches Global",
    "nearest_match": "Matches nearest inherited definition",
    "nearest_settings_match": "Nearest settings match; profile identity changes",
    "effective_match": "Effective settings match Global",
    "partial_match": "Likely redundant",
    "omitted": "Insufficient comparable settings",
    "protected": "Protected default VLAN",
    "different": "Different from Global",
    "no_global": "No matching Global profile",
    "global_unknown": "Global comparison unavailable",
    "source_uncertain": "Local source or effective settings disagree",
}
REMOVAL_FILTERS = {
    "review_removal": "Matching fallback: review removal",
    "verification_required": "Needs evidence or validation",
    "higher_scope_differs": "Retain: higher scope differs",
}

NEXT_STEP = {
    "identical": "Review whether removing the local copy preserves these settings",
    "nearest_match": "Review removal against the observed nearest inherited definition",
    "nearest_settings_match": "Verify profile references before replacing the local identity",
    "effective_match": "Potentially redundant: verify saved definition and inheritance before removal",
    "partial_match": "Known settings match Global; verify unavailable settings before removal",
    "omitted": "No sufficient observed settings to assess redundancy",
    "protected": "Retain VLAN 1; inspect default settings only",
    "different": "Keep local unless the difference is unnecessary",
    "no_global": "Local definition, not a proven Global override",
    "global_unknown": "Validate Global configuration first",
    "source_uncertain": "Validate the saved and effective configuration",
}


def device_override_rows(bundle, persona, *, device="", module_filter=""):
    entry = bundle["results"][persona]
    scope_by_id = {s["id"]: s for s in entry["scopes"]}
    names = {sid: s.get("name") or sid for sid, s in scope_by_id.items()}
    membership = scope_memberships(entry["scopes"])
    kinds = {s["kind"] for s in entry["scopes"]}
    findings, incomplete = [], []
    for module, data in sorted(entry["modules"].items()):
        if (module_filter and module != module_filter) or data.get("device_scope_only"):
            continue
        views = unique_scope_views(data["scope_results"])
        fallback_index = (membership, scope_by_id, views)
        for sid, member in membership.items():
            if device and sid != device:
                continue
            review = views.get(sid, {}).get("review", {})
            if not review.get("qualified"):
                incomplete.append({"device": sid, "module": module})
                continue
            global_view = views.get(member["global"], {}).get("effective_view", {})
            for row in review["profiles"]:
                identity = row["identity"]
                protected = module == "layer2-vlan" and persona in PERSONAS and identity == "1"
                if row["local"] is None or (row["status"] == "default_profile" and not protected):
                    continue
                local, ref = row["local"], row["global_reference"]
                evidence = vlan_comparison_evidence(bundle, persona, sid, row) if module == "layer2-vlan" else None
                assessment = comparison_fields(evidence["comparison"] if evidence else row["effective"], ref,
                                               vlan=module == "layer2-vlan", conflicts=evidence["conflicts"] if evidence else (),
                                               saved=evidence["local"] if evidence else local)
                counts = assessment["counts"]
                # A sparse VLAN local/effective response is not by itself a
                # source conflict. Explicit discrepancies and source annotations
                # still take precedence over a possible match.
                ann = row.get("annotations", {})
                omission_only = (evidence and isinstance(local, dict) and isinstance(row["effective"], dict)
                                 and all(d["kind"] in ("missing_local", "missing_reference")
                                         for d in field_differences(local, row["effective"]))
                                 and ann.get("aruba-annotation:inherited") is not True
                                 and ann.get("aruba-annotation:object_type") != "SHARED")
                if protected:
                    state = "protected"
                elif (row["status"] == "source_conflict" or
                      (row["status"] == "local_effective_mismatch" and not omission_only)
                      or (evidence and evidence["conflicts"])):
                    state = "source_uncertain"
                elif global_view.get("status") != "list_parsed":
                    state = "global_unknown"
                elif ref is None:
                    state = "no_global"
                elif counts["different"] or (evidence and any(d["path"] == ["is-l3-vlan"] and
                        d["kind"] not in ("missing_local", "missing_reference", "null_vs_value")
                        for d in evidence["differences"] or [])):
                    state = "different"
                elif any(d["kind"] not in ("missing_local", "missing_reference", "null_vs_value")
                         for d in field_differences(local, ref)):
                    # An explicit saved difference cannot be dismissed because
                    # the effective read omitted that setting.
                    state = "source_uncertain"
                elif canonical(local) == canonical(ref):
                    state = "identical"
                elif evidence and evidence["differences"] == [] and counts["matching"]:
                    state = "effective_match"
                elif evidence and counts["matching"] and counts["unavailable"]:
                    state = "partial_match"
                elif counts["unavailable"]:
                    state = "omitted"
                else:
                    state = "different"
                chain = []
                for kind in ("group", "site", "collection", "global"):
                    ancestor = member[kind]
                    if ancestor is None:
                        if kind in kinds:
                            chain.append({"name": kind.capitalize(), "state": "Membership unknown"})
                        continue
                    view = views.get(ancestor, {}).get("effective_view", {})
                    if view.get("status") != "list_parsed":
                        text = "Cannot compare"
                    elif identity not in view["profiles"]:
                        text = "Profile not returned"
                    else:
                        inherited = profile_body(view["profiles"][identity])
                        inherited_fields = comparison_fields(evidence["comparison"] if evidence else row["effective"], inherited,
                                                             vlan=module == "layer2-vlan",
                                                             conflicts=evidence["conflicts"] if evidence else ())
                        comparison_counts = inherited_fields["counts"]
                        text = ("Observed differences" if comparison_counts["different"] else
                                "Conflicting observations" if comparison_counts["conflict"] else
                                "No observed differences" if comparison_counts["matching"] else "Insufficient evidence")
                        text += " · " + ", ".join(f"{comparison_counts[key]} {label}" for key, label in
                            (("matching", "match"), ("different", "different"), ("unavailable", "unavailable"), ("conflict", "conflict"))
                            if comparison_counts[key])
                    chain.append({"name": names[ancestor], "state": text, "kind": kind})
                ann = row.get("annotations", {})
                direct = ann.get("aruba-annotation:object_type") == "LOCAL" and ann.get("aruba-annotation:inherited") is False
                # Redundancy relative to Global is independent of write support.
                # Higher-scope differences and missing evidence affect removal,
                # not whether the captured device-local body matches Global.
                higher_exception = any(v.get("kind") != "global" and v["state"].startswith("Observed differences") for v in chain)
                inheritance_unknown = any(v["state"] in ("Membership unknown", "Cannot compare")
                                          or "unavailable" in v["state"] or v["state"].startswith(("Insufficient evidence", "Conflicting observations"))
                                          for v in chain)
                if higher_exception:
                    removal = "higher_scope_differs"
                elif state != "identical" or counts["unavailable"] or not direct or inheritance_unknown:
                    removal = "verification_required"
                else:
                    removal = "review_removal"
                fallback = nearest_fallback(entry, module, sid, identity, local, row["effective"], row.get("annotations", {}), index=fallback_index)
                if fallback["status"] == "matching_fallback" and state in ("different", "no_global", "global_unknown"):
                    state = "nearest_match"
                if fallback["status"] == "matching_settings_identity_changed":
                    state = "nearest_settings_match"
                    removal = "verification_required"
                elif fallback["status"] == "matching_fallback":
                    removal = "review_removal"
                elif fallback["status"] == "different_fallback":
                    removal = "higher_scope_differs"
                elif removal == "review_removal":
                    removal = "verification_required"
                # Direct individual responses must not contradict the saved
                # collection before a matching fallback is offered for review.
                if fallback["status"] == "matching_fallback":
                    details = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {})
                    checks = [(sid, identity, "local", local), (sid, identity, "effective", row["effective"])]
                    source = fallback.get("source")
                    if source:
                        checks.append((source["scope"], source["identity"], "effective", source["body"]))
                    for scope_id, profile_id, kind, expected in checks:
                        detail = details.get(str(scope_id), {}).get(module, {}).get(profile_id, {}).get(kind, {})
                        body = detail.get("profile")
                        if (detail.get("status") == "identity_observed" and isinstance(body, dict)
                                and isinstance(expected, dict) and canonical(profile_body(body)) != canonical(expected)):
                            fallback["status"] = "individual_evidence_conflict"
                            fallback["blockers"].append("Direct individual configuration differs from collection evidence.")
                            removal = "verification_required"
                            break
                    if evidence and evidence["conflicts"]:
                        removal = "verification_required"
                findings.append({"device": sid, "device_name": names[sid], "module": module,
                                 "identity": identity, "result": state, "profile": row, "chain": chain,
                                 "direct_confirmed": direct, "evidence": evidence, "assessment": assessment,
                                 "candidate": state in ("identical", "nearest_match") and module in REUSABLE and direct,
                                 "review_candidate": state in ("identical", "effective_match", "partial_match", "nearest_match", "nearest_settings_match"),
                                 "fallback": fallback,
                                 "removal": removal,
                                 "safe_to_apply": False})
    return findings, incomplete


def override_batch(findings, *, result="cleanup", readiness="", query="", offset=0, limit=100):
    """Filter and order all findings before limiting expensive HTML rendering."""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid override batch bounds")
    if not isinstance(query, str) or len(query) > 200:
        raise ValueError("Invalid override search")
    terms = query.casefold().split()
    def matches(f):
        if not terms:
            return True
        source = (f.get("fallback") or {}).get("source") or {}
        body = (f.get("profile") or {}).get("local") or {}
        text = " ".join(str(value) for value in (f["device_name"], f.get("device", ""), f["module"], module_label(f["module"]), f["identity"], body.get("name", ""), RESULTS[f["result"]], REMOVAL_FILTERS.get(f["removal"], ""), source.get("name", ""))).casefold()
        return all(term in text for term in terms)
    order = {state: index for index, state in enumerate(RESULTS)}
    filtered = [f for f in findings
                if (not readiness or (f["review_candidate"] and f["removal"] == readiness))
                and (result == "all" or (result == "cleanup" and f["review_candidate"])
                     or f["result"] == result) and matches(f)]
    filtered.sort(key=lambda f: (order[f["result"]], f["device_name"], f["module"], f["identity"]))
    return {"rows": filtered[offset:offset+limit], "total": len(filtered),
            "truncated": offset + limit < len(filtered)}


def _plain_value(value):
    if value is None:
        return "Not returned"
    if isinstance(value, (dict, list)):
        return json_preview(value)
    return str(value)


def json_preview(value):
    from json import dumps
    return dumps(value, ensure_ascii=False, sort_keys=True)


def override_plan(finding, label, target_label, target_body, differences):
    local = (finding.get("profile") or {}).get("local") or {}
    lines = [
        "Review-only change plan",
        "Device: " + finding["device_name"],
        "Profile: " + label,
        "Module: " + module_label(finding["module"]),
        "Target layer: " + target_label,
        "Action: Remove the downstream override so this device uses " + target_label + " after inheritance and dependency checks.",
    ]
    if differences:
        lines.append("Differing fields:")
        for item in differences:
            path = ".".join(map(str, item.get("path") or [])) or "(root)"
            lines.append(path + ": override=" + _plain_value(item.get("local_value")) + " · target=" + _plain_value(item.get("reference_value")))
    elif target_body is not None and local == target_body:
        lines.append("Captured bodies match. Confirm the inherited source before removing the local copy.")
    if finding.get("fallback", {}).get("blockers"):
        lines.append("Validation:")
        lines.extend(finding["fallback"]["blockers"])
    lines.append("Live Central push is disabled in this workspace.")
    return remediation_text(*lines)


def override_card(finding, label, state, next_step, action_label, inspect_control, root, snapshot, persona, evidence_line="", fallback_summary=""):
    profile = finding["profile"]
    local = profile.get("local")
    global_body = profile.get("global_reference")
    fallback = finding.get("fallback") or {}
    source = fallback.get("source") or {}
    parent_label = "Global config"
    parent_body = global_body
    differences = profile.get("global_differences")
    keys = []
    for body in (parent_body, local):
        if isinstance(body, dict):
            keys.extend(body)
    ordered = []
    for key in keys:
        if key not in ordered:
            ordered.append(key)
    changed = {".".join(map(str, item.get("path") or [])) for item in (differences or [])}
    rows = []
    for key in ordered:
        left = parent_body.get(key) if isinstance(parent_body, dict) and key in parent_body else None
        right = local.get(key) if isinstance(local, dict) and key in local else None
        differ = key in changed or left != right
        rows.append('<tr' + (' class="override-diff"' if differ else "") + '><th scope="row">' + e(key) + '</th><td>'
                    + (setting_value(left) if isinstance(parent_body, dict) and key in parent_body else '<span class="value-empty">Not returned</span>')
                    + '</td><td>'
                    + (setting_value(right) if isinstance(local, dict) and key in local else '<span class="value-empty">Not returned</span>')
                    + '</td></tr>')
    compare = ('<div class="override-compare"><table class="override-compare-table"><thead><tr>'
               '<th scope="col">Setting</th><th scope="col">' + e(parent_label) + '</th>'
               '<th scope="col">Overridden config · ' + e(finding["device_name"]) + '</th></tr></thead><tbody>'
               + ("".join(rows) if rows else '<tr><td colspan="3">No comparable settings captured.</td></tr>')
               + '</tbody></table></div>')
    if parent_body is None:
        compare = ('<div class="override-compare"><section><h3>' + e(parent_label) + '</h3>'
                   '<p class="muted">No matching parent definition was captured.</p></section>'
                   '<section><h3>Overridden config · ' + e(finding["device_name"]) + '</h3>'
                   + property_table(local) + '</section></div>')
    chain_items = []
    for item in finding.get("chain") or []:
        layer = item.get("name") or "Unknown"
        if item.get("kind"):
            layer = item["kind"].title() + " / " + layer
        chain_items.append('<li><strong>' + e(layer) + '</strong> · ' + e(item.get("state") or "Unknown") + '</li>')
    chain = "".join(chain_items)
    actions = []
    removal = finding.get("removal")
    safe = (removal == "review_removal" and state in ("identical", "nearest_match", "effective_match", "partial_match")
            and finding.get("fallback", {}).get("status") == "matching_fallback")
    if state == "different" or action_label.startswith("Retain"):
        actions.append('<button type="button" class="quiet" data-open-guide>Why keep</button>')
    elif safe or action_label.startswith("Matching fallback"):
        actions.append('<button type="button" class="primary" data-open-guide>Removal steps</button>')
    else:
        actions.append('<button type="button" class="copy-action warn" data-open-guide>Check before removing</button>')
    actions.append(inspect_control)
    unavailable = (finding.get("assessment") or {}).get("counts", {}).get("unavailable", 0)
    if state in ("identical", "nearest_match", "effective_match", "partial_match") and not differences:
        summary = "Matches Global" + (f" ({unavailable} fields missing)" if unavailable else "")
    elif differences:
        keys = ", ".join(".".join(map(str, item.get("path") or [])) or "(root)" for item in differences[:3])
        summary = "Different from Global · " + keys
    elif global_body is None:
        summary = "No Global profile to compare"
    else:
        summary = RESULTS[state]
    return (finding, label, state, action_label, summary, compare, chain, actions, evidence_line, fallback_summary)


def override_rows_html(cards):
    rows = []
    for index, card in enumerate(cards):
        finding, label, state, action_label, summary, compare, chain, actions, evidence_line, fallback_summary = card
        expanded = index == 0
        rows.append('<tr class="override-summary" data-override-card>'
                    '<td data-label="Switch"><strong class="override-switch">' + e(finding["device_name"]) + '</strong></td>'
                    '<td class="mono" data-label="Profile">' + e(label) + '</td>'
                    '<td data-label="Verdict">' + badge(action_label, "warn" if "Keep" in action_label or "Verify" in action_label else "info") + '</td>'
                    '<td class="mono" data-label="Diff">' + e(summary) + '</td>'
                    '<td data-label="Actions">' + finding_actions(*actions) + '</td></tr>')
        unavailable = (finding.get("assessment") or {}).get("counts", {}).get("unavailable", 0)
        if finding.get("removal") == "higher_scope_differs":
            plain = "Matches Global, but a Group or Site override differs. Confirm which scope wins before removing."
        elif finding.get("removal") == "verification_required":
            plain = "Not verified in this snapshot — check Group/Site in Central before removing."
        elif state == "different":
            plain = "This device setting differs from Global. Keep it unless you have confirmed the difference is unnecessary."
        elif finding.get("removal") == "review_removal":
            plain = "The captured settings match and the higher scope looks consistent. Still confirm Group/Site in Central before removing."
        else:
            plain = "Review the captured settings before changing this device override."
        if unavailable:
            plain += f" {unavailable} fields weren't captured in this snapshot."
        if state == "different":
            steps = (
                "Compare this device setting with Global and decide whether the difference is intentional.",
                "If the difference is unnecessary, plan the change in Aruba Central and keep a copy of the current device settings.",
                "After any change, verify the switch still has the expected settings.",
                "If traffic or settings shift, restore the previous device override.",
            )
        else:
            steps = (
                "Check Group and Site scope in Aruba Central before removing anything.",
                "Remove the device-level override only if the higher scope is confirmed.",
                "Verify the switch keeps the expected settings and traffic.",
                "If anything shifts, restore the previous device override.",
            )
        plan = "\n".join((plain, *steps, "Live Central push is disabled in this workspace."))
        guide = ('<section class="override-guide"><p>' + e(plain) + '</p><ol>'
                 + "".join("<li>" + e(step) + "</li>" for step in steps) + '</ol>'
                 + '<button type="button" class="quiet copy-action" data-copy-text="' + e(plan) + '">Copy steps</button></section>')
        rows.append('<tr class="override-detail"' + ("" if expanded else " hidden") + '><td colspan="5">'
                    + compare + guide
                    + '<details class="technical-details"><summary>Technical details</summary>'
                    + '<p class="override-meta">Comparison: ' + e(RESULTS[state]) + evidence_line + ' · Observed fallback: ' + fallback_summary + '</p>'
                    + ('<ol class="override-chain">' + chain + '</ol>' if chain else "")
                    + '</details><pre class="override-plan" hidden></pre></td></tr>')
    return ('<div class="table-scroll"><table class="override-worklist"><thead><tr>'
            '<th>Switch</th><th>Profile</th><th>Verdict</th><th>Diff</th><th>Actions</th>'
            '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>')


def overrides_view(workspace, query):
    loaded, empty = load(workspace, query, "Device overrides", "overrides")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    personas = sorted(bundle["results"])
    if not personas:
        return page("Device overrides", intro("Device overrides", "No device functions captured.", picker), workspace.nav(name))
    persona = query.get("persona", "ACCESS_SWITCH" if "ACCESS_SWITCH" in personas else personas[0])
    if persona not in personas:
        raise ValueError("Unknown device function")
    entry = bundle["results"][persona]
    devices = [(s["id"], s.get("name") or s["id"]) for s in entry["scopes"] if s["kind"] == "device"]
    modules = sorted(m for m, data in entry["modules"].items() if not data.get("device_scope_only"))
    device, module, result = query.get("device", ""), query.get("module", ""), query.get("result", "all")
    # Explicit all is a nonempty selector so the HTTP query and saved preset preserve it.
    if result == "":
        result = "all"
    readiness = query.get("readiness", "")
    search = query.get("q", "")
    if readiness and readiness not in REMOVAL_FILTERS:
        raise ValueError("Unknown removal readiness")
    if (device and device not in dict(devices)) or (module and module not in modules) or (result not in RESULTS and result not in ("cleanup", "all")):
        raise ValueError("Unknown comparison filter")
    from .review_dispositions import snapshot_binding
    binding = snapshot_binding(workspace, name, bundle)
    detail_only = query.get("detail") == "1"
    if detail_only and (not device or not module or not query.get("identity") or query.get("binding") != binding):
        raise ValueError("Override or snapshot changed; reopen the worklist")
    scoped, missing = device_override_rows(bundle, persona, device=device, module_filter=module)
    if detail_only:
        scoped = [f for f in scoped if f["identity"] == query["identity"]]
        if len(scoped) != 1:
            raise ValueError("Unknown exact override")

    counts = Counter(f["result"] for f in scoped)
    filters = scope_filter_form(root, "overrides", name, bundle, persona, (
        ("device", "Device", device, device_options),
        ("module", "Configuration", module, lambda entry: module_options(entry, "All modules", comparable=True))),
        submit="Apply", extra_fields=(("result", "Result", result,
            [("cleanup", "Redundant and likely redundant"), ("all", "All local definitions")] + list(RESULTS.items())),
            ("readiness", "Removal readiness", readiness, [("", "All assessments")] + list(REMOVAL_FILTERS.items()))))
    filters = filters.replace('<button type="submit">Apply</button>',
        f'<label>Search overrides<input name="q" type="search" value="{e(search)}" maxlength="200" placeholder="Device, profile, or module"></label>'
        '<button type="submit">Apply</button>', 1)
    secondary = (
        select("device",device_options(entry),device,"Device"),
        select("module",module_options(entry,"All modules",comparable=True),module,"Configuration"),
        select("readiness",[("","All assessments")]+list(REMOVAL_FILTERS.items()),readiness,"Removal readiness"),
    )
    for field in secondary:
        filters=filters.replace(field,"",1)
    active=sum(bool(v) for v in (device,module,readiness))
    filters=filters.replace('<button type="submit">Apply</button>',
        '<details class="secondary-review-filters"><summary>Scope and readiness'+(f' ({active} active)' if active else '')+'</summary><div class="filter-bar">'
        +"".join(secondary)+'</div></details><button type="submit">Apply</button>')
    short_action = {
        "identical": "Review redundant local copy",
        "nearest_match": "Review nearest-scope match",
        "nearest_settings_match": "Verify identity change",
        "effective_match": "Verify inheritance",
        "partial_match": "Potential cleanup; verify gaps",
        "omitted": "Not enough evidence",
        "protected": "Retain protected VLAN",
        "different": "Retain unless unnecessary",
        "no_global": "Review local definition",
        "global_unknown": "Validate Global",
        "source_uncertain": "Validate source",
    }
    rows = []
    candidates = [f for f in scoped if f["review_candidate"]]
    readiness_counts = Counter(f["removal"] for f in candidates)
    try:
        offset = int(query.get("offset", 0))
    except (ValueError, TypeError):
        raise ValueError("Invalid override batch offset") from None
    if offset < 0:
        raise ValueError("Invalid override batch offset")
    selected = override_batch(scoped, result="all" if detail_only else result, readiness="" if detail_only else readiness, query="" if detail_only else search, offset=0 if detail_only else offset)
    for f in selected["rows"]:
        p = f["profile"]
        label = title_profile(f["identity"], p["local"])
        if (f["module"] == "layer2-vlan" or label[:1].isdigit()) and not label.startswith("VLAN "):
            label = "VLAN " + label
        state = f["result"]
        next_step = NEXT_STEP[state]
        if f["review_candidate"]:
            if f["removal"] == "higher_scope_differs":
                next_step = "Keep for now: removing the local copy may expose a different higher-scope definition"
            elif f["removal"] == "verification_required":
                next_step += ". Removal still requires source, field and inheritance verification"
            else:
                next_step = "Review removal preview; confirm the inherited source and dependencies before changing Central"
        if detail_only:
            comparison = diff_table(p["global_differences"], "Device local", "Global")
            if f["module"] == "layer2-vlan" and p["global_reference"] is not None:
                comparison = vlan_explanation(p["local"], p["global_reference"], p["effective"], f["evidence"]) or comparison
            extra = ('<h3>Saved device settings</h3>' + property_table(p["local"])
                     + '<h3>Effective device settings in Central</h3>' + property_table(p["effective"])
                     + '<h3>Global settings</h3>' + property_table(p["global_reference"]))
            if f["module"] == "layer2-vlan":
                sources = [{"kind": "device", "scope": f["device"], "name": f["device_name"]}]
                extra += vlan_instance_context(bundle, persona, sources, f["identity"]) + operational_vlan_context(bundle, persona, sources, f["identity"])
            higher_differences = [v["name"] for v in f["chain"] if v["state"].startswith("Observed differences") and v.get("kind") != "global"]
            inheritance_warning = ('<p class="note"><strong>Higher-scope exception:</strong> observed differences at '
                                   + e(", ".join(higher_differences)) + '. A Global match alone is not enough to remove this override.</p>') if higher_differences and f["fallback"]["status"] != "matching_fallback" else ""
            fallback = f["fallback"]
            fallback_html = '<h3>Expected fallback after removing device-local copy</h3>'
            if fallback["source"]:
                source = fallback["source"]
                fallback_html += '<p><strong>' + e(source["kind"].title() + " / " + source["name"]) + '</strong> · ' + e(fallback["status"].replace("_", " ")) + '</p>'
                fallback_html += diff_table(fallback["differences"], "Saved device", "Nearest higher scope") + property_table(source["body"])
            else:
                fallback_html += '<p>Cannot identify a direct higher-scope definition.</p>'
            fallback_html += table(("Precedence", "Scope", "Evidence"), [tr(e(v["kind"]), e(v.get("name") or "Unknown"), e(v["status"].replace("_", " "))) for v in fallback["chain"]])
            if fallback["blockers"]:
                fallback_html += "<ul>" + "".join("<li>" + e(v) + "</li>" for v in fallback["blockers"]) + "</ul>"
            fallback_html += '<p class="note">Observed candidate only. Verify assignment restoration, full field coverage and dependencies before any removal.</p>'
            detail = ('<div class="review-decision"><div>' + badge(RESULTS[state], "warn" if state in ("different", "omitted", "source_uncertain") else "info" if state in ("partial_match", "effective_match") else "neutral")
                      + '<p><strong>Next step:</strong> ' + e(next_step) + '.</p></div><div class="review-context"><small>Device</small><strong>'
                      + e(f["device_name"]) + '</strong></div></div>'
                      + inheritance_warning + fallback_html + comparison
                      + '<details><summary>Inheritance and higher scopes</summary>'
                      + table(("Scope", "Observed device vs scope settings"), [tr(e(v["name"]), e(v["state"])) for v in f["chain"]])
                      + '<p class="note">Scope membership does not establish inheritance precedence. Compare the actual inherited source and dependencies before removal.</p></details>'
                      + '<details><summary>Source evidence</summary>' + extra + raw(p) + '</details>')
            detail += f'<p><a href="{url(root, "sources", snapshot=name, module=f["module"], identity=f["identity"], persona=persona, device=f["device"])}">Trace configuration source</a></p>'
            detail += f'<p><a href="{url(root, "impact", snapshot=name, module=f["module"], identity=f["identity"], persona=persona, scope=f["device"])}">Trace dependencies on this device</a></p>'
            if f["candidate"]:
                detail += f'<p><a href="{url(root, "advisor", snapshot=name, finding="remove_override", module=f["module"], persona=persona, scope=f["device"], identity=f["identity"])}">Open matching consolidation preview</a></p>'
            return '<template data-advisor-evidence><div class="inspector-title"><h2>' + e(label) + '</h2></div>' + detail + '</template>'
        endpoint = url(root, "overrides", snapshot=name, persona=persona, device=f["device"], module=f["module"],
                       identity=f["identity"], detail="1", binding=binding)
        href = url(root, "report", snapshot=name, persona=persona, scope=f["device"], module=f["module"], identity=f["identity"], view="all")
        control = (f'<button type="button" class="quiet inspect-trigger" data-inspect data-inspect-url="{endpoint}">Compare settings</button>'
                   f'<noscript><a href="{href}">Captured settings</a></noscript>')
        action_label = short_action[state]
        if f["review_candidate"]:
            action_label = {"higher_scope_differs": "Keep: higher scope differs",
                            "verification_required": "Verify before removal",
                            "review_removal": "Matching fallback: review removal"}[f["removal"]]
        counts_for_row = f["assessment"]["counts"]
        evidence_line = ""
        if p["global_reference"] is not None:
            attention = " · ".join(f'{counts_for_row[key]} {label}' for key, label in
                (("different", "different"), ("unavailable", "unavailable"), ("conflict", "conflict"))
                if counts_for_row[key])
            evidence_line = " · " + e(attention) if attention else ""
        source = f["fallback"].get("source")
        fallback_summary = (e(source["kind"].title() + " / " + source["name"]) if source else '<span class="muted">Not established</span>')
        if f["fallback"]["status"] != "matching_fallback":
            fallback_summary += ' · ' + e(pretty(f["fallback"]["status"]))
        rows.append(override_card(f, label, state, next_step, action_label, control, root, name, persona, evidence_line, fallback_summary))
    cards_html = override_rows_html(rows)
    result_summary = '<div class="result-summary" role="group" aria-label="Comparison results">' + "".join(
        f'<span><strong>{counts[key]}</strong> {e(label)}</span>' for key, label in (
            ("identical", "Global matches"), ("nearest_match", "nearest-scope matches"), ("nearest_settings_match", "identity changes"), ("effective_match", "effective matches"),
            ("partial_match", "likely redundant"), ("different", "different"), ("omitted", "insufficient evidence"), ("no_global", "no Global profile"),
            ("protected", "protected"), ("global_unknown", "Global unavailable"),
            ("source_uncertain", "source conflict")) if counts[key]) + '</div>'
    diagnostics = workspace.vlan_summary(bundle)
    report = '<h3>VLAN evidence collection results (entire snapshot)</h3>' + table(
        ("Source", "Read outcomes"), [tr(e(label), e(", ".join(f"{key}: {value}" for key, value in diagnostics[key].items()) or "No observations"))
         for key, label in (("individual_vlan_reads", "Individual VLAN API"), ("switch_cli", "Switch show vlan"),
                            ("monitoring", "Switch monitoring"), ("recovered_values", "Recovered field values"),
                            ("remaining_fields", "Unresolved field occurrences"))] +
        [tr(e(field), e(", ".join(f"{key}: {value}" for key, value in outcomes.items())))
         for field, outcomes in sorted(diagnostics["feature_cli"].items())])
    params = {"snapshot": name, "persona": persona, "device": device, "module": module,
              "result": result, "readiness": readiness, "q": search}
    total = selected["total"]
    first, last = (offset + 1, offset + len(rows)) if rows else (0, 0)
    paging = f'<p class="filter-hint">Showing {first}–{last} of {total} matching local definitions.</p>'
    if offset:
        paging += f'<a class="button" href="{url(root, "overrides", **params, offset=max(0, offset-100))}">Previous batch</a> '
    if selected["truncated"]:
        paging += f'<a class="button" href="{url(root, "overrides", **params, offset=offset+100)}">Next batch</a>'
    if offset >= total and offset:
        paging += f'<a class="button" href="{url(root, "overrides", **params)}">Return to first batch</a>'
    body = (intro("Device overrides", "Compare local settings with Global and observed inheritance.", picker)
            + data_notes("Matching Global does not establish removal readiness. Review actual inheritance before removing local settings.",
                         "Read-only workspace — copy remediation steps; live push disabled.")
            + '<section class="worklist"><div class="worklist-controls">' + filters.replace('class="filter-bar"', 'class="filter-bar compact-toolbar"', 1) + '</div>'
            + '<div class="worklist-summary"><h2>Device-local configuration</h2></div>'
            + paging
            + '<div class="override-cards" data-override-cards>' + cards_html + '</div>'
            + f'<p class="filter-hint">{len(missing)} device/module reads unavailable. VLAN 1 is protected; device-only interfaces are excluded. Review only.</p></section>'
            + '<details><summary>Comparison counts and evidence</summary>'
            + '<div class="compact-review-summary" role="group" aria-label="Removal readiness">' + " · ".join(
                f'<span><strong>{readiness_counts[key]}</strong> {e(label)}</span>' for key, label in REMOVAL_FILTERS.items() if readiness_counts[key]) + '</div>'
            + result_summary
            + '<p>Matching Global does not establish removal readiness. Review actual inheritance before removing local settings.</p>' + report + '</details>')
    return page("Device overrides", body, workspace.nav(name))
