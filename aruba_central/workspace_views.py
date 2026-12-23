"""Task-oriented workspace screens. Analysis and write eligibility are unchanged."""
import json
import re
from collections import Counter
from urllib.parse import urlencode

from .workspace_ui import (e, page, intro, metrics, snapshot_picker, module_label,
                          persona_label, pretty, status, badge, raw, table, tr, profile_state_label,
                          inspect, diff_table, inline_diff, property_table, RECORD_TEXT_JS, copy_button,
                          finding_actions, remediation_text, READ_ONLY_NOTE, data_notes)


def load(workspace, query, title, route, *, presets=True, include_fingerprint=False):
    from .config_app import audit_files, snapshot_fingerprint
    root = "/" + workspace.token + "/"
    files = audit_files(workspace.directory)
    if not files:
        heading = {"Scopes": "Inventory", "Module coverage": "Coverage", "Consolidation advisor": "Consolidation",
                   "Configuration explorer": "Configuration", "Profile identities": "Similar profile names",
                   "Engineering review": "Engineering"}.get(title, title)
        return None, page(title, intro(heading)
                          + '<section class="empty"><h2>No snapshot to look at yet</h2><p>Collect one from Central first. '
                            'It only reads your configuration and stays on this computer.</p>'
                          + f'<a class="button primary" href="{root}">Collect a snapshot</a></section>', workspace.nav())
    name = query.get("snapshot", files[0].name)
    # Capture the file identity before reading. Compare validates it after rendering;
    # a different tab evicting this bundle from the one-entry cache is not a file change.
    fingerprint = snapshot_fingerprint(workspace.directory, name) if include_fingerprint else None
    bundle = workspace.reviewed_snapshot(name)
    picker = snapshot_picker(root, route, files, name, query=query)
    from .filter_presets import contextual_saved_views
    try:
        if presets:
            picker += contextual_saved_views(workspace, root, name, bundle, route, query)
    except ValueError:
        pass  # An invalid preset selection must not change the existing page behavior.
    if bundle.get("collection_checkpoint", {}).get("mixed_capture_times"):
        picker += '<p class="note">Resumed collection: some scope evidence predates the final capture. Do not use this snapshot to verify remediation.</p>'
    loaded = (root, name, bundle, picker)
    return (loaded + (fingerprint,) if include_fingerprint else loaded), None


def read_only_view_binding(workspace, name, fingerprint):
    """Tie table history to the loaded file, not to whichever tab most recently opened a capture."""
    from .config_app import snapshot_fingerprint
    from .review_dispositions import digest
    if snapshot_fingerprint(workspace.directory, name) != fingerprint:
        raise ValueError("Snapshot changed; reopen the worklist")
    return digest(fingerprint)


def url(root, route, **query):
    return e(root + route + "?" + urlencode(query))


def title_profile(identity, body):
    name = body.get("name") if isinstance(body, dict) else None
    if name and str(name) != str(identity):
        return f"{identity} · {name}"
    return str(identity)


def select(name, values, selected="", label=None):
    return f'<label>{e(label or pretty(name))}<select name="{e(name)}" id="{e(name)}">' + "".join(
        f'<option value="{e(key)}"{" selected" if key == selected else ""}>{e(value)}</option>'
        for key, value in values) + '</select></label>'


def scope_filter_form(root, route, snapshot, bundle, persona, fields, submit="Apply filters", extra_fields=(), *, secondary_fields=(), secondary_label="Additional filters"):
    """Single GET form; dependent selectors change locally with device function."""
    options_by_persona = {}
    for function, entry in sorted(bundle["results"].items()):
        options_by_persona[function] = {name: choices(entry) for name, _, _, choices in fields}
    controls = select("persona", [(p, persona_label(p)) for p in options_by_persona], persona, "Device function")
    secondary = []
    secondary_open = False
    for name, label, selected, _ in fields:
        field = select(name, options_by_persona[persona][name], selected, label)
        if name in secondary_fields:
            secondary.append(field)
            secondary_open = secondary_open or bool(selected)
        else:
            controls += field
    fixed = {}
    for name, label, selected, choices in extra_fields:
        # A workbench's fixed mode is navigation context, not an editable filter.
        if name == "mode" and len(choices) == 1 and str(choices[0][0]) == str(selected):
            fixed[name] = selected
            controls += f'<input type="hidden" name="{e(name)}" value="{e(selected)}">'
        else:
            controls += select(name, choices, selected, label)
    if secondary:
        controls += ('<details class="secondary-review-filters"' + (" open" if secondary_open else "")
                     + '><summary>' + e(secondary_label) + '</summary><div class="filter-bar">'
                     + "".join(secondary) + '</div></details>')
    return (f'<form class="filter-bar" method="get" action="{e(root + route)}" data-scope-filters="{e(json.dumps(options_by_persona))}">'
            f'<input type="hidden" name="snapshot" value="{e(snapshot)}">' + controls
            + f'<button type="submit">{e(submit)}</button>'
            + f'<a class="button reset-link" href="{url(root, route, snapshot=snapshot, **fixed)}">Reset</a></form>')


def device_options(entry, placeholder="All devices"):
    return [("", placeholder)] + sorted(
        [(s["id"], s.get("name") or s["id"]) for s in entry["scopes"] if s["kind"] == "device"],
        key=lambda pair: pair[1].casefold())


def module_options(entry, placeholder="All modules", comparable=False):
    return [("", placeholder)] + sorted(
        [(m, module_label(m)) for m, data in entry["modules"].items()
         if not comparable or not data.get("device_scope_only")], key=lambda pair: pair[1].casefold())


def list_items(values, ordered=False):
    tag = "ol" if ordered else "ul"
    return f"<{tag}>" + "".join(f"<li>{e(v)}</li>" for v in values) + f"</{tag}>" if values else '<p class="muted">None observed.</p>'


# User-facing labels describe evidence and intent, not internal action codes.
ACTION_GUIDE = {
    "remove_override": ("Matches Global or nearest scope", "Local settings match Global or an observed nearest definition. Removal preview requires matching fallbacks for every source.", "Review actual inheritance before removing."),
    "promote_local": ("Repeated local profiles", "The same profile identity and settings occur at multiple scopes. Consider a common higher scope or a Library assignment.", "Choose where the shared configuration belongs."),
    "reuse_library": ("Matches Library", "An existing Library profile has the same identity and settings. Reuse it instead of maintaining another copy, if assignment and inheritance allow.", "Review assignment and removal of local copies."),
    "create_library": ("Optional Library placement", "A local definition could be reusable, but repeated use has not been established. Keeping it local may be appropriate.", "Leave local unless there is a reason to reuse it."),
    "conflict": ("Different definitions", "The same profile identity has different settings in the captured configuration. The difference may be intentional.", "Compare settings and retain intentional exceptions."),
    "default_review": ("VLAN settings to verify", "The VLAN comparison includes omitted fields, possible defaults or Layer 3 indicators. Equal network behavior is not established.", "Verify the differences before considering removal."),
    "unassigned_library": ("No assignment observed", "The captured assignment records contain no matching entry. This does not prove the profile is unused or safe to delete.", "Check references and intended future use; retain by default."),
}
OPPORTUNITIES = ("remove_override", "promote_local", "reuse_library")
SHORT_REASON = {
    "remove_override": "Global or nearest-scope match",
    "promote_local": "Identical settings at multiple scopes",
    "reuse_library": "Exact match with an existing profile",
    "create_library": "Reuse not established",
    "conflict": "Same identity, different settings",
    "default_review": "Defaults, omitted fields or Layer 3 state",
    "unassigned_library": "Assignment coverage not verified",
}
ASSESSMENT_LABELS = {
    "documented_default_candidate": "May equal documented default",
    "verify_multicast_default": "Verify multicast snooping behavior on this firmware",
    "verify_l3_state": "Check whether a routed VLAN interface exists",
    "unresolved_alias": "Check alternate API field",
    "unresolved_omission": "Meaning of omitted field not established",
    "explicit_difference": "Explicit setting difference",
}


def vlan_explanation(local, reference, effective=None, evidence=None):
    from .central_tool import comparison_fields
    from .workspace_ui import setting_value
    if local is None or reference is None:
        return ""
    if evidence is not None:
        local = evidence["local"]
        effective = evidence["comparison"]
    assessment = comparison_fields(effective, reference, vlan=True,
                                   conflicts=(evidence or {}).get("conflicts", ()), saved=local)
    comparisons = assessment["rows"]
    def observed_cell(body, path, source_key):
        value = body
        for key in path:
            if isinstance(value, dict) and key in value:
                value = value[key]
            elif isinstance(value, list) and isinstance(key, int) and 0 <= key < len(value):
                value = value[key]
            else:
                if (source_key == "comparison" and path[0] in ("igmp", "mld")
                        and (evidence or {}).get("feature_status", {}).get(path[0]) == "no_multicast_interfaces"):
                    return '<span class="muted">Unavailable</span><small>Layer 2 snooping not reported by Central</small>'
                return '<span class="muted">Not returned</span>' if source_key == "local" else '<span class="muted">Unavailable</span>'
        source = (evidence or {}).get('sources', {}).get(source_key + '.' + '.'.join(map(str, path)))
        if source is None and source_key == 'comparison':
            source = (evidence or {}).get('sources', {}).get('effective.' + '.'.join(map(str, path)))
        if isinstance(value, dict) and set(value) in ({"enable"}, {"snooping"}) and type(next(iter(value.values()))) is bool:
            value = next(iter(value.values()))
        if type(value) is bool:
            display = "Enabled" if value else "Disabled"
        elif value is None:
            display = "Unavailable"
        elif isinstance(value, str):
            display = value
        else:
            return setting_value(value) + (f'<small>{e(source)}</small>' if source else '')
        return e(display) + (f'<small>{e(source)}</small>' if source else '')
    def result_for(d):
        return {
            "matching": ("matching", "Match", "Observed value matches reference"),
            "different": ("different", "Different", "Observed value differs from reference"),
            "unavailable": ("unavailable", "Unavailable", "Cannot compare: value unavailable"),
            "conflict": ("conflict", "Conflict", "Check conflicting observations"),
        }[d["state"]]
    conflict = ('<p class="note">Conflicting observations: ' + e(', '.join(evidence['conflicts'])) + '. Resolve before changing configuration.</p>') if evidence and evidence['conflicts'] else ''
    labels = {"vlan": "VLAN ID", "name": "Name", "enable": "Administrative state",
              "voice-enable": "Voice VLAN", "igmp": "IGMP snooping", "mld": "MLD snooping",
              "dhcpv4-snooping": "DHCPv4 snooping", "dhcpv6-snooping": "DHCPv6 snooping",
              "is-l3-vlan": "Layer 3 VLAN"}
    def field_label(path):
        if len(path) == 1 or (len(path) == 2 and path[0] in labels and path[1] in ("enable", "snooping")):
            return labels.get(path[0], pretty(path[0]))
        return ".".join(map(str, path))
    rows = []
    unavailable_rows = []
    context_rows = []
    counts = assessment["counts"]
    priority = {"different": 0, "conflict": 1, "matching": 2, "unavailable": 3}
    ordered = sorted(comparisons, key=lambda d: (
        priority[result_for(d)[0]], list(labels).index(d["path"][0]) if d["path"][0] in labels else len(labels),
        tuple(map(str, d["path"]))))
    for d in ordered:
        kind, label, explanation = result_for(d)
        tone = {"matching": "good", "different": "warn", "conflict": "warn", "unavailable": "neutral"}[kind]
        result = f'<span class="tag {tone}" title="{e(explanation)}">{e(label)}</span>'
        # Operational context does not count toward comparable configuration.
        target = context_rows if d["path"][0] in ("vlan", "is-l3-vlan") else unavailable_rows if kind == "unavailable" else rows
        target.append(tr(e(field_label(d["path"])), observed_cell(local, d["path"], "local"),
                         observed_cell(effective, d["path"], "comparison"), observed_cell(reference, d["path"], "reference"),
                         result, attrs=f' data-comparison="{kind}"'))
    summary = '<div class="comparison-summary" aria-label="Comparison summary">' + "".join(
        badge(f"{counts[kind]} {label}", tone) for kind, label, tone in (
            ("different", "different", "warn"), ("conflict", "conflicting", "warn"),
            ("matching", "matching", "good"), ("unavailable", "unavailable", "neutral")) if counts[kind]) + '</div>'
    headers = ("Setting", "Saved locally", "Effective at source", "Global / reference", "Result")
    main = table(headers, rows, style="comparison-table") if rows else '<p class="empty">No verified configuration values to compare.</p>'
    gaps = (f'<details class="comparison-gaps"{" open" if not rows else ""}><summary>{len(unavailable_rows)} unavailable settings</summary>'
            + table(headers, unavailable_rows, style="comparison-table")
            + '<p class="note">Unavailable fields remain unverified; they are not assumed equal or disabled.</p></details>') if unavailable_rows else ""
    context = ('<details><summary>VLAN identity and operational context</summary>'
               + table(headers, context_rows, style="comparison-table") + '</details>') if context_rows else ""
    return summary + main + gaps + context + conflict + '<p class="note">Not returned: the saved local field was omitted. A named switch source indicates device evidence; otherwise the value is from Central configuration, not a live switch CLI measurement.</p>'


def vlan_instance_context(bundle, persona, sources, identity):
    """Keep instance-specific observations distinct from collection bodies."""
    evidence = bundle.get("vlan_instance_details", {}).get(persona, {})
    rows = []
    for source in sources:
        if source["kind"] != "device":
            continue
        details = evidence.get(source["scope"], {}).get(identity, {})
        for kind in ("local", "effective"):
            result = details.get(kind)
            if result is None:
                continue
            profile = result.get("profile", {})
            def value(key):
                return e(json.dumps(profile[key], ensure_ascii=False)) if key in profile else (
                    '<span class="muted">Not returned</span>' if result["status"] == "observed" else
                    '<span class="muted">Unavailable</span>')
            label = {"observed": "Read by ID", "source_unverified": "Local source not confirmed",
                     "request_rejected": "Request rejected", "permission_denied": "Access denied",
                     "schema_unresolved": "Response format not recognized", "read_failed": "Read failed"}.get(result["status"], pretty(result["status"]))
            rows.append(tr(e(source["name"]), "Saved locally" if kind == "local" else "Effective", value("name"), value("enable"),
                           e(label) + (f' (HTTP {e(result["http_error"])})' if "http_error" in result else ""),
                           raw(result, "Response")))
    if not rows:
        return '<p class="note">No targeted VLAN read by ID captured. Refresh to check omitted name or administrative state, if applicable.</p>'
    return ('<h3>Targeted VLAN reads by ID</h3>'
            + table(("Switch", "View", "VLAN name", "Administrative enable", "Read result", "Evidence"), rows)
            + '<p class="note">These are independent Central responses. If the values differ from the collection, review the discrepancy; the original snapshot and comparison are not overwritten. If both omit a field, its configured value is still unverified.</p>')


def operational_vlan_context(bundle, persona, sources, identity):
    from .central_tool import configuration_operational_vlan
    states = {"not_collected": "Not collected in this snapshot",
              "not_observed": "VLAN not observed in monitoring response",
              "permission_denied": "Monitoring access denied",
              "identity_unresolved": "Switch or VLAN identity could not be resolved",
              "request_rejected": "Monitoring request rejected",
              "monitoring_read_failed": "Monitoring read failed",
              "schema_unresolved": "Monitoring response not recognized"}
    observations = [(s["name"], configuration_operational_vlan(bundle, persona, s["scope"], identity))
                    for s in sources if s["kind"] == "device"]
    if not observations:
        return '<h3>Operational VLAN evidence</h3><p class="muted">No device source selected for operational comparison.</p>'
    rows = []
    for name, evidence in observations:
        fields = evidence.get("fields", {})
        def cell(key):
            if key not in fields:
                return '<span class="muted">Not returned</span>' if evidence["status"] == "observed" else '<span class="muted">Unavailable</span>'
            return e(fields[key]) if isinstance(fields[key], str) else e(json.dumps(fields[key], ensure_ascii=False))
        state = "Observed VLAN" if evidence["status"] == "observed" else states.get(evidence["status"], pretty(evidence["status"]))
        if evidence.get("may_be_truncated"):
            state += " (response may be incomplete)"
        rows.append(tr(e(name), cell("name"), cell("status"), cell("taggedPorts"), cell("untaggedPorts"),
                       e(state) + (f'<small>{e(evidence["captured_at"])}</small>' if evidence.get("captured_at") else "")))
    return ('<h3>Operational VLAN evidence</h3>'
            + table(("Switch", "Reported VLAN name", "Reported status", "Tagged ports", "Untagged ports", "Monitoring result"), rows)
            + '<p class="note">This is captured switch monitoring data, not a live CLI check. Reported status is not the same field as configured enable. It does not establish default semantics, multicast behavior or safe removal.</p>')


def enrich_advisor_findings(workspace,bundle,findings):
    from .bulk_review import source_recipient_evidence, source_recipient_index
    recipient_indexes = {}
    for finding in findings:
        persona = finding["persona"]
        entry = bundle["results"].get(persona)
        if entry:
            if persona not in recipient_indexes:
                recipient_indexes[persona] = source_recipient_index(entry)
            finding["recipient_evidence"] = source_recipient_evidence(entry, finding["sources"], index=recipient_indexes[persona])
        else:
            finding["recipient_evidence"] = {"known": [], "unknown": []}
    from .optimization_dependencies import attach_dependency_review
    attach_dependency_review(findings, workspace.advanced_snapshot(bundle)["references"])
    return findings


ADVISOR_EXPORT_BATCH_SIZE = 16


def advisor_export_evidence(workspace, query):
    """Return full private evidence for exact selectable IDs in one bound capture."""
    from .review_dispositions import snapshot_binding

    fields = set(query)
    batch = fields == {"snapshot", "groups", "binding"}
    if batch:
        ids = query["groups"].split(",", ADVISOR_EXPORT_BATCH_SIZE)
        if (len(ids) > ADVISOR_EXPORT_BATCH_SIZE or len(set(ids)) != len(ids)
                or any(not re.fullmatch(r"[a-f0-9]{24}", identity) for identity in ids)):
            raise ValueError("Invalid advisor export selection")
    elif fields == {"snapshot", "group", "binding"}:
        ids = [query["group"]]
    else:
        raise ValueError("Invalid advisor export selector")

    name = query["snapshot"]
    bundle = workspace.reviewed_snapshot(name)
    if snapshot_binding(workspace, name, bundle) != query["binding"]:
        raise ValueError("Snapshot changed; reopen advisor")
    requested, selected = set(ids), {}
    for finding in workspace.consolidation_snapshot(bundle):
        identity = finding["id"]
        if identity in requested and finding["action"] in OPPORTUNITIES and finding["preview_selectable"]:
            if identity in selected:
                raise ValueError("Ambiguous advisor finding")
            selected[identity] = dict(finding)
    if len(selected) != len(ids):
        raise ValueError("Unknown or blocked advisor finding")
    findings = [selected[identity] for identity in ids]
    enrich_advisor_findings(workspace, bundle, findings)
    if snapshot_binding(workspace, name, bundle) != query["binding"]:
        raise ValueError("Snapshot changed during advisor export")
    return findings if batch else findings[0]


def advisor_preview_payload(finding):
    """Keep exact gate inputs and summary counts, not repeated raw evidence."""
    fields=("id","identity","module","persona","action","target","sources","observed_devices",
            "placement_options","fallbacks","recipient_evidence","steps","blockers")
    payload={k:finding[k] for k in fields}
    evidence=finding["dependency_review"]
    dependencies=[]
    seen=set()
    for ref in evidence["dependencies"]:
        if (ref["status"] not in ("observed","definition_observed") or ref["target"] is None
                or ref.get("source_view") not in ("effective","library")
                or ref["source_module"]!=finding["module"] or ref["source"]!=finding["identity"]):
            continue
        key=(ref["persona"],ref["target_module"],ref["target"])
        if key not in seen:
            seen.add(key)
            dependencies.append(ref)
    payload["dependency_review"]={"dependencies":dependencies}
    payload["dependency_counts"]={
        "other":sum(len(evidence[k]) for k in ("other_function_consumers","other_function_dependencies","other_function_unresolved_targets")),
        "gaps":len(evidence["unqualified_edges"])+len(evidence["unresolved_target_observations"]),
        "nac":sum(r.get("source_evidence")=="nac_enforcement" for r in evidence["other_function_consumers"])}
    return payload


def advisor_view(workspace, query):
    loaded, empty = load(workspace, query, "Consolidation advisor", "advisor")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    from .review_dispositions import snapshot_binding
    binding = snapshot_binding(workspace, name, bundle)
    findings = [dict(f) for f in workspace.consolidation_snapshot(bundle)]
    if query.get("group"):
        findings = [f for f in findings if f["id"] == query["group"]]
    # Exact deep links from the device override inspector preserve the full group.
    scope_filter, identity_filter = query.get("scope"), query.get("identity")
    if scope_filter and identity_filter:
        findings = [f for f in findings if f["action"] == "remove_override"
                    and f["persona"] == query.get("persona") and f["module"] == query.get("module")
                    and f["identity"] == identity_filter and any(s["scope"] == scope_filter for s in f["sources"])]
    detail_only = query.get("detail") == "1"
    if detail_only and (not query.get("group") or len(findings) != 1 or query.get("binding") != binding):
        raise ValueError("Finding or snapshot changed; reopen the worklist")
    render_details = detail_only or bool(query.get("group") or (scope_filter and identity_filter))
    enrich_advisor_findings(workspace,bundle,findings)
    short = {"remove_override": "Matches Global / nearest scope", "promote_local": "Repeated local profiles",
             "reuse_library": "Matches Library", "create_library": "Optional reuse",
             "conflict": "Different definitions", "default_review": "Verify VLAN settings",
             "unassigned_library": "No assignment observed"}
    counts = Counter(f["action"] for f in findings)
    recommendation_options = [
        ("opportunities", f"Consolidation opportunities ({sum(counts[k] for k in OPPORTUNITIES)})"),
        ("review", f"Settings to review ({counts['conflict'] + counts['default_review']})"),
        ("optional", f"Optional Library review ({counts['create_library'] + counts['unassigned_library']})"),
        ("", f"All findings ({len(findings)})")] + [(k, f"{v[0]} ({counts[k]})") for k, v in ACTION_GUIDE.items()]
    selected_recommendation = query.get("finding", "opportunities")
    if selected_recommendation not in dict(recommendation_options):
        selected_recommendation = "opportunities"
    rows = []
    for f in findings:
        action = f["action"]
        sources = f["sources"]
        observed = f["observed_devices"]
        profile = title_profile(f["identity"], f["local"] or f["reference"])
        names = ", ".join(s["name"] for s in sources[:2])
        if len(sources) > 2:
            names += f" +{len(sources)-2}"
        summary = f'<strong>{e(profile)}</strong><span class="row-context">{e(module_label(f["module"]))} / {e(persona_label(f["persona"]))}</span>'
        if f.get("local") is not None or f.get("reference") is not None:
            summary += '<div class="inline-compare">' + inline_diff(f.get("differences"), "Local / override", "Parent / target") + '</div>'
        placement_labels = {"remove_override": "Check inherited source", "promote_local": "Review placement",
                            "reuse_library": "Reuse Library", "create_library": "Keep local",
                            "conflict": "Compare variants", "default_review": "Verify settings",
                            "unassigned_library": "Retain profile"}
        placement = e(placement_labels[action])
        if action == "remove_override" and f["preview_selectable"]:
            source_names = sorted({x["source"]["name"] for x in f["fallbacks"] if x.get("source")})
            if source_names:
                placement = e(source_names[0]) + (f'<small>+{len(source_names)-1} sources</small>' if len(source_names)>1 else "")
        if f.get("individual_conflicts") or f.get("blocked_destinations"):
            placement = "Review conflicts"
        if f.get("protected_svi_review"):
            placement = "Retain routed VLAN"
        if action == "promote_local" and f["preview_selectable"]:
            choices = [("", "Choose destination for review")]
            if not any(d["destination"] == "library" for d in f.get("blocked_destinations", [])):
                choices.append(("library", "Library / exact source scopes"))
            choices += [(p["scope"], f'{pretty(p["kind"])} / {p["name"]} (+{len(p["additional_devices"])} extra, {len(p["additional_not_confirmed_matching"])} not confirmed matching, {len(p["unknown_membership"])} unknown)')
                        for p in f["placement_options"]]
            placement = '<select class="destination" aria-label="Proposed destination">' + "".join(
                f'<option value="{e(key)}">{e(value)}</option>' for key, value in choices) + '</select>'
        if render_details:
            source_table = table(("Scope", "Type", "Finding"), [tr(e(s["name"]), e(pretty(s["kind"])), e(profile_state_label(s["status"]))) for s in sources]) if sources else '<p class="muted">Library definition.</p>'
            device_rows = [tr(e(d["name"]), status(k)) for k in ("matching", "different", "absent", "unknown") for d in observed.get(k, [])]
            scope_rows = [tr(e(s["name"]), e(pretty(s["kind"])), status(s["effective"])) for s in f["scope_references"]]
            placement_rows = [tr(e(p["name"]), e(pretty(p["kind"])), str(len(p["intended_devices"])),
                               str(len(p["additional_devices"])), str(len(p["additional_not_confirmed_matching"])), str(len(p["unknown_membership"])), status(p["effective"]))
                              for p in f["placement_options"]]
            reference_label = "Library" if action == "reuse_library" else "Nearest inherited" if action == "remove_override" and f["preview_selectable"] else "Global" if action in ("remove_override", "default_review") else "Reference"
            comparison = ""
            if action == "default_review":
                from .central_tool import vlan_comparison_evidence
                sections = []
                for source in sources:
                    if source["kind"] != "device":
                        continue
                    row = {"identity": f["identity"], "local": f["local"], "effective": f["local"],
                           "global_reference": f["reference"]}
                    evidence = vlan_comparison_evidence(bundle, f["persona"], source["scope"], row)
                    sections.append(f'<h3>{e(source["name"])}</h3>' + vlan_explanation(f["local"], f["reference"], f["local"], evidence))
                comparison = "".join(sections) or vlan_explanation(f["local"], f["reference"], f["local"])
            if not comparison:
                comparison = diff_table(f["differences"], "Local", reference_label)
            fallback_html = ""
            if f["fallbacks"]:
                fallback_html = '<h3>Expected inherited definition for each source</h3>' + table(("Source", "Nearest observed scope", "Result", "Blockers"), [tr(e(x["name"]), e((x.get("source") or {}).get("name", "Unavailable")), e(pretty(x["status"])), list_items(x["blockers"])) for x in f["fallbacks"]])
                for x in f["fallbacks"]:
                    if x.get("source"):
                        fallback_html += '<h4>' + e(x["name"]) + '</h4>' + diff_table(x.get("differences"), "Local", "Nearest higher scope")
                    for conflict in x.get("individual_conflicts", []):
                        fallback_html += '<h4>Conflicting individual evidence</h4><p>' + e(
                            str(conflict["scope"]) + " / " + str(conflict["identity"]) + " / " + conflict["view"]) + '</p>'
                        fallback_html += diff_table(conflict["differences"], "Collection", "Individual read")
            for conflict in f.get("individual_conflicts", []):
                fallback_html += '<h4>Conflicting individual evidence</h4><p>' + e(
                    str(conflict["persona"]) + " / " + str(conflict["scope"]) + " / " + conflict["view"]) + '</p>'
                fallback_html += diff_table(conflict["differences"], "Collection", "Individual read")
            for blocked in f.get("blocked_destinations", []):
                fallback_html += '<h4>Blocked destination: ' + e(blocked["name"]) + '</h4>'
                for conflict in blocked["individual_conflicts"]:
                    fallback_html += '<p>' + e(conflict["view"] + " / " + pretty(conflict["collection_presence"])) + '</p>'
                    fallback_html += diff_table(conflict["differences"], "Collection", "Individual read")
                for conflict in blocked.get("existing_definition_conflicts", []):
                    fallback_html += '<p>Existing definition must be retained: ' + e(conflict["existing_identity"]) + ' → proposed ' + e(conflict["proposed_identity"]) + ' · ' + e(pretty(conflict.get("source_evidence", "collection"))) + ' evidence</p>'
                    fallback_html += diff_table(conflict["differences"], "Existing committed definition", "Proposed definition")
            dep = f["dependency_review"]
            dependency_rows = []
            for key, label in (("consumers", "Consumer"), ("dependencies", "Prerequisite"), ("unresolved_target_observations", "Unresolved target")):
                for ref in dep[key]:
                    dependency_rows.append(tr(e(label), e(ref["device"]), e(ref["source_module"] + " / " + str(ref["source"])),
                                              e(ref["target_module"] + " / " + str(ref["target"] or "Unknown")),
                                              badge(pretty(ref["status"]))))
            other_rows = []
            for key, label in (("other_function_consumers", "Same-name consumer"), ("other_function_dependencies", "Same-name prerequisite"),
                               ("other_function_unresolved_targets", "Unresolved target")):
                for ref in dep.get(key, []):
                    other_rows.append(tr(e(label), e(persona_label(ref["persona"])), e(ref["device"]),
                                         e(ref["source_module"] + " / " + str(ref["source"])),
                                         e(ref["target_module"] + " / " + str(ref["target"] or "Unknown")), badge(pretty(ref["status"]))))
            cross_context = ('<details><summary>Other device functions: ' + str(len(other_rows)) +
                             ' potential dependency observations</summary><p>Especially relevant for Library destinations. These are same-name or unresolved references, not proven consumers of this definition. They do not determine dependency order.</p>'
                             + table(("Relationship", "Function", "Scope", "Source", "Target", "Evidence"), other_rows, search=True) + '</details>') if other_rows else ""
            dependency_html = ('<p>' + str(dep["observed_consumer_devices"])
                               + ' effective consumer device/function pairs; ' + str(len(dep["unqualified_edges"]))
                               + ' unqualified edges; ' + str(len(dep["unresolved_target_observations"]))
                               + ' unresolved target observations. Same-name references may belong to another scope; no complete dependency claim.</p>'
                               + table(("Relationship", "Scope", "Source", "Target", "Evidence"), dependency_rows, search=True)
                               + cross_context
                               + f'<p><a href="{url(root, "impact", snapshot=name, module=f["module"], identity=f["identity"])}">Trace direct and transitive impact</a></p>')
            from .destination_review import destination_options_review
            compatibility=destination_options_review(bundle,f)
            compatibility_html=""
            if compatibility["options"]:
                compatibility_html='<p>Review prerequisites in each proposed destination and its captured recipients. Missing Library definitions, effective target discrepancies and uncertain membership are separate observations. This is not a deployment simulation.</p>'
                compatibility_html+=table(("Destination","Contexts","Prerequisite observations","Review examples"),[
                    tr(e(option["label"]),str(option["contexts"]),
                       '<br>'.join(e(pretty(key))+": "+str(n) for key,n in sorted(option["counts"].items())) or "No explicit references extracted",
                       '<br>'.join(e(row["target_module"]+" / "+str(row["target"] or "Unqualified"))+'<small>'+e(row["persona"]+" / "+(row["scope"] or "Library")+" · "+pretty(row["status"]))+'</small>' for row in option["examples"])
                       + ('<small>'+str(option["additional_examples"])+' additional observations</small>' if option["additional_examples"] else "")
                       + ('<small>Reference limit reached</small>' if option["truncated"] else ""))
                    for option in compatibility["options"]])
                if compatibility["truncated"]:
                    compatibility_html+='<p class="note">Destination preview limit reached; the reconstructed selected plan includes its own prerequisite review.</p>'
            svi = f.get("protected_svi_review")
            svi_html = ""
            if svi:
                svi_html = '<p>Keep the VLAN and its routed interface configuration. The captured SVI bodies are not transferable policy; routing behavior and dependency safety are unverified.</p>'
                svi_html += '<p>' + str(svi["known_recipients"]) + ' known recipients; ' + str(len(svi["unknown_membership"])) + ' unknown membership observations; ' + str(svi["observed_effective_body_variants"]) + ' distinct observed SVI bodies.</p>'
                positives = svi.get("positive_scope_observations", [])
                if positives:
                    svi_html += '<h4>Independent SVI identities</h4><p>Positive SVI evidence is protected even when the Layer 2 association flag is false or omitted.</p>' + table(
                        ("Scope", "Positive observations"), [tr(e(row["name"]), e(", ".join(pretty(value) for value in row["evidence"]))) for row in positives])
                svi_html += table(("Device", "Committed SVI", "Effective SVI", "Monitoring", "Private evidence"), [
                    tr(e(d["name"]), e(pretty(d["local"]["status"])), e(pretty(d["effective"]["status"])),
                       e(pretty(d["monitoring_status"])), inspect(d["name"], raw(d), "Inspect SVI"))
                    for d in svi["devices"]], search=True)
            details = (
                f'<div class="review-decision"><div><strong>{e(f["target"] if action == "remove_override" or svi else ACTION_GUIDE[action][2])}</strong><p>{e("Inspection only. No migration preview is available for the protected VLAN." if svi else ACTION_GUIDE[action][1])}</p></div></div>'
                + '<div class="advisor-inspector-summary">' + badge("Review only", "neutral")
                + '<span>' + str(len(sources)) + ' source scopes</span><span>' + str(len(f["blockers"])) + ' validation requirements</span></div>'
                + ('<details class="evidence-disclosure" open><summary>Protected Layer 3 association</summary>' + svi_html + '</details>' if svi_html else "")
                + (f'<details class="evidence-disclosure"{" open" if f.get("individual_conflicts") or f.get("blocked_destinations") else ""}><summary>Inheritance and conflicts</summary>' + fallback_html + '</details>' if fallback_html else "")
                + '<details class="evidence-disclosure" open><summary>Configuration comparison</summary>' + comparison + '</details>'
                + '<details class="evidence-disclosure"><summary>Dependencies and impact</summary>' + dependency_html + '</details>'
                + ('<details class="evidence-disclosure"><summary>Destination prerequisite compatibility</summary>'+compatibility_html+'</details>' if compatibility_html else "")
                + ('<details class="evidence-disclosure"><summary>Destination impact</summary>' + table(("Destination", "Type", "Intended", "Additional", "Additional not confirmed matching", "Unknown", "Current"), placement_rows) + '</details>' if placement_rows else "")
                + ('<details class="evidence-disclosure" open><summary>Proposed workflow</summary>' + list_items(f["steps"], ordered=True) + '</details>' if not svi else '')
                + '<details class="evidence-disclosure" open><summary>Validation required</summary>' + list_items(f["blockers"]) + '</details>'
                + '<details><summary>Affected scopes and devices</summary>' + source_table
                + ('<h3>Observed device configuration</h3>' + table(("Device", "Profile state"), device_rows) if device_rows else "")
                + ('<h3>Higher-scope configuration</h3>' + table(("Scope", "Type", "Effective body"), scope_rows) if scope_rows else "") + '</details>'
                + '<details><summary>Source evidence</summary>'
                + (vlan_instance_context(bundle, f["persona"], sources, f["identity"]) + operational_vlan_context(bundle, f["persona"], sources, f["identity"]) if f["module"] == "layer2-vlan" else "") + raw(f) + '</details>')
            if detail_only:
                return '<template data-advisor-evidence><div class="inspector-title"><h2>' + e(profile) + '</h2></div>' + details + '</template>'
            review_control = inspect(profile, details, "Review")
        else:
            endpoint = url(root, "advisor", snapshot=name, group=f["id"], detail="1", binding=binding)
            href = url(root, "advisor", snapshot=name, group=f["id"], finding=action)
            review_control = (f'<button class="quiet inspect-trigger" type="button" data-inspect data-inspect-url="{endpoint}">Review</button>'
                              f'<noscript><a href="{href}">Review</a></noscript>')
        copy_lines = [profile, module_label(f["module"]) + " / " + persona_label(f["persona"]),
                      ACTION_GUIDE.get(action, ("", "", ""))[2] or placement_labels.get(action, "Review finding")]
        if f.get("steps"):
            copy_lines.extend(f["steps"])
        if f.get("blockers"):
            copy_lines.extend("Validation: " + step for step in f["blockers"])
        review_control = finding_actions(review_control, copy_button(remediation_text(*copy_lines)))
        matching = len(observed.get("matching", []))
        unknown = len(observed.get("unknown", []))
        device_summary = f'<strong>{matching} / {sum(len(v) for v in observed.values())}</strong>' + (f' · {unknown} unknown' if unknown else "") if observed else '<span class="muted">Not assessed</span>'
        # Filter by row metadata; the inspector and plan payload are inert.
        selectable = action in OPPORTUNITIES and f["preview_selectable"]
        readiness = ("destination" if selectable and action == "promote_local" else
                     "selectable" if selectable else "blocked" if action in OPPORTUNITIES else "review")
        readiness_text = ("Protected SVI" if f.get("protected_svi_review") else
                          {"destination": "Select target", "selectable": "Preview available",
                           "blocked": "Preview blocked", "review": "Review only"}[readiness])
        # Inspection-only findings cannot enter selection() or preview export.
        # Keep only the fields required by the filtered CSV and row identity.
        plan = advisor_preview_payload(f) if selectable else {k: f[k] for k in ("id", "identity", "module", "persona", "action")}
        if not selectable:
            plan["sources"] = [{"name": source["name"]} for source in sources]
            plan["observed_counts"] = {key: len(values) for key, values in observed.items()}
        rows.append(tr(
            f'<input type="checkbox" class="choose" aria-label="Select {e(profile)}" data-plan="{e(json.dumps(plan, ensure_ascii=False))}"{" disabled" if not selectable else ""}>',
            summary, f'<strong title="{e(SHORT_REASON[action])}">{e(short[action])}</strong>'
            + ('<span class="row-context">' + e(readiness_text) + '</span>' if readiness != "selectable" else ''),
            f'<strong title="{e(names or "Library definition")}">{len(sources)}</strong>', placement, device_summary,
            review_control,
            attrs=f' data-readiness="{readiness}" data-source-count="{len(sources)}" data-action="{e(action)}" data-module="{e(f["module"])}" data-persona="{e(f["persona"])}" data-search="{e(profile+" "+str([s["name"] for s in sources]))}"'))
    # Shortcuts are views of the existing filter, not independent state.
    filters = (
        '<div class="advisor-filter-shell"><div class="filter-bar advisor-filters">'
        + select("finding-type", recommendation_options, selected_recommendation, "Recommendation")
        + '<label class="searchbox">Search<input id="search" type="search" placeholder="Profile or scope"></label>'
        + '<button id="advisor-filter-toggle" type="button" aria-expanded="false" aria-controls="advisor-extra-filters">Filters <span id="advisor-filter-count" hidden></span></button>'
        + '<button id="clear" type="button" class="quiet">Reset</button></div>'
        + '<div class="filter-bar advisor-extra-filters" id="advisor-extra-filters" hidden>'
        + select("module", [("", "All modules")] + [(m, module_label(m)) for m in sorted({f["module"] for f in findings})], label="Module")
        + select("persona", [("", "All functions")] + [(p, persona_label(p)) for p in sorted({f["persona"] for f in findings})], label="Device function")
        + select("readiness", [("", "All findings"), ("preview", "Preview candidates"), ("blocked", "Evidence blocks preview"), ("review", "Inspection only")], label="Review readiness")
        + select("advisor-sort", [("", "Default order"), ("copies", "Most local copies first")], label="Sort")
        + '</div></div>')
    listing = '<div id="advisor-table">' + table(("Select", "Profile", "Recommendation", "Local copies", "Target / action", "Matching devices", ""), rows, style="advisor-table", mobile_records=True) + '</div>'
    bar = ('<div class="selection-bar" id="advisor-selection" hidden><div><strong id="selected" aria-live="polite">0 selected</strong>'
           '<small id="hidden-selected" aria-live="polite"></small><small>Preview only · no Central writes</small></div><div class="selection-actions">'
           '<button id="clear-selection" type="button">Clear</button>'
           '<button id="open-preview" type="button" class="primary" disabled>Review selected</button></div></div>')
    dialog = ('<dialog id="plan-dialog" class="inspector" aria-labelledby="plan-title"><div class="inspector-head"><h2 id="plan-title">Selected change preview</h2>'
              '<button id="close-preview" type="button">Close</button></div><div class="plan-content">'
              '<p class="note">These steps are not executable API operations. All writes require separate qualification and approval.</p>'
              '<div id="preview"></div><button id="export-plan" type="button" class="primary" disabled>Export private preview JSON</button>'
              '</div></dialog>')
    return page("Consolidation advisor", intro("Consolidation", "Find duplicate configurations and review differences.", picker)
                + data_notes("Read-only workspace — copy remediation steps; live push disabled.")
                + '<section><div id="snapshot-label" hidden data-snapshot="' + e(name) + '" data-binding="' + e(binding) + '" data-export-endpoint="' + e(root+"advisor-plan") + '"></div>'
                + '<div class="advisor-head"><h2>Recommendations</h2></div>'
                + filters + '<div class="table-toolbar"><span id="visible-count" class="muted" aria-live="polite"></span>'
                '<div class="advisor-list-actions"><button id="select-visible" type="button" hidden title="Select preview-eligible recommendations across all filtered pages">Select eligible</button>'
                '<button id="advisor-export-csv" type="button" title="Export all recommendations matching the current filters, including other pages">Export CSV</button></div>'
                '<div><button id="advisor-prev" type="button">Previous</button> <span id="advisor-page" class="muted"></span> '
                '<button id="advisor-next" type="button">Next</button></div></div>'
                + listing + '<p id="advisor-empty" class="empty" hidden>No matching recommendations.</p></section>'
                + bar + dialog + '<script>' + ADVISOR_JS + '</script>', workspace.nav(name), ADVISOR_CSS)


ADVISOR_CSS = """
.advisor-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px}.advisor-head h2{margin:0}.advisor-head .muted{font-size:12px}
.advisor-filter-shell{margin-bottom:var(--space-content)}
.filter-bar.advisor-filters{display:grid;grid-template-columns:minmax(180px,1fr) minmax(0,1fr) auto auto;gap:12px;align-items:end}
.advisor-filters label,.advisor-filters select,.advisor-filters .searchbox{min-width:0;width:100%;max-width:none}
.advisor-filters select,.advisor-filters input{font-size:13px}.advisor-filters label{font-size:11px}
.advisor-extra-filters{margin-top:10px;padding:12px;border:1px solid var(--line);border-radius:var(--radius);background:var(--bg)}
.advisor-extra-filters label{font-size:11px}.advisor-extra-filters select{font-size:12px}
#advisor-filter-toggle[aria-expanded=true]{border-color:var(--accent);color:var(--accent)}
#advisor-filter-count{font-size:11px;border-radius:12px;background:var(--soft);padding:1px 6px;color:var(--accent)}
.advisor-list-actions{display:flex;gap:8px;flex-wrap:wrap}
@media(max-width:760px){.filter-bar.advisor-filters{grid-template-columns:repeat(2,minmax(0,1fr))}.advisor-filters .searchbox{grid-column:auto}}
@media(max-width:440px){.filter-bar.advisor-filters{grid-template-columns:1fr 1fr}.advisor-filters label{grid-column:span 2}.advisor-list-actions{gap:6px}}
.advisor-inspector-summary{display:flex;align-items:center;gap:12px;flex-wrap:wrap;color:var(--muted);font-size:12px;margin:8px 0 16px}
.evidence-disclosure{border:1px solid var(--line);border-radius:var(--radius);margin:10px 0;padding:10px 14px;background:var(--surface)}
.evidence-disclosure>summary{font-weight:650;cursor:pointer;color:var(--text);padding:4px 0;margin:0}
.evidence-disclosure[open]>summary{border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:12px}
.evidence-disclosure h3:first-of-type{font-size:14px}
.advisor-table{min-width:760px;table-layout:auto}.advisor-table td{padding:11px 12px;vertical-align:middle}.advisor-table td strong{font-size:13px}
.advisor-table td small{font-size:11px;line-height:1.35}.advisor-table td:nth-child(2){width:23%}.advisor-table td:nth-child(3){width:23%}.advisor-table td:nth-child(4){width:13%}
.advisor-table :is(td,th):last-child{position:sticky;right:0;background:var(--surface);z-index:1;min-width:76px;border-left:1px solid var(--line)}.advisor-table th:last-child{background:var(--bg)}
.advisor-table .tag{font-size:11px;padding:2px 6px}.advisor-table .tag:before{display:none}

#advisor-table td:nth-child(2){min-width:125px}#advisor-table td:nth-child(5){max-width:225px;min-width:120px}
#advisor-table td:nth-child(5) select{width:100%;font-size:12px}
@media print and (max-width:760px){
  #advisor-table [data-mobile-records] .advisor-table{min-width:0}
  #advisor-table [data-mobile-records] .advisor-table > tbody > tr > td{min-width:0;max-width:none;width:auto;padding:0;overflow-wrap:anywhere}
  #advisor-table [data-mobile-records] .advisor-table > tbody > tr > td:last-child{position:static;border-left:0;background:transparent;z-index:auto}
  #advisor-table [data-mobile-records] .advisor-table select{max-width:100%;min-width:0}
}
#advisor-table{container:advisor / inline-size}
/* The rail and page padding can leave less room than viewport width suggests. */
@media screen{
 @container advisor (max-width:780px){
  #advisor-table [data-mobile-records] > .table-scroll{overflow:visible;border:0;border-radius:0}
  #advisor-table [data-mobile-records] .advisor-table{display:block;width:100%;min-width:0;table-layout:auto}
  #advisor-table [data-mobile-records] .advisor-table > thead{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0}
  #advisor-table [data-mobile-records] .advisor-table > tbody{display:grid;gap:12px}
  #advisor-table [data-mobile-records] .advisor-table > tbody > tr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 14px;padding:14px;background:var(--surface);border:1px solid var(--line);border-radius:var(--radius)}
  #advisor-table [data-mobile-records] .advisor-table > tbody > tr[hidden],
  #advisor-table[data-no-eligible] .advisor-table :is(th,td):first-child{display:none!important}
  #advisor-table [data-mobile-records] .advisor-table > tbody > tr > td{display:block;position:static;min-width:0;max-width:none;width:auto;padding:0;border:0;background:transparent;overflow-wrap:anywhere;align-self:start}
  #advisor-table [data-mobile-records] .advisor-table > tbody > tr > td:last-child{z-index:auto}
  #advisor-table [data-mobile-records] .advisor-table .record-label{display:block;font-size:11px;font-weight:600;color:var(--muted);margin-bottom:3px}
  #advisor-table [data-mobile-records] .advisor-table .record-label::before{content:attr(data-label)}
  #advisor-table [data-mobile-records] .advisor-table td[data-record-primary]{grid-column:1/-1;grid-row:1}
  #advisor-table [data-mobile-records] .advisor-table td[data-record-select]{grid-column:2;grid-row:1;justify-self:end;position:relative;z-index:1}
  #advisor-table:not([data-no-eligible]) [data-mobile-records] .advisor-table td[data-record-primary]{padding-inline-end:40px}
  #advisor-table [data-mobile-records] .advisor-table td[data-record-action]{grid-column:1/-1;justify-self:start}
  #advisor-table [data-mobile-records] .advisor-table select{max-width:100%;min-width:0}
 }
}
#advisor-table th:first-child{font-size:0;width:38px}#advisor-table[data-no-eligible] :is(th,td):first-child{display:none}.selection-bar{position:sticky;bottom:12px;z-index:3;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:14px 18px;background:var(--surface);border:1px solid var(--line);box-shadow:0 5px 24px #0002;border-radius:var(--radius)}
.selection-bar small{display:block}.selection-actions{display:flex;gap:8px;flex-wrap:wrap}.plan-content{flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:22px}.plan-item{padding:14px 0;border-bottom:1px solid var(--line)}.plan-item h3{margin:0 0 5px}.preview-metrics,.preview-transition{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:10px 0}.preview-metrics>div,.preview-transition>div,.preview-decision{border:1px solid var(--line);border-radius:var(--radius);padding:12px;min-width:0;overflow-wrap:anywhere}.preview-metrics strong{font-size:24px}.preview-metrics small,.preview-transition small{display:block;color:var(--muted)}.preview-decision{background:var(--bg)}.preview-transition ul{padding-left:18px;margin-bottom:0}.plan-item p{margin:4px 0}.tabs button[aria-pressed=true]{border-bottom-color:var(--accent);color:var(--accent);font-weight:700}
"""
from .inheritance_review import ATOMIC as _ATOMIC_MODULES

ADVISOR_JS = r"""
(()=>{
'use strict';
""" + RECORD_TEXT_JS + r"""
const $=id=>document.getElementById(id), rows=Array.from($('advisor-table').querySelectorAll(':scope > .data-grid > .table-scroll > table > tbody > tr'));
const checks=rows.map(r=>r.querySelector('.choose'));
const searchText=new Map(rows.map(r=>[r,(r.dataset.search+' '+recordText(r)).toLowerCase()]));
const categories={opportunities:['remove_override','promote_local','reuse_library'],review:['conflict','default_review'],optional:['create_library','unassigned_library']};
let page=0, filtered=[],exporting=false;const size=30;
let ordered=rows,sortMode='',lastVisible=new Set(rows.filter(r=>!r.hidden));
function filter(reset=true){
 if(reset)page=0;
 const terms=$('search').value.toLowerCase().trim().split(/\s+/).filter(Boolean);
 const action=$('finding-type').value;
 const readiness=$('readiness').value;
 const module=$('module').value,persona=$('persona').value;
 const nextSort=$('advisor-sort').value;
 // Keep existing DOM nodes and their focus/selection during paging or search.
 // Reorder only when the explicit sort changes.
 if(nextSort!==sortMode){
  sortMode=nextSort;
  ordered=sortMode==='copies'?rows.slice().sort((a,b)=>Number(b.dataset.sourceCount)-Number(a.dataset.sourceCount)):rows;
  const tbody=rows[0]?.parentElement;
  if(tbody){const fragment=document.createDocumentFragment();for(const row of ordered)fragment.append(row);tbody.append(fragment);}
 }
 filtered=ordered.filter(r=>(!action||(categories[action]?categories[action].includes(r.dataset.action):r.dataset.action===action))&&(!module||r.dataset.module===module)&&(!persona||r.dataset.persona===persona)&&(!readiness||(readiness==='preview'?['selectable','destination'].includes(r.dataset.readiness):r.dataset.readiness===readiness))&&terms.every(term=>searchText.get(r).includes(term)));
 const pages=Math.max(1,Math.ceil(filtered.length/size));page=Math.min(page,pages-1);
 const visible=new Set(filtered.slice(page*size,(page+1)*size));
 for(const r of lastVisible)if(!visible.has(r))r.hidden=true;
 for(const r of visible)if(!lastVisible.has(r))r.hidden=false;
 lastVisible=visible;
 $('visible-count').textContent=filtered.length+' of '+rows.length+' recommendations';
 $('advisor-page').textContent=(page+1)+' / '+pages;$('advisor-prev').disabled=page===0;$('advisor-next').disabled=page+1>=pages;
 $('advisor-empty').hidden=filtered.length>0;
 $('advisor-export-csv').disabled=!filtered.length;
 const eligible=filtered.filter(r=>!r.querySelector('.choose').disabled).length;
 $('select-visible').hidden=eligible===0;
 $('advisor-table').toggleAttribute('data-no-eligible',eligible===0);
 $('advisor-prev').parentElement.hidden=pages<=1;
 const active=['module','persona','readiness','advisor-sort'].filter(k=>$(k).value).length;
 $('advisor-filter-count').textContent=String(active);
 $('advisor-filter-count').hidden=!active;
 updateHiddenSelection();
}
function updateHiddenSelection(){
 const included=new Set(filtered);
 const hidden=checks.filter(c=>c.checked&&!c.disabled&&!included.has(c.closest('tr'))).length;
 $('hidden-selected').textContent=hidden?hidden+' selected outside current filters':'';
}
function dependencyOrder(chosen){
 const byId=new Map(chosen.map(f=>[f.id,f]));
 const outgoing=new Map(chosen.map(f=>[f.id,new Set()]));
 const incoming=new Map(chosen.map(f=>[f.id,0]));
 const relationships=[];
 const seen=new Set();
 const matches=(f,ref)=>f.module===ref.target_module&&f.identity===ref.target&&
  (f.persona===ref.persona||ref.persona==='Library');
 for(const consumer of chosen){
  for(const ref of (consumer.dependency_review||{}).dependencies||[]){
   if(!['observed','definition_observed'].includes(ref.status)||ref.target==null||
      !['effective','library'].includes(ref.source_view))continue;
   if(ref.source_module!==consumer.module||ref.source!==consumer.identity)continue;
   for(const prerequisite of chosen){
    if(prerequisite.id===consumer.id||!matches(prerequisite,ref))continue;
    const key=JSON.stringify([prerequisite.id,consumer.id]);
    if(seen.has(key))continue;seen.add(key);
    outgoing.get(prerequisite.id).add(consumer.id);
    incoming.set(consumer.id,incoming.get(consumer.id)+1);
    relationships.push({prerequisite:prerequisite.id,consumer:consumer.id,evidence:ref});
   }
  }
 }
 const order=[];
 const ready=chosen.filter(f=>incoming.get(f.id)===0).map(f=>f.id);
 while(ready.length){
  const id=ready.shift();order.push(id);
  for(const next of outgoing.get(id)){
   incoming.set(next,incoming.get(next)-1);
   if(incoming.get(next)===0)ready.push(next);
  }
 }
 const blocked=chosen.filter(f=>!order.includes(f.id)).map(f=>f.id);
 return {order:[...order,...blocked],blocked,relationships,complete:false};
}
function bulkReview(chosen){
 const known=new Map(),unknown=new Map(),touches=new Map(),library=new Map(),recipientTouches=new Map(),uncertainTouches=new Map(),fallbacks=[];
 const collisions=[],seen=new Set(),stages={prepare:[],verify:[],cleanup:[]};
 const missing=[];
 const key=(...parts)=>JSON.stringify(parts);
 const atomicModules=new Set(__ATOMIC_MODULES__);
 const touchIdentity=f=>atomicModules.has(f.module)?null:f.identity;
 function collision(a,b,message){
  if(a===b)return;
  const k=key(...[a,b].sort(),message);
  if(!seen.has(k)){seen.add(k);collisions.push({first:a,second:b,reason:message});}
 }
 function addTouch(map,k,f,message){
  if(!map.has(k))map.set(k,new Set());
  const ids=map.get(k);
  for(const id of ids)collision(id,f.id,message);
  ids.add(f.id);
 }
 function touch(k,f){
  addTouch(touches,k,f,'Overlapping source or destination profile or atomic module at the same scope');
 }
 function recipients(f,items,map){
  for(const d of items||[]){
   map.set(key(f.persona,d.scope),{persona:f.persona,...d});
   const touchKey=key(f.persona,f.module,touchIdentity(f),d.scope);
   if(map===known)addTouch(recipientTouches,touchKey,f,'Selected proposals affect the same profile or atomic module at an observed device recipient');
   else{if(!uncertainTouches.has(touchKey))uncertainTouches.set(touchKey,new Set());uncertainTouches.get(touchKey).add(f.id);}
  }
 }
 for(const f of chosen){
  const recipient=f.recipient_evidence||{};
  recipients(f,recipient.known,known);recipients(f,recipient.unknown,unknown);
  const scopeKey=s=>key(f.persona,f.module,touchIdentity(f),s);
  for(const source of f.sources)touch(scopeKey(source.scope),f);
  if(f.action==='promote_local'){
   const d=f.selected_destination;
   if(!d){missing.push(f.id);}
   else if(d.kind==='library'){
    const k=key(f.module,f.identity);
    addTouch(library,k,f,'Multiple proposals use the same Library identity; reconcile the target definition');
    stages.prepare.push({id:f.id,step:'Review Library definition and exact source-scope assignments'});
   }else{
    touch(scopeKey(d.scope),f);
    recipients(f,d.intended_devices,known);recipients(f,d.additional_devices,known);
    recipients(f,d.unknown_membership,unknown);
    stages.prepare.push({id:f.id,step:'Review destination scope and additional recipients'});
   }
  }else if(f.action==='reuse_library'){
   const k=key(f.module,f.identity);
   // Reuse/reuse alone is not a conflict, but a selected promotion to the
   // same Library identity must be reconciled before combining the work.
   if(library.has(k))for(const id of library.get(k))collision(id,f.id,'Selected Library reuse overlaps a proposed Library promotion');
   stages.prepare.push({id:f.id,step:'Verify existing Library definition and proposed assignments'});
  }
  for(const x of f.fallbacks||[]){
   if(x.source)fallbacks.push({id:f.id,key:scopeKey(x.source.scope)});
  }
  stages.verify.push({id:f.id,step:'Verify scope, assignments, references and expected effective settings'});
  stages.cleanup.push({id:f.id,step:'Review local removal only after preceding verification; capture fresh evidence'});
 }
 // Also detect reuse preceding promotion (selection order must not affect checks).
 for(const f of chosen)if(f.action==='reuse_library'){
  const k=key(f.module,f.identity);
  if(library.has(k))for(const id of library.get(k))collision(id,f.id,'Selected Library reuse overlaps a proposed Library promotion');
 }
 for(const f of fallbacks)if(touches.has(f.key))for(const id of touches.get(f.key))collision(id,f.id,'A selected proposal touches another proposal’s expected inherited definition');
 const possible=new Map(),confirmed=new Set(collisions.map(c=>key(...[c.first,c.second].sort())));
 for(const [touchKey,ids] of uncertainTouches){
  const candidates=new Set([...ids,...(recipientTouches.get(touchKey)||[])]);
  for(const a of ids)for(const b of candidates){
   if(a===b)continue;
   const pair=[a,b].sort(),pairKey=key(...pair);
   if(!confirmed.has(pairKey))possible.set(pairKey,pair);
  }
 }
 const possible_recipient_overlap_pairs=[...possible.values()].sort((a,b)=>key(...a).localeCompare(key(...b)));
 const dependency_order=dependencyOrder(chosen);
 const rank=new Map(dependency_order.order.map((id,i)=>[id,i]));
 for(const phase of ['prepare','verify'])stages[phase].sort((a,b)=>rank.get(a.id)-rank.get(b.id));
 stages.cleanup.sort((a,b)=>rank.get(b.id)-rank.get(a.id));
 return {known_recipients:[...known.values()],unknown_recipients:[...unknown.values()],collisions,possible_recipient_overlap_pairs,missing_destinations:missing,stages,dependency_order,safe_to_apply:false};
}
function selection(){
 const chosen=checks.filter(c=>c.checked&&!c.disabled).map(c=>{
  const f=JSON.parse(c.dataset.plan), field=c.closest('tr').querySelector('.destination');
  if(field){
   const v=field.value;
   f.selected_destination=v==='library'?{kind:'library',assignment_scopes:f.sources.map(s=>s.scope)}:f.placement_options.find(p=>p.scope===v)||null;
   if(v==='library')f.target='Library / exact source scopes';
   else if(f.selected_destination)f.target=f.selected_destination.kind+' / '+f.selected_destination.name+' ('+f.selected_destination.additional_devices.length+' additional, '+f.selected_destination.unknown_membership.length+' unknown members)';
   else f.target='Destination not selected';
  }else if(f.action==='reuse_library'){
   f.selected_destination={kind:'library',assignment_scopes:f.sources.map(s=>s.scope),reuse_existing:true};
   f.target='Existing Library / exact source scopes';
  }
  return f;
 });
 $('selected').textContent=chosen.length+' selected';
 $('advisor-selection').hidden=!chosen.length;
 updateHiddenSelection();
 $('clear-selection').disabled=!chosen.length;
 $('open-preview').disabled=!chosen.length;
 const review=bulkReview(chosen);
 $('export-plan').disabled=exporting||!chosen.length||review.missing_destinations.length>0||review.collisions.length>0||review.dependency_order.blocked.length>0;
 return chosen;
}
function el(tag,text){const n=document.createElement(tag);n.textContent=text;return n;}
function preview(){
 const chosen=selection();$('preview').replaceChildren();
 const review=bulkReview(chosen);
 const summary=el('section','');
 summary.append(el('h3','Bulk review summary'));
 const cards=el('div','');cards.className='preview-metrics';
 for(const [value,label] of [[chosen.length,'Selected proposals'],[review.known_recipients.length,'Observed recipient pairs'],[review.unknown_recipients.length,'Uncertain recipient pairs']]){
  const card=el('div','');card.append(el('strong',String(value)),el('small',label));cards.append(card);
 }
 summary.append(cards,el('p','Goal: retain effective settings. Not a simulated or verified outcome.'));
 const restrictions=[];
 if(review.missing_destinations.length)restrictions.push(review.missing_destinations.length+' missing destination selections');
 if(review.collisions.length)restrictions.push(review.collisions.length+' overlapping proposal conflicts');
 if(review.dependency_order.blocked.length)restrictions.push(review.dependency_order.blocked.length+' proposals with blocked dependency order');
 const decision=el('div','');decision.className='preview-decision';
 decision.append(el('strong',restrictions.length?'Resolve export blockers':'Review export available'),
  el('p',restrictions.length?restrictions.join(' · '):'You can export this private review plan. It is not an approved or executable change.'));
 summary.append(decision);
 const recipients=el('details','');recipients.append(el('summary','Review recipient evidence'));
 const recipientList=el('ul','');
 for(const d of review.known_recipients)recipientList.append(el('li',d.name+' ('+d.persona+') · known'));
 for(const d of review.unknown_recipients)recipientList.append(el('li',d.name+' ('+d.persona+') · uncertain membership'));
 recipients.append(recipientList);summary.append(recipients);
 if(review.collisions.length){
  summary.append(el('h3','Resolve overlapping proposals before exporting'));
  const list=el('ul','');
  const labels=new Map(chosen.map(f=>[f.id,f.module+' / '+f.identity+' ('+f.persona+')']));
  for(const c of review.collisions)list.append(el('li',labels.get(c.first)+' ↔ '+labels.get(c.second)+': '+c.reason));
  summary.append(list);
 }
 const dep=review.dependency_order;
 const labels=new Map(chosen.map(f=>[f.id,f.module+' / '+f.identity+' ('+f.persona+')']));
 if(review.possible_recipient_overlap_pairs.length){
  const possible=el('details','');
  possible.append(el('summary',review.possible_recipient_overlap_pairs.length+' possible recipient overlap pairs'),
   el('p','Membership is unresolved for at least one proposal. Review these possible overlaps before manual changes; they are not confirmed export blockers.'));
  const list=el('ul','');
  for(const pair of review.possible_recipient_overlap_pairs)list.append(el('li',labels.get(pair[0])+' ↔ '+labels.get(pair[1])));
  possible.append(list);summary.append(possible);
 }
 summary.append(el('h3','Dependency-aware review order'),
  el('p',dep.relationships.length+' observed relationship(s) between selected profile identities. Prepare prerequisites before consumers; review cleanup in reverse order. Same-name evidence does not establish exact source identity.'));
 if(dep.relationships.length){
  const deps=el('ul','');
  for(const r of dep.relationships)deps.append(el('li',labels.get(r.prerequisite)+' before '+labels.get(r.consumer)+' · '+r.evidence.device));
  summary.append(deps);
 }
 if(dep.blocked.length){
  summary.append(el('h3','Dependency cycle or blocked order'),el('p','Review cyclic or dependent selections separately before exporting: '+dep.blocked.map(id=>labels.get(id)).join('; ')));
 }
 const phases=el('ol','');
 for(const [phase,items] of Object.entries(review.stages)){
  const li=el('li',({prepare:'Prepare destinations and assignments',verify:'Verify effective configuration and dependencies',cleanup:'Review local cleanup after validation'})[phase]+' ('+items.length+')');
  const sub=el('ul','');for(const task of items){const f=chosen.find(x=>x.id===task.id);sub.append(el('li',f.module+' / '+f.identity+': '+task.step));}li.append(sub);phases.append(li);
 }
 summary.append(phases);$('preview').append(summary);
 for(const f of chosen){
  const item=document.createElement('div');item.className='plan-item';
  item.append(el('h3',f.module+' / '+f.identity),el('p',({remove_override:'Review matching nearest inheritance',promote_local:'Consolidate repeated local profiles',reuse_library:'Reuse matching Library profile'}[f.action]||f.action)));
  const evidence=f.dependency_review||{};
  const {other=0,gaps=0,nac=0}=f.dependency_counts||{};
  if(gaps||nac||(other&&f.selected_destination?.kind==='library')){
   item.append(el('p',gaps+' unqualified or unresolved dependency observations; '+other+' other-function potential observations. Review the captured evidence before manual changes.'));
  }
  const flow=el('div','');flow.className='preview-transition';
  const before=el('div','');before.append(el('small','Captured configuration'),el('strong',f.sources.length+' local definition(s)'));
  const sourceNames=el('ul','');for(const source of f.sources)sourceNames.append(el('li',source.name+' ('+source.kind+')'));before.append(sourceNames);
  const after=el('div','');after.append(el('small','Proposed configuration source'),el('strong',f.target));
  if(f.action==='remove_override'){
   const fallbacks=el('ul','');for(const x of f.fallbacks||[])fallbacks.append(el('li',x.name+' → '+(x.source?.name||'Unknown source')));after.append(fallbacks);
  }else if(f.action==='promote_local'&&f.selected_destination&&f.selected_destination.kind!=='library'){
   const dest=f.selected_destination;
   after.append(el('p',dest.additional_devices.length+' additional recipients; '+dest.unknown_membership.length+' uncertain members.'));
   const notMatching=dest.additional_not_confirmed_matching||[];
   if(notMatching.length||dest.unknown_membership.length){
    const caution=el('div','');caution.className='preview-decision';
    caution.append(el('strong','Destination impact requires review'),
     el('p',notMatching.length+' additional recipients are not confirmed to have matching effective settings. This review choice may extend the configuration beyond the intended recipients.'));
    const list=el('ul','');
    for(const d of notMatching)list.append(el('li',d.name+' · not confirmed matching'));
    for(const d of dest.unknown_membership)list.append(el('li',d.name+' · uncertain membership'));
    caution.append(list);after.append(caution);
   }else if(!dest.additional_devices.length){
    after.append(el('p','Exact observed recipient set. Effective behavior still requires fresh verification.'));
   }else{
    after.append(el('p','Additional recipients have matching observed settings. This does not establish safe deployment.'));
   }
  }
  flow.append(before,after);item.append(flow);
  const workflow=el('details','');workflow.append(el('summary','Proposal steps ('+f.steps.length+')'));
  const steps=document.createElement('ol');for(const s of f.steps)steps.append(el('li',s));workflow.append(steps);item.append(workflow);
  const blockers=document.createElement('details');blockers.append(el('summary','Validation required ('+f.blockers.length+')'));
  const ul=document.createElement('ul');for(const b of f.blockers)ul.append(el('li',b));blockers.append(ul);item.append(blockers);$('preview').append(item);
 }
 if(chosen.some(f=>f.action==='promote_local'&&!f.selected_destination))$('preview').append(el('p','Select a destination for each consolidation recommendation before exporting.'));
}
$('advisor-filter-toggle').addEventListener('click',()=>{
 const panel=$('advisor-extra-filters');
 panel.hidden=!panel.hidden;
 $('advisor-filter-toggle').setAttribute('aria-expanded',String(!panel.hidden));
});
for(const k of ['module','persona','finding-type','readiness','advisor-sort'])$(k).addEventListener('change',()=>filter());
function rememberAdvisorSearch(){
 try{
  const value=$('search').value,state=history.state||{};
  history.replaceState({...state,centralAdvisorSearch:{url:location.href,value:value.length<=512?value:''}},'');
 }catch{}
}
const savedAdvisorSearch=history.state?.centralAdvisorSearch;
if(savedAdvisorSearch?.url===location.href&&typeof savedAdvisorSearch.value==='string')$('search').value=savedAdvisorSearch.value;
$('search').addEventListener('input',()=>{rememberAdvisorSearch();filter();});
$('search').addEventListener('keydown',event=>{if(event.key==='Escape'&&$('search').value){event.preventDefault();event.stopPropagation();$('search').value='';rememberAdvisorSearch();filter();}});
$('clear').addEventListener('click',()=>{$('finding-type').value='opportunities';$('module').value='';$('persona').value='';$('readiness').value='';$('advisor-sort').value='';$('search').value='';rememberAdvisorSearch();filter();});
$('advisor-prev').addEventListener('click',()=>{page--;filter(false);});$('advisor-next').addEventListener('click',()=>{page++;filter(false);});
for(const c of checks)c.addEventListener('change',selection);
for(const field of document.querySelectorAll('.destination'))field.addEventListener('change',selection);
$('select-visible').addEventListener('click',()=>{for(const r of filtered){const check=r.querySelector('.choose');if(!check.disabled)check.checked=true;}selection();});
$('clear-selection').addEventListener('click',()=>{
 const returnFocus=document.activeElement===$('clear-selection');
 for(const c of checks)c.checked=false;
 selection();
 if(returnFocus)($('select-visible').hidden?$('search'):$('select-visible')).focus();
});
$('open-preview').addEventListener('click',()=>{preview();$('plan-dialog').showModal();$('plan-dialog').querySelector('.plan-content').scrollTop=0;});
$('close-preview').addEventListener('click',()=>$('plan-dialog').close());
$('advisor-export-csv').addEventListener('click',()=>{
 function csvCell(value){
  let text=String(value??'');
  if(/^[\s\u0000-\u001f]*[=+\-@]/.test(text)||/^[\t\r\n]/.test(text))text="'"+text;
  return '"'+text.replaceAll('"','""')+'"';
 }
 const records=[['Finding ID','Profile','Module','Device function','Recommendation','Readiness','Local copies','Source scopes','Suggested next step','Devices matching','Device observations','Devices not comparable','Selected for preview']];
 for(const row of filtered){
  const check=row.querySelector('.choose'),f=JSON.parse(check.dataset.plan);
  const field=row.querySelector('.destination'),observed=f.observed_counts||Object.fromEntries(Object.entries(f.observed_devices||{}).map(([key,values])=>[key,values.length]));
  records.push([f.id,f.identity,f.module,f.persona,f.action,row.dataset.readiness,f.sources.length,f.sources.map(s=>s.name).join('; '),
   field?field.selectedOptions[0]?.textContent:row.cells[4].textContent.trim(),
   observed.matching??'',Object.keys(observed).length?Object.values(observed).reduce((n,v)=>n+v,0):'',observed.unknown??'',check.checked&&!check.disabled?'Yes':'No']);
 }
 const content='\uFEFF'+records.map(row=>row.map(csvCell).join(',')).join('\r\n');
 const u=URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');
 a.href=u;a.download='central-consolidation-worklist.csv';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);
});
$('export-plan').addEventListener('click',async()=>{
 const chosen=selection();if($('export-plan').disabled)return;
 const snapshot=$('snapshot-label').dataset;
 const selection_manifest={schema:1,kind:'consolidation_selection',snapshot:snapshot.snapshot,snapshot_binding:snapshot.binding,
  selections:chosen.map(f=>({id:f.id,destination:f.action==='promote_local'?(f.selected_destination.kind==='library'?'library':f.selected_destination.scope):null}))};
 exporting=true;selection();
 try{
  const full=[];
  // Amortize exact source and reference indexing without unbounded HTTP or losing order.
  const batchSize=__ADVISOR_EXPORT_BATCH_SIZE__;
  for(let offset=0;offset<chosen.length;offset+=batchSize){
   const batch=chosen.slice(offset,offset+batchSize);
   const one=batch.length===1;
   const params=new URLSearchParams({snapshot:snapshot.snapshot,binding:snapshot.binding});
   params.set(one?'group':'groups',batch.map(item=>item.id).join(','));
   const response=await fetch(snapshot.exportEndpoint+'?'+params,{cache:'no-store'});
   if(!response.ok)throw Error('Unavailable evidence');
   const data=await response.json(),records=one?[data]:data;
   if(!Array.isArray(records)||records.length!==batch.length)throw Error('Changed evidence');
   for(const [index,selected] of batch.entries()){
    const record=records[index];
    if(record?.id!==selected.id||record.preview_selectable!==true)throw Error('Changed evidence');
    full.push({...record,target:selected.target,...(selected.selected_destination?{selected_destination:selected.selected_destination}:{})});
   }
  }
  const review=bulkReview(full);
  if(review.missing_destinations.length||review.collisions.length||review.dependency_order.blocked.length)throw Error('Review gates changed');
  const content=JSON.stringify({schema:1,kind:'consolidation_preview',safe_to_apply:false,snapshot:snapshot.snapshot,selection_manifest,bulk_review:review,recommendations:full},null,2);
  const u=URL.createObjectURL(new Blob([content],{type:'application/json'})),a=document.createElement('a');a.href=u;a.download='consolidation-preview.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);
 }catch(_){
  const message=el('p','Full review evidence is unavailable or changed. Reopen the advisor and review the selection again.');
  message.setAttribute('role','alert');$('preview').append(message);
 }finally{exporting=false;selection();}
});
filter();selection();
})();
""".replace("__ATOMIC_MODULES__", json.dumps(sorted(_ATOMIC_MODULES))).replace("__ADVISOR_EXPORT_BATCH_SIZE__", str(ADVISOR_EXPORT_BATCH_SIZE))


def usage_cells(usage):
    assignments = (str(usage["assignment_count"]) if usage["assignment_status"] == "response_received" else "Unknown")
    return (e(assignments), str(len(usage["shared_devices"])), str(usage["reference_count"]),
            str(len(usage["unknown_devices"])))


def usage_detail(usage, *, root=None, snapshot=None, module=None):
    from .library_usage_presentation import visibility_detail_link
    return ('<h3>Observed usage</h3>'
            + table(("Measure", "Count"), [
                tr("Distinct scope/function assignments", usage_cells(usage)[0]),
                tr("Devices with matching shared profile", usage_cells(usage)[1]),
                tr("Distinct configuration objects referencing this name", usage_cells(usage)[2]),
                tr("Saved definitions referencing this name", str(usage.get("definition_reference_count", 0))),
                tr("Effective objects referencing this name", str(usage.get("effective_reference_count", 0))),
                tr("Conditional NAC enforcement observations", str(usage.get("conditional_nac_observations",0))),
                tr("Conflicting individual reference observations", str(usage.get("conflicting_reference_count", 0))),
                tr("Individual Library definition conflict", "Yes" if usage.get("library_individual_conflict") else "Not observed"),
                tr("Device/function pairs with contradictory profile evidence", str(len(usage.get("individual_conflict_devices", [])))),
                tr("Devices with incomplete module reads", usage_cells(usage)[3]),
                tr("Devices with matching settings but unverified Library source", str(len(usage["matching_other_devices"])))])
            + '<h3>Assigned at</h3>' + table(("Scope", "Device function"), [
                tr(e(a.get("scope-name", a.get("scope-id", "Unknown"))), e(persona_label(a.get("device-function", "")))) for a in usage["assignments"]])
            + visibility_detail_link(usage, root=root, snapshot=snapshot, module=module)
            + '<h3>Configuration references</h3>' + table(("Source scope", "View", "Module", "Object", "Field", "Evidence"), [
                tr(e(r["device"]), e(pretty(r.get("source_view", "effective"))), e(module_label(r["source_module"])), e(r["source"]), e(".".join(map(str, r.get("path", [])))),
                   badge("Conflicting observation", "warn") if r.get("collection_conflict") else e("Conditional NAC candidate" if r.get("source_evidence")=="nac_enforcement" else "Individual read" if r.get("source_evidence") == "individual" else "Collection")) for r in usage["references"]])
            + '<p class="note">These are separate observations, not traffic usage. Zero observed references does not prove a profile is unused. Reference coverage is incomplete.</p>')


def port_group_label(settings):
    """Describe only captured portable configuration, without guessing port role."""
    switchport = settings.get("switchport", {})
    if not isinstance(switchport, dict):
        return "Shared port settings"
    parts = []
    for key, label in (("mode", "Mode"), ("access-vlan", "Access VLAN"),
                       ("native-vlan", "Native VLAN"), ("trunk-allowed-vlans", "Allowed VLANs"),
                       ("allowed-vlans", "Allowed VLANs"), ("vlan-mode", "VLAN mode")):
        value = switchport.get(key)
        if type(value) in (str, int) and str(value):
            parts.append(f"{label} {value}")
        elif isinstance(value, list) and value and all(type(item) in (str, int) for item in value):
            parts.append(f"{label} " + ", ".join(map(str, value[:4])) + (f" +{len(value)-4}" if len(value) > 4 else ""))
    return " · ".join(parts) or "Shared switchport settings"


def port_dependency_rows(record):
    """Deduplicate actual port dependency observations, keeping unresolved paths."""
    unique = {}
    for r in record.get("dependencies", []):
        key = (r["scope"], r["source"], r["target_module"], r["target"], tuple(r["path"]) if r["target"] is None else ())
        unique.setdefault(key, r)
    return list(unique.values())


def reference_worklist(workspace, root, name, bundle, query, records, workflow):
    """Bound the rendered worklist and load exact snapshot-bound evidence on demand."""
    from .review_dispositions import snapshot_binding, digest
    from .history_view import private_export
    from .dependency_evidence import (reference_semantics, REFERENCE_SEMANTICS, REFERENCE_ALTERNATIVE_CONTEXTS,
                                      positive_reference_contexts, named_target_without_positive_context)
    from .vlan_membership import target_matches, member_count
    binding = digest([snapshot_binding(workspace, name, bundle), workflow])
    params = {"snapshot": name, "workflow": workflow}
    if query.get("reference_detail") is not None:
        if query.get("binding") != binding:
            raise ValueError("Reference evidence changed; reopen the worklist")
        try:
            index = int(query["reference_detail"])
        except (ValueError, TypeError):
            raise ValueError("Invalid reference evidence selector") from None
        if not 0 <= index < len(records):
            raise ValueError("Unknown reference evidence")
        return '<template data-advisor-evidence><div class="inspector-title"><h2>Reference evidence</h2></div>' + property_table(records[index]) + '</template>'
    states = sorted({r["status"] for r in records})
    personas = sorted({r["persona"] for r in records})
    modules = sorted({r["target_module"] for r in records})
    sources = sorted({r["source_module"] for r in records})
    def field(r):
        # Collapse only numeric list positions; preserve exact string keys.
        from .central_tool import canonical
        path = r.get("path", [])
        return canonical([{"index":"*"} if type(p) is int else p for p in path]) if isinstance(path, list) else "[]"
    source, field_filter = query.get("ref_source", ""), query.get("ref_field", "")
    exact_target=query.get("ref_target","")
    target_kind=query.get("ref_target_kind","")
    evidence_reasons = ("identity_unqualified", "target_view_unqualified", "identity_observed", "count_confirmed_absence", "target_collection_incomplete", "set_target_view_unqualified", "set_target_collection_incomplete", "set_count_confirmed_absence")
    reason = query.get("ref_evidence", "")
    contexts = REFERENCE_ALTERNATIVE_CONTEXTS
    context = query.get("ref_context","")
    semantics = query.get("ref_semantics","")
    role_states=("single_candidate_id","multiple_candidate_ids","no_observed_candidate","conflicting_evidence")
    role_state=query.get("ref_role_name","")
    from .standard_evidence import CONFLICT_KINDS
    conflict_kind=query.get("ref_conflict_kind","")
    conflict_side=query.get("ref_conflict_side","")
    set_group=query.get("ref_set_group","")
    def set_key(r):
        return (r["persona"],r["scope"],r.get("source_view"),r["source_module"],r["source"],tuple(r.get("path",[])))
    def set_member(r):
        return r["status"] == "not_observed" and r.get("target_evidence") in ("count_confirmed_absence","set_count_confirmed_absence") and reference_semantics(r)!="direct_or_unclassified"
    def set_id(r):
        return digest([binding,set_key(r)])
    positive_contexts = positive_reference_contexts
    state, persona, module, keyword = (query.get(k, "") for k in ("ref_state", "ref_persona", "ref_module", "ref_q"))
    if state not in ("", *states) or persona not in ("", *personas) or module not in ("", *modules) or reason not in ("", *evidence_reasons) or source not in ("", *sources) or context not in ("","no_positive_context",*contexts) or semantics not in ("",*REFERENCE_SEMANTICS) or role_state not in ("",*role_states) or conflict_kind not in ("",*CONFLICT_KINDS) or conflict_side not in ("","source","target") or len(set_group)>128 or len(keyword) > 200 or len(field_filter) > 4096 or len(exact_target)>512 or target_kind not in ("","scalar","set","unknown"):
        raise ValueError("Invalid reference filter")
    terms = keyword.casefold().split()
    fields = ("device", "persona", "scope", "source_view", "source_module", "source",
              "target_module", "target", "status", "target_evidence", "target_individual_status", "path")
    selected = [(i, r) for i, r in enumerate(records)
                if (not state or r["status"] == state) and (not persona or r["persona"] == persona)
                and (not module or r["target_module"] == module)
                and (not exact_target or target_matches(r,r["target_module"],exact_target))
                and (not target_kind or target_kind==("set" if r.get("target_member_ranges") else "unknown" if r["target"] is None else "scalar"))
                and (not reason or r.get("target_evidence") == reason or (reason=="count_confirmed_absence" and r.get("target_evidence")=="set_count_confirmed_absence"))
                and (not source or r["source_module"] == source)
                and (not field_filter or field(r) == field_filter)
                and (not semantics or reference_semantics(r) == semantics)
                and (not role_state or r.get("role_vlan_name_review",{}).get("status")==role_state)
                and (not conflict_side or r.get(conflict_side+"_body_conflict") is True)
                and (not conflict_kind or (r.get(conflict_side+"_conflict_kind")==conflict_kind if conflict_side else conflict_kind in (r.get("source_conflict_kind"),r.get("target_conflict_kind"))))
                and (not set_group or (set_member(r) and set_id(r)==set_group))
                and (not context or (context == "no_positive_context" and named_target_without_positive_context(r)) or context in positive_contexts(r))
                and all(term in " ".join(str(r.get(k, "")) for k in (*fields,"role_vlan_name_review")).casefold() or (r.get("target_member_ranges") and target_matches(r,"layer2-vlan",term)) for term in terms)]
    filters = {**params, "ref_state": state, "ref_persona": persona, "ref_module": module, "ref_evidence": reason, "ref_q": keyword,
               "ref_source": source, "ref_field": field_filter, "ref_context": context, "ref_semantics":semantics,"ref_role_name":role_state,"ref_set_group":set_group,"ref_conflict_kind":conflict_kind,"ref_conflict_side":conflict_side,"ref_target":exact_target,"ref_target_kind":target_kind}
    if query.get("reference_export") == "1":
        if query.get("binding") != binding:
            raise ValueError("Reference evidence changed; reopen the worklist")
        return page("Private reference report", intro("Private reference report", "All observations matching the current filters, not a complete dependency graph.")
                    + private_export("reference-review", {"selection": filters, "references": [r for _, r in selected],
                                     "complete": False, "safe_to_apply": False}), workspace.nav(name))
    try:
        offset = int(query.get("ref_offset", "0"))
    except (ValueError, TypeError):
        raise ValueError("Invalid reference page") from None
    if offset < 0 or offset % 50 or (offset and offset >= len(selected)):
        raise ValueError("Invalid reference page")
    advanced_count = sum(bool(value) for value in (source, field_filter, reason, set_group, conflict_side, conflict_kind, role_state, target_kind, exact_target, semantics, context))
    controls = (f'<form method="get" class="reference-filter-form" action="{e(root+"advanced")}">'
                + "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k,v in params.items())
                + '<div class="filter-bar">'
                + select("ref_state", [("", "All states")] + [(v, pretty(v)) for v in states], state, "State")
                + select("ref_persona", [("", "All functions")] + [(v, persona_label(v)) for v in personas], persona, "Function")
                + select("ref_module", [("", "All target modules")] + [(v, module_label(v)) for v in modules], module, "Target module")
                + f'<label>Search all observations<input name="ref_q" maxlength="200" value="{e(keyword)}"></label>'
                + '</div>'
                + f'<details class="reference-extra-filters"{" open" if advanced_count else ""}><summary>Advanced filters{" ("+str(advanced_count)+")" if advanced_count else ""}</summary><div class="filter-bar">'
                + select("ref_source", [("", "All source modules")] + [(v, module_label(v)) for v in sources], source, "Source module")
                + (f'<input type="hidden" name="ref_field" value="{e(field_filter)}">' if field_filter else "")
                + select("ref_evidence", [("", "All target evidence")] + [(v, pretty(v)) for v in evidence_reasons], reason, "Target evidence")
                + (f'<input type="hidden" name="ref_set_group" value="{e(set_group)}">' if set_group else "")
                + select("ref_conflict_side",[("","Either endpoint"),("source","Source conflict"),("target","Target conflict")],conflict_side,"Conflicting endpoint")
                + select("ref_conflict_kind",[("","All conflict types")]+[(v,pretty(v)) for v in CONFLICT_KINDS],conflict_kind,"Conflict type")
                + select("ref_role_name",[("","All role VLAN name states")]+[(v,pretty(v)) for v in role_states],role_state,"Role VLAN name evidence")
                + select("ref_target_kind",[("","All target representations"),("scalar","Individual identity"),("set","Compact VLAN membership"),("unknown","Unknown identity")],target_kind,"Target representation")
                + f'<label>Exact target name or VLAN ID<input name="ref_target" maxlength="512" value="{e(exact_target)}"></label>'
                + select("ref_semantics",[("", "All reference kinds")]+[(v,pretty(v)) for v in REFERENCE_SEMANTICS],semantics,"Reference kind")
                + select("ref_context", [("", "All alternative contexts"),("no_positive_context","Named unresolved without positive context")] + [(v, pretty(v)) for v in contexts], context, "Alternative evidence")
                + '</div></details><div class="workspace-actions reference-filter-actions">'
                + '<button type="submit">Filter</button>'
                + f'<a class="button reset-link" href="{url(root,"advanced",**params)}">Reset</a></div></form>')
    controls += '<style>.reference-filter-actions{margin-top:10px}.reference-filter-form{display:block!important}.reference-extra-filters{border-top:1px solid var(--line);padding-top:10px;margin-top:12px}.reference-extra-filters>summary{font-size:12px;margin:0}.reference-extra-filters[open]>summary{margin-bottom:10px}</style>'
    controls += f'<p class="filter-hint">Showing {offset+1 if selected else 0}–{min(len(selected),offset+50)} of {len(selected)} matching observations'
    if len(selected) != len(records):
        controls += f' ({len(records)} in this workflow)'
    controls += '. '
    for label, position in (("Previous", offset-50), ("Next", offset+50)):
        if 0 <= position < len(selected):
            controls += f'<a class="button" href="{url(root,"advanced",**filters,ref_offset=position)}">{label}</a> '
    controls += f'<a class="button" href="{url(root,"advanced",**filters,reference_export="1",binding=binding)}">Export all matching private JSON</a></p>'
    priority_groups = ""
    supporting_groups = ""
    if workflow=="references":
        conflict_groups={}
        for _,row in selected:
            if row["status"]!="conflicting_observation":
                continue
            for side in ("source","target"):
                if not row.get(side+"_body_conflict") or (conflict_side and side!=conflict_side):
                    continue
                kind=row.get(side+"_conflict_kind","unknown")
                if conflict_kind and kind!=conflict_kind:
                    continue
                module=row[side+"_module"]
                group=conflict_groups.setdefault((side,module,kind),{"count":0,"endpoints":set()})
                group["count"]+=1
                view=row.get("source_view") if side=="source" else "library" if row["persona"]=="Library" else "effective"
                group["endpoints"].add((row["persona"],row["scope"],view,row[side]))
        if conflict_groups:
            group_rows=[]
            for (side,module,kind),g in sorted(conflict_groups.items()):
                link=url(root,"advanced",**{**filters,"ref_state":"conflicting_observation",
                         "ref_conflict_side":side,"ref_conflict_kind":kind if kind in CONFLICT_KINDS else "",
                         ("ref_source" if side=="source" else "ref_module"):module})
                group_rows.append(tr(e(pretty(side)),e(module_label(module)),e(pretty(kind)),
                     str(g["count"]),str(len(g["endpoints"])),f'<a href="{link}">Review endpoints</a>'))
            priority_groups+='<details open><summary>Conflicting reference endpoints ('+str(len(conflict_groups))+')</summary>'+'<p>Distinct endpoint counts retain function, scope, view, module and identity. One reference can contribute to both sides. No equivalence or precedence is inferred.</p>'+table(("Endpoint","Module","Difference","Observations","Distinct endpoints",""),group_rows)+'</details>'
    absence_groups = Counter()
    absence_fields = {}
    for _, r in selected:
        if r["status"] != "not_observed" or r.get("target_evidence") not in ("count_confirmed_absence","set_count_confirmed_absence"):
            continue
        kind = reference_semantics(r)
        absence_groups[kind] += member_count(r)
        if kind != "direct_or_unclassified":
            key = set_key(r)
            group = absence_fields.setdefault(key,{"sample":r,"count":0})
            group["count"] += member_count(r)
    if absence_groups:
        supporting_groups += '<details open><summary>Absence from captured target views</summary>'+'<p>Set members can represent allowed VLANs, selection pools or spanning-tree membership. Their absence is not by itself a missing required definition. All member observations remain available for dependency tracing.</p>'+table(("Reference kind","Member observations",""),[
            tr(e(pretty(kind)),str(count),f'<a href="{url(root,"advanced",**{**filters,"ref_semantics":kind,"ref_state":"not_observed","ref_evidence":"count_confirmed_absence"})}">Review</a>')
            for kind,count in sorted(absence_groups.items())])+'<p>'+str(len(absence_fields))+' distinct captured set fields with unobserved members.</p></details>'
    if set_group:
        controls += f'<p>Exact captured set field selected. <a href="{url(root,"advanced",**{**filters,"ref_set_group":""})}">Clear set field</a></p>'
    elif absence_fields:
        groups_by_size=sorted(absence_fields.values(),key=lambda v:(-v["count"],set_id(v["sample"])))[:50]
        supporting_groups += '<details><summary>Configured set fields ('+str(len(absence_fields))+')</summary><p>One row per captured source field. Counts are unobserved member observations, not required definitions. Largest 50 shown.</p>'+table(("Source scope","Function","Profile","Exact field","Members",""),[
            tr(e(g["sample"]["device"]),e(persona_label(g["sample"]["persona"])),
               e(g["sample"]["source_module"]+" / "+g["sample"]["source"]),
               e(str(g["sample"].get("path",[]))),str(g["count"]),
               f'<a href="{url(root,"advanced",**{**filters,"ref_set_group":set_id(g["sample"])})}">Inspect members</a>') for g in groups_by_size])+'</details>'
    compact=[r for _,r in selected if r.get("target_member_ranges")]
    if compact:
        controls += '<p><strong>'+str(len(compact))+' compact VLAN membership observations</strong> representing '+str(sum(r["target_member_count"] for r in compact))+' exact members. Use the exact target field to match an individual VLAN ID without substring matches; these are not required definitions.</p>'
    groups = Counter((r["source_module"], r["target_module"], field(r)) for _, r in selected
                     if r["status"] == "unresolved" and r.get("target") is None and not r.get("target_member_ranges"))
    if field_filter:
        controls += f'<p>Exact field pattern: {e(field_filter)} <a href="{url(root,"advanced",**{**filters,"ref_field":""})}">Clear field filter</a></p>'
    if groups and workflow == "references" and not field_filter:
        group_rows = []
        for (source_module, target_module, pattern), count in sorted(groups.items(), key=lambda item: (-item[1], item[0]))[:50]:
            href = url(root, "advanced", **{**filters, "ref_source":source_module, "ref_module":target_module,
                                          "ref_field":pattern, "ref_state":"unresolved", "ref_evidence":""})
            group_rows.append(tr(e(module_label(source_module)),e(module_label(target_module)),e(pattern),str(count),
                                 f'<a href="{href}">Inspect field</a>'))
        supporting_groups += ('<details><summary>Unknown reference identity patterns ('+str(len(groups))+')</summary>'
                     '<p>Exact field paths, with list positions grouped. Showing the 50 largest patterns; use source and target filters to narrow the remainder. These are observations, not confirmed dependencies.</p>'
                     + table(("Source module","Target module","Field pattern","Observations",""),group_rows)+'</details>')
    named_gaps=Counter((r["source_module"],r["target_module"],field(r)) for _,r in selected
                       if named_target_without_positive_context(r))
    if named_gaps and workflow=="references" and not field_filter:
        supporting_groups += '<details open><summary>Named targets without positive alternative evidence ('+str(len(named_gaps))+')</summary>'+'<p>Grouped by exact source field. These require targeted evidence review; no identity or applicability is inferred.</p>'+table(("Source module","Target module","Field pattern","Observations",""),[
            tr(e(module_label(source_module)),e(module_label(target_module)),e(pattern),str(count),
               f'<a href="{url(root,"advanced",**{**filters,"ref_source":source_module,"ref_module":target_module,"ref_field":pattern,"ref_state":"unresolved","ref_context":"no_positive_context","ref_target_kind":"scalar"})}">Inspect field</a>')
            for (source_module,target_module,pattern),count in sorted(named_gaps.items(),key=lambda item:(-item[1],item[0]))[:50]], mobile_records=True)+'</details>'
    if named_gaps and workflow=="references" and not exact_target:
        target_groups={}
        for _,r in selected:
            if not named_target_without_positive_context(r):
                continue
            key=(r["target_module"],r["target"])
            group=target_groups.setdefault(key,{"count":0,"scopes":set(),"reasons":Counter(),"sources":set()})
            group["count"]+=1
            group["scopes"].add((r["persona"],r["scope"]))
            group["reasons"][r.get("target_evidence","unknown")]+=1
            group["sources"].add(r["source_module"])
        priority_groups = '<details open><summary>Distinct named targets without positive alternative evidence ('+str(len(target_groups))+')</summary>'+'<p>Grouped by exact module and target identity, across captured scopes and views. A shared identity is not proof of shared deployment or applicability.</p>'+table(("Target module","Exact target","Observations","Function/scope contexts","Source modules","Evidence reasons",""),[
            tr(e(module_label(module)),e(identity),str(group["count"]),str(len(group["scopes"])),
               e(", ".join(module_label(m) for m in sorted(group["sources"]))),
               e(", ".join(pretty(reason)+": "+str(count) for reason,count in sorted(group["reasons"].items()))),
               f'<a href="{url(root,"advanced",**{**filters,"ref_module":module,"ref_target":identity,"ref_target_kind":"scalar","ref_state":"unresolved","ref_context":"no_positive_context"})}">Review target</a>')
            for (module,identity),group in sorted(target_groups.items(),key=lambda item:(-len(item[1]["scopes"]),-item[1]["count"],item[0]))[:50]], mobile_records=True)+'</details>' + priority_groups
    rows = []
    for index, r in selected[offset:offset+50]:
        detail_url = url(root, "advanced", **params, reference_detail=index, binding=binding)
        control = f'<button class="quiet inspect-trigger" type="button" data-inspect data-inspect-url="{detail_url}">Inspect</button>'
        rows.append(tr(e(r["device"]), e(persona_label(r["persona"])),
                       f'{e(module_label(r["source_module"]))}<small>{e(r["source"])}</small>',
                       f'{e(module_label(r["target_module"]))}<small>{e(r["target"] if r["target"] is not None else str(r["target_member_count"])+" VLAN set members" if r.get("target_member_ranges") else "Unknown")}</small>',
                       status(r["status"]) + (f'<small>{e(pretty(r["target_evidence"]))}</small>' if r.get("target_evidence") else "")
                       + (f'<small>Individual target: {e(pretty(r["target_individual_status"]))}</small>' if r.get("target_individual_status") else "")
                       + (f'<small>Observed elsewhere: {e(", ".join(pretty(v) for v in sorted(positive_contexts(r))))}</small>' if positive_contexts(r) else "")
                       + (f'<small>Source conflict: {e(pretty(r["source_conflict_kind"]))}</small>' if r.get("source_conflict_kind") else "")
                       + (f'<small>Target conflict: {e(pretty(r["target_conflict_kind"]))}</small>' if r.get("target_conflict_kind") else "")
                       + (f'<small>Role VLAN name: {e(r["role_vlan_name_review"]["configured_name"])} · {e(pretty(r["role_vlan_name_review"]["status"]))}</small>' if r.get("role_vlan_name_review") else ""),
                       e("Keep reference; verify before profile removal" if r["status"] in ("observed","definition_observed") else
                         "Review configured set membership; not a missing definition by itself" if r["status"] == "not_observed" and reference_semantics(r) != "direct_or_unclassified" else
                         "Verify target profile and scope" if r["status"] == "not_observed" else "Collect or interpret missing reference evidence"),
                       finding_actions(control, copy_button(remediation_text(
                           r["device"], persona_label(r["persona"]),
                           module_label(r["source_module"]) + " / " + str(r["source"]),
                           module_label(r["target_module"]) + " / " + str(r["target"] if r["target"] is not None else "Unknown"),
                           pretty(r["status"]),
                           "Verify target profile and scope" if r["status"] == "not_observed" else "Collect or interpret missing reference evidence")))))
    return (controls + '<div id="reference-observations"><h3>Individual reference observations</h3>'
            + table(("Source scope", "Function", "Source", "Target", "State", "Suggested next step", ""), rows, mobile_records=True)
            + '</div>' + supporting_groups + priority_groups)




def policy_variant_detail(finding, root, name):
    variants = finding["variants"]
    if finding.get("comparison_kind") == "cross_function":
        detail = '<p>Literal comparisons across device functions. Schema equivalence, policy intent and applicability are not verified. No cross-function standard or migration is proposed.</p>'
        for pair in finding["comparisons"]:
            left, right = pair["left_variant"], pair["right_variant"]
            detail += '<h3>Variant ' + str(left) + ' versus ' + str(right) + '</h3>' + diff_table(pair["differences"], "Variant " + str(left), "Variant " + str(right))
        for i, variant in enumerate(variants, 1):
            detail += '<details><summary>Variant ' + str(i) + ' · ' + e(persona_label(variant["persona"])) + ' · ' + str(len(variant["devices"])) + ' devices</summary>' + property_table(variant["body"])
            detail += table(("Device", "Source evidence"), [tr(e(d["name"]), f'<a href="{url(root, "sources", snapshot=name, persona=d["persona"], device=d["scope"], module=finding["module"], identity=finding["identity"])}">Trace source</a>') for d in variant["devices"]]) + '</details>'
        for key, label in (("absent", "Count-confirmed absent within observed functions"), ("unknown", "Unqualified presence"), ("individual_conflicts", "Contradictory individual evidence")):
            detail += '<h3>' + label + '</h3>' + table(("Function", "Device", "Evidence"), [tr(e(persona_label(d["persona"])), e(d["name"]), raw(d) if key == "individual_conflicts" else "—") for d in finding[key]])
        return detail
    detail = '<p>The largest observed variant is a comparison reference only; it is not automatically an approved standard.</p>'
    for i, variant in enumerate(variants, 1):
        label = variant["body"].get("name") if isinstance(variant["body"], dict) else None
        detail += '<h3>Variant ' + str(i) + ' · ' + str(len(variant["devices"])) + ' devices' + ((' · ' + e(label)) if isinstance(label, str) and label else '') + '</h3>'
        if variant["differences"]:
            detail += diff_table(variant["differences"], "Largest variant", "This variant")
        detail += '<details><summary>Full captured settings</summary>' + property_table(variant["body"]) + '</details>'
        detail += '<details><summary>Affected devices (' + str(len(variant["devices"])) + ')</summary>' + table(("Device", "Source evidence"), [tr(e(d["name"]), f'<a href="{url(root, "sources", snapshot=name, persona=finding["persona"], device=d["scope"], module=finding["module"], identity=finding["identity"])}">Trace source</a>') for d in variant["devices"]]) + '</details>'
    distributions = finding.get("membership_distribution",{})
    detail += '<h3>Observed membership distribution</h3><p>Multiple variant numbers in one scope indicate mixed settings within that observed membership; a single variant does not establish approved policy or intentional exceptions.</p>'
    detail += table(("Membership type","Scope","Observed variants"),[
        tr(e(pretty(kind)),e(r["name"]),e(", ".join(map(str,r["variant_numbers"]))))
        for kind,records in distributions.items() for r in records])
    if finding.get("individual_conflicts"):
        detail += '<h3>Contradictory individual profile evidence</h3><p>These devices are excluded from qualified variant and absence counts.</p>'
        detail += table(("Device","Evidence"),[
            tr(e(r["name"]),raw(r)) for r in finding["individual_conflicts"]],search=True)
    detail += '<h3>Confirmed absent</h3>' + list_items([d["name"] for d in finding["absent"]])
    detail += '<h3>Unavailable or unqualified presence</h3>' + list_items([d["name"] for d in finding["unknown"]])
    return detail


def policy_rule_detail(finding):
    observations = finding["findings"]
    detail = '<p>Captured rule comparisons only. Actual resultant policy order, service and address expansion, device applicability and traffic behavior remain unverified.</p>'
    detail += '<h3>Captured locations</h3>' + list_items([v["name"] for v in finding["locations"]])
    if finding.get("individual_conflict"):
        detail += '<h3>Contradictory individual policy evidence</h3>' + raw(finding["individual_conflict"])
    if finding.get("schema_state"):
        detail += '<p>Policy schema: '+e(pretty(finding["schema_state"]))+'</p>'
    if finding.get("body_shape"):
        detail += '<p>Captured body shape: '+e(pretty(finding["body_shape"]))+'</p>'
    if finding.get("library_body_relation"):
        detail += '<p>Library body comparison: '+e(pretty(finding["library_body_relation"]))+'</p><p>Library values do not fill missing effective configuration fields.</p>'
    if finding.get("unsupported_reasons"):
        detail += '<h3>Unsupported rule observations</h3>'+table(("Reason","Rules"),[
            tr(e(pretty(reason)),str(count)) for reason,count in sorted(finding["unsupported_reasons"].items())])
    if finding.get("transport_evidence"):
        def clause_text(clause):
            if clause["state"]!="literal_observed":
                captured=clause.get("captured_fields",{})
                observed=", ".join(k+"="+str(captured[k]) for k in ("min","max","operator") if k in captured)
                preview=clause.get("conditional_single_port")
                suffix=f"; if EQ: {preview['port_ranges'][0][0]} (unverified)" if preview else ""
                return pretty(clause["state"])+(f" ({observed}; operator omitted{suffix})" if observed and captured.get("operator_present") is False else f" ({observed})" if observed else "")
            return str(clause["min"]) if "max" not in clause else str(clause["min"])+"–"+str(clause["max"])
        detail += '<h3>Captured transport clauses</h3><p>Literal port clauses and explicit protocol evidence only. Omitted ports remain not specified; other conditions and policy family can restrict packet matching.</p>'+table(("Position","Protocol","Source port","Destination port","Established","Evidence"),[
            tr(e(str(v.get("position"))),e(v.get("protocol","Unknown")),e(clause_text(v["source_port"])),e(clause_text(v["destination_port"])),
               e(str(v["established"]) if "established" in v else "Not specified"),e(pretty(v["status"]))) for v in finding["transport_evidence"]])
        from .policy_transport_review import transport_clause_relationships
        report = transport_clause_relationships(finding["transport_evidence"])
        if report["pairs"] or report["truncated"]:
            detail += '<details class="evidence-disclosure"><summary>Literal transport port relationships</summary><p>Compare explicit ports on the same source or destination axis and protocol. These are component relationships, not complete rule matches or proof of shadowing.</p>'
            def port_bounds(bounds):
                return str(bounds[0]) if bounds[0] == bounds[1] else str(bounds[0])+"-"+str(bounds[1])
            detail += table(("Rule A","Rule B","Protocol","Port field","Shared ports","Relationship"),[
                tr(e(str(item["left_position"]))+'<small>Index '+str(item["left_index"])+'</small>',
                   e(str(item["right_position"]))+'<small>Index '+str(item["right_index"])+'</small>',
                   e(item["protocol"]),e(pretty(item["axis"])),e(port_bounds(item["intersection"])),
                   e(pretty(item["relationship"]))) for item in report["pairs"]],search=len(report["pairs"])>30)
            if report["truncated"]:
                detail += '<p class="note">Transport component comparison limit reached.</p>'
            detail += '</details>'
        detail += raw(finding["transport_evidence"],"Full private transport evidence")
    if finding.get("service_definition_evidence"):
        from .policy_service_review import grouped_service_evidence
        evidence=grouped_service_evidence(finding["service_definition_evidence"])
        detail += '<h3>Referenced network service definitions</h3><p>Exact captured scope or Library evidence. Literal protocol and ports describe the referenced definition, not the complete policy predicate.</p>'
        detail += '<p>Repeated exact evidence is grouped across locations. Captured protocol numbers, ALG types and bounds are not complete matching predicates.</p>'
        detail += table(("Locations","Rule position","Service","Evidence","Definition components"),[
            tr(str(len(group["locations"]))+' captured contexts',e(str(ref.get("position"))),e(ref.get("service") or "Unknown"),e(pretty(ref["status"])),
               (property_table(ref["literal_service"]) if ref.get("literal_service") else property_table(ref.get("protocol_only",ref.get("captured_components",{}))) if ref.get("captured_components") else e("Unknown"))
               + ('<small>Conditional exact port if omitted operator means EQ (unverified)</small>'+property_table(ref["conditional_single_port"]) if ref.get("conditional_single_port") else ""))
            for group in evidence for ref in group["references"]])
        from .policy_service_review import service_component_relationships
        detail += '<h3>Referenced service port relationships</h3><p>Compare only explicit TCP/UDP port sets in the same captured context. Source, destination, rule order, other conditions and action behavior are not established by these comparisons.</p>'
        pairs=[]
        limited=False
        for group in evidence:
            report=service_component_relationships(group["references"],limit=max(0,1000-len(pairs)))
            limited |= report["truncated"]
            pairs.extend((group,item) for item in report["pairs"])
        def ports(ranges):
            return ", ".join(str(a) if a==b else str(a)+"-"+str(b) for a,b in ranges)
        detail += table(("Contexts","Rule / service A","Rule / service B","Protocol","Shared ports","Relationship"),[
            tr(str(len(group["locations"])),e(str(item["left_position"])+" / "+item["left_service"])+'<small>Captured index '+str(item["left_index"])+'</small>',
               e(str(item["right_position"])+" / "+item["right_service"])+'<small>Captured index '+str(item["right_index"])+'</small>',
               e(item["protocol"].upper()),e(ports(item["intersection"])),e(pretty(item["relationship"])))
            for group,item in pairs],search=len(pairs)>30)
        if limited:
            detail += '<p class="note">Component comparison limit reached; additional relationships may exist.</p>'
        from .policy_service_review import protocol_reference_relationships
        protocols=[]
        protocol_limited=False
        for group in evidence:
            report=protocol_reference_relationships(group["references"],limit=max(0,1000-len(protocols)))
            protocols.extend((group,item) for item in report["pairs"])
            protocol_limited|=report["truncated"]
        if protocols or protocol_limited:
            detail += '<h3>Referenced protocol-only service relationships</h3><p>Equal captured numeric protocol identifiers do not establish complete rule matching or equivalent service behavior.</p>'+table(
                ("Contexts","Rule / service A","Rule / service B","IP protocol"),[
                tr(str(len(group["locations"])),e(str(item["left_position"])+" / "+item["left_service"])+
                   '<small>Captured index '+str(item["left_index"])+'</small>',
                   e(str(item["right_position"])+" / "+item["right_service"])+
                   '<small>Captured index '+str(item["right_index"])+'</small>',str(item["ip_protocol_number"]))
                for group,item in protocols],search=len(protocols)>30)
            if protocol_limited:
                detail += '<p class="note">Protocol reference comparison limit reached.</p>'
        detail += raw(evidence,"Full private grouped service evidence (all locations)")
    if finding.get("network_group_evidence"):
        from .policy_network_group_review import grouped_network_group_evidence
        evidence = grouped_network_group_evidence(finding["network_group_evidence"])
        detail += '<h3>Referenced network groups</h3><p>Trace documented exclusion identities in the same captured effective scope or Library. Inversion, address family and item counts are literal observations. Missing flags are not defaults. Address, port, interface and other match semantics remain unverified.</p>'
        def chain_summary(ref):
            return " → ".join(node["identity"] for node in ref["chain"]) or "Unavailable"
        def components(ref):
            return "".join("<small>"+e(node["identity"])+"</small>"+property_table(node["components"]) for node in ref["chain"])
        detail += table(("Contexts","Condition field","Group","Evidence","Exclusion chain","Captured components"),[
            tr(str(len(group["locations"])), e(" / ".join(map(str,ref["path"]))), e(ref["group"] or "Unknown"),
               e(pretty(ref["status"])), e(chain_summary(ref)), components(ref))
            for group in evidence for ref in group["references"]])
        from .policy_network_group_review import literal_group_relationships
        detail += '<details class="evidence-disclosure"><summary>Literal address component relationships</summary><p>Explicit HOST and NETWORK items in observed reference chains, including exclusion targets. Exclusion links identify captured references only; exclusions, inversion, default-host, VLAN overrides and other items are not evaluated. These are not effective group match sets or policy overlaps.</p>'
        pairs=[]
        limited=False
        for group in evidence:
            report=literal_group_relationships(group["references"],limit=max(0,1000-len(pairs)))
            limited |= report["truncated"]
            pairs.extend((group,item) for item in report["pairs"])
        detail += table(("Contexts","Group / item A","Group / item B","Shared addresses","Relationship"),[
            tr(str(len(group["locations"])),e(item["left"]+" / "+item["left_item"]["value"])+'<small>Index '+str(item["left_item"]["index"])+'</small>',
               e(item["right"]+" / "+item["right_item"]["value"])+'<small>Index '+str(item["right_item"]["index"])+'</small>',
               e(" – ".join(dict.fromkeys(item["intersection"]))),e(pretty(item["relationship"]))+
               ('<small>Group A excludes B (captured reference)</small>' if item["left_excludes_right"] else "")+
               ('<small>Group B excludes A (captured reference)</small>' if item["right_excludes_left"] else ""))
            for group,item in pairs],search=len(pairs)>30)
        if limited:
            detail += '<p class="note">Literal component comparison limit reached.</p>'
        detail += '</details>'
        from .policy_network_group_review import literal_group_unions
        union_rows=[]
        union_limited=False
        excluded_lists=0
        for group in evidence:
            report=literal_group_unions(group["references"],limit=max(0,1000-len(union_rows)))
            union_limited |= report["truncated"]
            excluded_lists += report["unqualified_component_lists"]
            union_rows.extend((group,row) for row in report["pairs"])
        detail += '<details class="evidence-disclosure"><summary>Aggregate literal address component relationships</summary><p>Compare the unions of fully parsed literal address lists, not effective group match sets. Exclusion, inversion, failover and rule context are not evaluated. '+str(excluded_lists)+' incomplete or ambiguous component lists excluded across captured contexts.</p>'
        detail += table(("Contexts","Group A","Group B","Shared address count","Literal union relationship"),[
            tr(str(len(group["locations"])),e(row["left"])+'<small>'+str(row["left_items"])+' items</small>',
               e(row["right"])+'<small>'+str(row["right_items"])+' items</small>',
               e(row["intersection_address_count"]),e(pretty(row["relationship"])))
            for group,row in union_rows],search=len(union_rows)>30)
        if union_limited:
            detail += '<p class="note">Aggregate component comparison limit reached.</p>'
        detail += '</details>'
        from .policy_network_group_review import explicit_exclusion_review
        exclusions=[]
        unqualified=0
        limited=False
        for group in evidence:
            report=explicit_exclusion_review(group["references"],limit=max(0,1000-len(exclusions)))
            exclusions.extend((group,row) for row in report["rows"])
            unqualified+=report["unqualified"]
            limited|=report["truncated"]
        if exclusions or unqualified:
            detail += '<details class="evidence-disclosure"><summary>Explicit single-level address subtraction</summary><p>Literal HOST/NETWORK arithmetic for same-family definitions with explicit inversion and failover disabled. Nested exclusions, unknown settings and unsupported items are not evaluated. '+str(unqualified)+' unqualified observations. Actual matching remains unverified.</p>'
            detail += table(("Contexts","Group","Excluded group","Original addresses","Removed","Remaining"),[
                tr(str(len(group["locations"])),e(row["group"]),e(row["excluded_group"]),
                   e(row["original_address_count"]),e(row["removed_address_count"]),e(row["remaining_address_count"]))
                for group,row in exclusions],search=len(exclusions)>30)
            if limited:
                detail += '<p class="note">Exclusion comparison limit reached.</p>'
            detail += raw([row for _,row in exclusions],"Private literal subtraction results")+'</details>'
        detail += raw(evidence,"Full private network group definitions and locations")
    if finding.get("unsupported_predicate_shapes"):
        detail += '<h3>Unsupported predicate structure</h3><p>These fixed categories describe captured shapes, not matching semantics.</p>'+table(("Reason","Condition type","Rule type","Source","Destination","Additional sections","Rules"),[
            tr(e(pretty(v["reason"])),e(pretty(v["condition_shape"])),e(v["rule_kind"]),e(v["source_kind"]),e(v["destination_kind"]),
               e(", ".join(pretty(k) for k in ("service_fields","transport_fields","header_fields","additional_fields") if v[k]) or "None"),str(v["rules"]))
            for v in finding["unsupported_predicate_shapes"]])
    if finding.get("structural_condition_pairs"):
        detail += '<h3>Identical unsupported condition records</h3><p>Exact captured condition bodies only. No packet overlap or shadowing claim.</p>'
        for pair in finding["structural_condition_pairs"]:
            detail += '<h4>'+e(str(pair["earlier_position"]))+' / '+e(str(pair["later_position"]))+' · '+e("Same action body" if pair["same_action_body"] else "Different action bodies")+'</h4>'+property_table(pair["earlier"])+property_table(pair["later"])
    if finding.get("structural_condition_pairs_truncated"):
        detail += '<p class="note">Structural comparison limit reached.</p>'
    if finding.get("acl_unsupported_reasons"):
        detail += '<h3>ACL predicate rejection details</h3>'+table(("Reason","Rules"),[
            tr(e(pretty(reason)),str(count)) for reason,count in sorted(finding["acl_unsupported_reasons"].items())])
    if finding.get("combined_prefix_coverage") or finding.get("combined_prefix_coverage_truncated"):
        detail += '<h3>Combined literal destination coverage</h3><p>Earlier prefixes collectively cover a later destination in the same source role and VRF. This is a mathematical address relationship, not verified shadowing or a removal recommendation.</p>'
        detail += table(("Later rule","Context","Earlier components","Observed actions"),[
            tr(e(str(row["later_position"]))+'<small>'+e(row["later_network"])+'</small>',
               e(row["source_role"])+'<small>VRF: '+e(row["vrf"])+'</small>',
               '<br>'.join(e(str(item["position"])+" · "+item["network"]+" · "+item["action"]) for item in row["earlier_components"]),
               e("All match later action" if row["all_observed_actions_match"] else "Different actions present"))
            for row in finding.get("combined_prefix_coverage",[])],search=len(finding.get("combined_prefix_coverage",[]))>30)
        if finding.get("combined_prefix_coverage_truncated"):
            detail += '<p class="note">Combined prefix comparison limit reached.</p>'
    predicate = finding.get("explicit_predicate_review")
    if predicate and (predicate["qualified_rules"] or predicate["truncated"]):
        detail += '<h3>Explicit multidimensional transport predicates</h3><p>'+str(predicate["qualified_rules"])+' qualified rules; '+str(predicate["unqualified_rules"])+' outside this explicit subset. Both port axes, protocol, role/any criteria and matching TCP established settings are required. Relationships describe captured predicates, not resultant device enforcement or safe rule removal.</p>'
        def ports(value):
            return str(value[0]) if value[0] == value[1] else str(value[0])+" – "+str(value[1])
        detail += table(("Earlier / later position","Protocol","Source ports in common","Destination ports in common","Relationship","Action bodies"),[
            tr(e(str(row["earlier_position"])+" / "+str(row["later_position"])),
               e(row["earlier_predicate"]["protocol"]),
               e(ports(row["intersections"]["source_ports"])),e(ports(row["intersections"]["destination_ports"])),
               e(pretty(row["relationship"])),e("Same" if row["same_action_body"] else "Different"))
            for row in predicate["pairs"]],search=len(predicate["pairs"])>30)
        if predicate["truncated"]:
            detail += '<p class="note">Explicit predicate comparison limit reached.</p>'
        combined=predicate.get("combined_port_coverage",{})
        if combined.get("findings") or combined.get("truncated"):
            detail += '<h4>Combined earlier port coverage</h4><p>Multiple earlier explicit predicates cover both port axes of the later predicate. This does not establish rule shadowing or safe removal.</p>'
            detail += table(("Later rule","Earlier witness positions","Protocol","Witness actions"),[
                tr(str(row["later_position"]),e(", ".join(map(str,row["earlier_positions"]))),e(row["protocol"]),
                   "All match later action" if row["all_witness_actions_match_later"] else "Different action bodies")
                for row in combined["findings"]],search=len(combined["findings"])>30)
            if combined["truncated"]:
                detail += '<p class="note">Combined port coverage work limit reached.</p>'
        detail += raw(predicate,"Full explicit predicate review")
    detail += '<h3>Rule comparisons</h3>'
    for item in observations:
        earlier = item.get("earlier_position", item.get("earlier_index"))
        later = item.get("later_position", item.get("later_index"))
        detail += '<h4>' + e(pretty(item["status"])) + ' · ' + e(str(earlier)) + ' / ' + e(str(later)) + '</h4>'
        if item["status"] == "identical_unsupported_security_rule_body":
            detail += '<p>Identical captured rule fields except position. Predicate semantics are unsupported; this is not a shadowing or removal recommendation.</p>'
        if "condition_relationship" in item:
            detail += '<p>Match relationship: '+e(pretty(item["condition_relationship"]))+'. Partial overlaps are not full shadowing.</p>'
        if "coverage" in item:
            detail += '<p>' + e(pretty(item["coverage"])) + ' · ' + e(item["earlier_network"]) + ' / ' + e(item["later_network"]) + ' · counter setting: ' + e(pretty(item["counter_setting"])) + '</p>'
        detail += '<p>Earlier rule</p>' + property_table(item["earlier"]) + '<p>Later rule</p>' + property_table(item["later"])
    if finding["truncated"]:
        detail += '<p class="note">Comparison limit reached; additional relationships may exist.</p>'
    preview=finding.get("conditional_security_preview")
    if preview is not None:
        detail += '<details><summary>Conditional security preview · '+str(len(preview["findings"]))+' candidate relationships</summary><p>The captured default security rule structure can be compared conditionally. The outer policy type is missing and no type is inferred. These are not qualified effective findings.</p>'+policy_rule_detail({**preview,"locations":[]})+'</details>'
    return detail


def policy_sequence_detail(report):
    detail = '<p>Observed policy-group order. Cross-policy matches are candidates only; role applicability and resultant device policy remain unverified.</p>'
    detail += '<p>Target context: '+e(pretty(report.get("target_context","unknown")))+'</p>'
    detail += table(("Position", "Referenced policy", "Visibility", "Qualified rules", "Unsupported rules"), [
        tr(str(ref["position"]), e(ref["name"]), badge(pretty(ref["status"]))
           + ('<small>'+e(pretty(ref["schema_state"]))+'</small>' if ref.get("schema_state") else ""),
           str(ref.get("qualified_rule_count", "Unknown")) + ('<small>Conditional predicates: '+str(ref["conditional_security_predicate_count"])+'</small>' if "conditional_security_predicate_count" in ref else ""), str(ref.get("unsupported_rule_count", "Unknown")))
        for ref in report["references"]])
    alternatives = [(ref, obs) for ref in report["references"] for obs in ref.get("alternative_observations", [])]
    if alternatives:
        detail += '<h3>Other captured policy identities</h3><p>Exact names in these contexts are observations only. They do not establish applicability to this sequence.</p>' + table(("Policy","Context","Function","Evidence"), [
            tr(e(ref["name"]),e(pretty(obs["context"])),e(persona_label(obs.get("persona",""))),e(pretty(obs["status"]))) for ref,obs in alternatives])
    for ref in report["references"]:
        if ref.get("individual_conflict"):
            detail += '<h3>Contradictory policy target: '+e(ref["name"])+'</h3>'+raw(ref["individual_conflict"])
    for finding in report["findings"]:
        detail += '<p>Match relationship: '+e(pretty(finding.get("condition_relationship","unverified")))+'</p>'
        detail += '<h4>' + e(finding["earlier_policy"]) + ' → ' + e(finding["later_policy"]) + '</h4><p>' + e("Same action body" if finding["same_action"] else "Different action bodies") + '</p>'
        detail += '<p>Earlier rule</p>' + property_table(finding["earlier_rule"]) + '<p>Later rule</p>' + property_table(finding["later_rule"])
    explicit=report.get("explicit_predicate_pairs",[])
    if explicit or report.get("explicit_predicate_truncated"):
        detail += '<h3>Cross-policy explicit transport predicates</h3><p>Both port axes and explicit role/protocol criteria are compared within the captured sequence. Device and role applicability are not verified.</p>'
        detail += table(("Earlier policy / rule","Later policy / rule","Protocol","Relationship","Action bodies"),[
            tr(e(row["earlier_policy"])+'<small>Rule '+str(row["earlier_rule_position"])+'</small>',
               e(row["later_policy"])+'<small>Rule '+str(row["later_rule_position"])+'</small>',
               e(row["protocol"]),e(pretty(row["relationship"])),e("Same" if row["same_action_body"] else "Different"))
            for row in explicit],search=len(explicit)>30)
        detail += raw(explicit,"Full cross-policy predicate evidence")
        if report.get("explicit_predicate_truncated"):
            detail += '<p class="note">Cross-policy explicit predicate comparison limit reached.</p>'
    combined=report.get("combined_cross_policy_coverage",{})
    if combined.get("findings") or combined.get("truncated"):
        detail += '<h3>Combined earlier cross-policy port coverage</h3><p>Multiple earlier policy occurrences collectively cover the two explicit port axes; no resultant enforcement is inferred.</p>'
        def occurrence(row):
            return row["policy"]+" / "+str(row["rule_position"])
        detail += table(("Later policy / rule","Earlier witnesses","Protocol","Action bodies"),[
            tr(e(occurrence(row["later_occurrence"])),e(", ".join(occurrence(r) for r in row["earlier_occurrences"])),
               e(row["protocol"]),e("All match later action" if row["all_witness_actions_match_later"] else "Different action bodies"))
            for row in combined["findings"]],search=len(combined["findings"])>30)
        if combined["truncated"]:
            detail += '<p class="note">Combined cross-policy work limit reached.</p>'
    if report["truncated"]:
        detail += '<p class="note">Comparison limit reached; more relationships may exist.</p>'
    if report["status"] != "order_observed":
        detail += raw(report["entries"], "Unqualified entries")
    preview = report.get("library_preview")
    if preview is not None:
        detail += '<details><summary>Library-only definition preview · '+str(len(preview["findings"]))+' candidate overlaps</summary><p>This is a hypothetical comparison using the observed order and Library definitions only. It is not an effective device policy and cannot establish deployment or actual behavior.</p>'+policy_sequence_detail({**preview,"target_context":"library_definition_only"})+'</details>'
    return detail



def policy_evidence_view(workspace, root, name, bundle, query):
    from .review_dispositions import snapshot_binding, digest
    kind = query.get("policy_detail") or query.get("policy_evidence")
    expected = {"variants": "variants", "rules": "rules", "sequences": "rules"}
    if kind not in expected or query.get("workflow") != expected[kind]:
        raise ValueError("Invalid policy evidence workflow")
    if query.get("binding") != digest([snapshot_binding(workspace, name, bundle), kind]):
        raise ValueError("Policy evidence changed; reopen the worklist")
    records = workspace.policy_snapshot(bundle, kind)
    try:
        index = int(query["index"])
    except (ValueError, TypeError, KeyError):
        raise ValueError("Invalid policy evidence selector") from None
    if not 0 <= index < len(records):
        raise ValueError("Unknown policy evidence")
    record = records[index]
    if kind == "variants":
        label, content = record["identity"], policy_variant_detail(record, root, name)
    elif kind == "rules":
        label, content = record["identity"], policy_rule_detail(record)
    else:
        label, content = "Policy sequence", policy_sequence_detail(record)
    if query.get("policy_evidence"):
        return page("Policy evidence", intro("Policy evidence", label) + content, workspace.nav(name))
    return '<template data-advisor-evidence><div class="inspector-title"><h2>' + e(label) + '</h2></div>' + content + '</template>'


def policy_evidence_filters():
    from .policy_service_review import SERVICE_STATES
    from .policy_transport_review import TRANSPORT_STATES
    from .policy_clause_evidence import CLAUSE_FILTERS
    from .policy_network_group_review import NETWORK_GROUP_STATES
    return {"": "All policy bodies", **CLAUSE_FILTERS,
            **{"network_group:"+state: "Network group: "+pretty(state) for state in NETWORK_GROUP_STATES},
            **{"service:"+state: "Service: "+pretty(state) for state in SERVICE_STATES},
            **{"transport:"+state: "Transport: "+pretty(state) for state in TRANSPORT_STATES}}


def policy_evidence_count(group, selector):
    """Count matching captured occurrences, not unique defects or rules."""
    if selector not in policy_evidence_filters():
        raise ValueError("Unknown policy evidence filter")
    if not selector:
        return 1
    if selector.startswith("clause:"):
        from .policy_clause_evidence import policy_clause_gaps, clause_review_counts
        return clause_review_counts(policy_clause_gaps([group]))[selector]
    kind, state = selector.split(":", 1)
    if kind in ("service", "network_group"):
        key = "service_definition_evidence" if kind == "service" else "network_group_evidence"
        records = (ref for location in group.get(key, []) for ref in location["references"])
    else:
        records = group.get("transport_evidence", [])
    return sum(row["status"] == state for row in records)


# An empty worklist says what was checked. It never claims the network is clean.
PANEL_EMPTY = {
    "ports": "No repeated port settings found in the ports this snapshot could read.",
    "shadow": "No replaced settings found where both scopes could be compared.",
    "variants": "No profiles with the same name and different settings found in the captured data.",
    "rules": "No policy rules could be read in this snapshot. Coverage shows what was collected.",
    "duplicates": "No Library profiles with identical settings found in the captured Library.",
}


def engineering_view(workspace, query):
    if query.get("workflow") == "port-designer":
        from .port_profile_designer_view import port_designer_view
        return port_designer_view(workspace,query)
    if query.get("workflow") == "acl-flow":
        from .role_acl_flow_view import role_acl_flow_view
        return role_acl_flow_view(workspace,query)
    if query.get("workflow") == "flow":
        from .policy_flow_view import policy_flow_view
        return policy_flow_view(workspace,query)
    from .advanced_review import library_usage, preferred_duplicate
    from .central_tool import field_differences
    loaded, empty = load(workspace, query, "Engineering review", "advanced", presets=False)
    if empty:
        return empty
    root, name, bundle, picker = loaded
    if "policy_detail" in query or "policy_evidence" in query:
        return policy_evidence_view(workspace, root, name, bundle, query)
    data = workspace.advanced_snapshot(bundle)
    reference_rows = {"references": [], "resolved": []}
    for ref in data["references"]:
        key = "resolved" if ref["status"] in ("observed", "definition_observed") else "references"
        reference_rows[key].append(ref)
    if "reference_detail" in query or "reference_export" in query:
        workflow = query.get("workflow")
        if workflow not in reference_rows:
            raise ValueError("Unknown reference workflow")
        return reference_worklist(workspace, root, name, bundle, query, reference_rows[workflow], workflow)
    # Group the same winning/higher scope and bodies across devices instead of repeating rows.
    grouped = {}
    from .central_tool import canonical
    for rec in data["shadowed"]:
        key = (rec["persona"], rec["module"], rec["identity"], rec["winning_scope_id"], rec["higher_scope_id"],
               canonical(rec["effective"]), canonical(rec["higher_body"]))
        grouped.setdefault(key, []).append(rec)
    variants = workspace.policy_snapshot(bundle, 'variants')
    rules = workspace.policy_snapshot(bundle, 'rules')
    counts = {"ports": len(data["port_groups"]), "shadow": len(grouped) + len(data.get("precedence_conflicts", [])), "variants": len(variants),
              "rules": len(rules), "duplicates": len(data["library_duplicates"]),
              **{key: len(rows) for key, rows in reference_rows.items()}}
    selected = query.get("workflow", "")
    if selected not in counts:
        selected = next((key for key in ("duplicates", "ports", "shadow", "references", "variants", "rules", "resolved") if counts[key]), "ports")
    from .optimization_worklist import engineering_group_id
    selected_group = query.get("group", "")
    from .review_dispositions import snapshot_binding
    binding = snapshot_binding(workspace, name, bundle)
    detail_only = query.get("detail") == "1"
    if detail_only and (selected not in ("duplicates", "ports") or not selected_group or query.get("binding") != binding):
        raise ValueError("Finding or snapshot changed; reopen the worklist")
    def policy_control(kind, index, label):
        from .review_dispositions import digest
        params = {"snapshot":name, "workflow":"variants" if kind=="variants" else "rules",
                  "index":index, "binding":digest([binding,kind])}
        endpoint = url(root,"advanced",**params,policy_detail=kind)
        href = url(root,"advanced",**params,policy_evidence=kind)
        return (f'<button type="button" class="quiet inspect-trigger" data-inspect data-inspect-url="{endpoint}">{e(label)}</button>'
                f'<noscript><a href="{href}">{e(label)}</a></noscript>')
    def review_button(workflow, record, label, action):
        group = engineering_group_id(workflow, record)
        href = url(root, "advanced", snapshot=name, workflow=workflow, group=group)
        detail_url = url(root, "advanced", snapshot=name, workflow=workflow, group=group, detail="1", binding=binding)
        return (f'<button type="button" class="secondary" data-inspect data-inspect-url="{detail_url}">{e(action)}</button>'
                f'<noscript><a href="{href}">{e(label)}: {e(action)}</a></noscript>')
    panels = []
    def panel(key, label, hint, headers, rows, count):
        content = (f'<section data-panel="{key}" data-group="engineering"><p class="filter-hint">{e(hint)}</p>'
                   + table(headers, rows, search=True, empty_text=PANEL_EMPTY.get(key, "")) + '</section>') if key == selected else ""
        panels.append((key, label, count, content))
    rows = []
    if selected == "ports":
        for record in sorted(data["port_groups"], key=lambda r: (-len(r["ports"]), r["persona"])):
            if selected_group and engineering_group_id("ports", record) != selected_group:
                continue
            ports = record["ports"]
            matches = record.get("matching_library_profiles", [])
            devices = sorted({p["device"] for p in ports})
            settings = record["portable_settings"]
            label = port_group_label(settings)
            dependencies = port_dependency_rows(record)
            unresolved = sum(r["status"] != "observed" for r in dependencies)
            match_usage = library_usage(bundle, "sw-port-profiles", [m["identity"] for m in matches], data["references"])
            contradicted = record.get("conflicting_library_matches", [])
            evidence_conflict = bool(contradicted or any(v["status"] == "individual_evidence_conflict" for v in record["conversion_review"])
                                     or any(v["status"] == "individual_evidence_conflict" for m in matches for v in m["visibility"]))
            preferred = None if evidence_conflict else (preferred_duplicate(match_usage) if len(match_usage) > 1 else next(iter(match_usage), None))
            library_available = record["library_status"] == "list_parsed"
            target = preferred or ("Resolve contradictory evidence" if evidence_conflict else "Choose matching profile" if matches else "New profile candidate" if library_available else "Library unavailable")
            action = ("Resolve contradictory port or Library evidence" if evidence_conflict else
                      "Review unsupported settings first" if record["unsupported_fields"] else
                      "Verify saved port configuration" if any(v["status"] != "exact_saved_effective_match" for v in record["conversion_review"]) else
                      "Resolve dependency evidence" if unresolved else
                      "Review existing profile assignment" if matches else
                      "Review a new reusable profile" if library_available else "Retrieve Library definitions first")
            device_summary = Counter(p["device"] for p in ports)
            if selected_group:
                visibility = []
                for match in matches:
                    visibility_counts = Counter(v["status"] for v in match["visibility"])
                    visibility.append(tr(e(match["identity"]), *usage_cells(match_usage[match["identity"]]),
                                         e(f'{visibility_counts["matching"]}/{len(devices)} matching; {visibility_counts["unknown"]} unknown; {visibility_counts["individual_evidence_conflict"]} conflicting')))
                mapping = table(("Device", "Port", "Description", "Proposed profile"), [
                    tr(e(p["device"]), e(p["port"]), e(p.get("description") or "—"),
                       '<span data-port-target>' + e(preferred or "Not selected") + '</span>') for p in ports], search=len(ports) > 30)
                conversion = record["conversion_review"]
                conversion_rows = []
                for item in conversion:
                    detail = ('<h3>Saved port settings</h3>' + property_table(item["saved"])
                              + '<h3>Effective port settings</h3>' + property_table(item["effective"])
                              + '<h3>Shared fields to review</h3>' + list_items(item["proposed_shared_fields"])
                              + '<h3>Saved fields to retain locally</h3>' + property_table(item["retained_local_fields"])
                              + '<h3>Saved shared settings versus candidate</h3>' + diff_table(item["saved_vs_shared"], "Saved", "Candidate"))
                    if item.get("individual_conflicts"):
                        detail += "<h3>Contradictory individual port evidence</h3>" + raw(item["individual_conflicts"])
                    conversion_rows.append(tr(e(item["device"]), e(item["port"]), badge(pretty(item["status"])),
                                              e(", ".join(item["proposed_shared_fields"]) or "None observed"),
                                              e(", ".join(item["retained_local_fields"]) or "None observed"),
                                              inspect(item["port"], detail, "Compare")))
                conversion_table = table(("Device", "Port", "Saved evidence", "Shared field candidates", "Retain locally", ""), conversion_rows, search=True)
                chooser = ""
                if matches and not evidence_conflict:
                    chooser = ('<label>Profile to review<select data-port-profile aria-label="Profile to review">'
                               + '<option value="">Choose matching profile</option>' + "".join(
                                   f'<option value="{e(m["identity"])}"{" selected" if m["identity"] == preferred else ""}>{e(m["identity"])}</option>'
                                   for m in matches) + '</select></label>')
                details = ('<div class="review-decision"><div><strong>' + e(action) + '</strong><p>Preserve every port identity and description. This is a review preview, not an executable change.</p></div></div>'
                           + '<div class="comparison-summary">' + badge(f"{len(ports)} ports", "info") + badge(f"{len(devices)} devices", "neutral")
                           + (badge(f"{unresolved} unresolved dependencies", "warn") if unresolved else badge(f"{len(dependencies)} observed dependencies", "neutral")) + '</div>'
                           + '<h3>Shared configuration</h3>' + property_table(settings)
                           + ('<h3>Matching Library profiles</h3>' + table(("Profile", "Assignments", "Shared devices", "References", "Unknown reads", "Visibility on affected devices"), visibility) if matches else
                              '<p class="note">' + e("No exact Library match in captured profiles." if library_available else "Library coverage unavailable; an existing profile may be present.") + '</p>')
                           + ('<h3>Contradictory matching Library definitions</h3>' + raw(contradicted) if contradicted else "")
                           + ('<p class="note">Resolve contradictory evidence before selecting a target. No profile is selected.</p>' if evidence_conflict else "")
                           + '<div data-port-review><h3>Proposed port mapping</h3>' + chooser + mapping
                           + '<h3>Per-port conversion evidence</h3><p>These fields are candidates for review, not instructions to delete them. Saved/effective differences or unsupported settings require separate validation.</p>'
                           + conversion_table + '</div>'
                           + ('<h3>Unsupported fields</h3>' + list_items(record["unsupported_fields"]) if record["unsupported_fields"] else "")
                           + ('<details' + (' open' if unresolved else '') + '><summary>Port dependencies</summary>' +
                              table(("Device", "Port", "Target", "Evidence"), [tr(e(r["device"]), e(r["source"]),
                                  e(module_label(r["target_module"]) + " / " + str(r["target"] if r["target"] is not None else "Unresolved")), status(r["status"]))
                                  for r in sorted(dependencies, key=lambda r: r["status"] == "observed")], search=len(dependencies) > 30) + '</details>' if dependencies else '<p class="note">No dependencies observed; reference coverage is incomplete.</p>')
                           + '<details><summary>Validation required</summary>' + list_items(record.get("blockers", [])) + '</details>' + raw(record))
                control = inspect(label, details, "Review mapping")
                if detail_only:
                    return control.replace("<template>", '<template data-advisor-evidence>', 1)
            else:
                control = review_button("ports", record, label, "Review mapping")
            device_names = ", ".join(f"{dev} ({device_summary[dev]})" for dev in devices[:2])
            if len(devices) > 2:
                device_names += f" +{len(devices)-2} more"
            rows.append(tr(f'<strong>{e(label)}</strong><small>{e(persona_label(record["persona"]))}</small>',
                           f'<strong>{len(ports)} ports</strong><small>{e(device_names)}</small>',
                           f'<strong>{e(target)}</strong>' + (f'<small>{len(matches)} matching Library profiles</small>' if matches else ""),
                           badge(action, "warn" if evidence_conflict or record["unsupported_fields"] or unresolved or not library_available else "info"),
                           control))
    panel("ports", "Repeated port settings", "Review shared settings, choose a reusable profile and verify port mappings and dependencies.",
          ("Shared configuration", "Affected ports", "Proposed target", "Next step", ""), rows, counts["ports"])
    rows = []
    if selected == "shadow":
        for members in grouped.values():
            r = members[0]
            same = r["relationship"] == "same_body"
            why = ("The applied profile has identical settings to the higher-scope profile. The lower-scope definition may be redundant, but removing it could expose a different intermediate definition."
                   if same else "The applied profile takes precedence over a different higher-scope profile. This is normal inheritance behavior and may be intentional.")
            details = '<h3>Why this appears</h3><p>' + e(why) + '</p><h3>Applied vs higher-scope settings</h3>' + diff_table(field_differences(r["effective"], r["higher_body"]), "Applied configuration", "Higher scope") + '<h3>Devices using the applied definition</h3>' + list_items([v["device"] for v in members]) + '<p class="note">Do not remove the higher-scope profile merely because it is overridden on these devices. Other devices may still depend on it.</p>' + raw(members)
            if r["winning_scope_kind"] == "device":
                details += f'<p><a href="{url(root, "overrides", snapshot=name, persona=r["persona"], device=r["scope"], module=r["module"])}">Compare this device with Global</a></p>'
            rows.append(tr(f'<strong>{e(title_profile(r["identity"], r["effective"]))}</strong><small>{e(module_label(r["module"]))}</small>',
                           e(r["winning_scope"]), e(r["higher_scope"]), str(len({v["scope"] for v in members})),
                           badge("Identical settings" if same else "Different settings", "neutral"),
                           e("Review lower-scope redundancy" if same else "Retain if intentional"), inspect(r["identity"], details)))
    panel("shadow", "Replaced settings", "Shows which configuration takes precedence over a higher-scope definition. This is normal inheritance, not necessarily a problem. Identical definitions may warrant reviewing the lower-scope copy; do not delete the higher-scope profile.",
          ("Profile", "Applied from", "Higher-scope definition", "Devices", "Settings compared", "Suggested next step", ""), rows, counts["shadow"])
    if selected == "shadow" and data.get("precedence_conflicts"):
        conflicts = data["precedence_conflicts"]
        section = '<section><h2>Contradictory scope evidence</h2><p>' + str(len(conflicts)) + ' observations excluded from qualified precedence comparisons. Review the exact source chain before choosing a remediation.</p>' + table(("Device", "Profile", "Conflicting scope", "Evidence"), [
            tr(e(r["device"]), e(module_label(r["module"])+" / "+r["identity"]), e(r["conflicting_scope_name"]),
               f'<a href="{url(root,"sources",snapshot=name,persona=r["persona"],device=r["scope"],module=r["module"],identity=r["identity"])}">Trace source</a>') for r in conflicts], search=True) + "</section>"
        key, label, count, content = panels[-1]
        panels[-1] = (key, label, count, content + section)
    rows = []
    evidence_only_rows = []
    variant_headers = ("Profile", "Function", "Variants", "Observed devices", "Review finding", "")
    if selected == "variants":
        from .variant_review_evidence import variant_review_summary, variant_pairs, expanded_differences
        categorized = [(index, finding, variant_review_summary([finding]))
                       for index, finding in enumerate(variants)]
        categorized.sort(key=lambda item: (-item[1]["present_count"], item[1]["module"], item[1]["identity"], item[0]))
        for index, finding, summary in categorized:
            reasons = []
            if summary["returned_difference_groups"]:
                reasons.append("Returned settings differ")
            # Show only explicitly differing returned settings, never omissions.
            changed_paths = []
            for left, right in variant_pairs(finding):
                for diff in expanded_differences(finding["variants"][left-1]["body"], finding["variants"][right-1]["body"]):
                    if diff["kind"] in ("missing_local", "missing_reference", "null_vs_value"):
                        continue
                    path = ".".join(map(str, diff["path"])) or "(root)"
                    if path not in changed_paths:
                        changed_paths.append(path)
                    if len(changed_paths) == 4:
                        break
                if len(changed_paths) == 4:
                    break
            changed_summary = ", ".join(changed_paths[:3]) + (" + more" if len(changed_paths) > 3 else "")
            if summary["unresolved_conflict_groups"]:
                reasons.append("Conflicting responses")
            if not reasons:
                reasons.append("Missing fields or count evidence only")
            function = (", ".join(persona_label(p) for p in finding["functions"])
                        if finding.get("comparison_kind") == "cross_function" else persona_label(finding["persona"]))
            row = tr(f'<strong>{e(finding["identity"])}</strong><small>{e(module_label(finding["module"]))}</small>',
                     e(function), str(len(finding["variants"])), str(finding["present_count"]),
                     '<strong>' + e("; ".join(reasons)) + '</strong>'
                     + (f'<small>{e(changed_summary)}</small>' if changed_summary else "")
                     + (f'<small>{len(finding["unknown"])} unknown · {len(finding.get("individual_conflicts", []))} disputed</small>'
                        if finding["unknown"] or finding.get("individual_conflicts") else ""),
                     policy_control("variants", index, "Compare variants"))
            (rows if summary["review_groups"] else evidence_only_rows).append(row)
    panel("variants", "Same name, different settings", "Review different settings and conflicting responses. Differences may be intentional; no common standard is assumed.",
          variant_headers, rows, counts["variants"])
    if selected == "variants":
        key, label, count, content = panels[-1]
        summary = f'<p class="filter-hint"><strong>{len(rows)} groups with returned differences or unresolved conflicts</strong> · {len(evidence_only_rows)} evidence-only groups.</p>'
        if evidence_only_rows:
            content += f'<details class="variant-omissions" open><summary>Evidence-only variant groups ({len(evidence_only_rows)})</summary><p>Omitted fields or count metadata do not establish changed effective values. Raw exclusions and unknown states remain in effect.</p>' + table(variant_headers, evidence_only_rows, search=True) + '</details>'
        panels[-1] = (key, label, count, summary + content)
    rows = []
    policy_filter = query.get("policy_filter", "")
    matching_occurrences = 0
    if selected == "rules":
        if policy_filter not in policy_evidence_filters():
            raise ValueError("Unknown policy evidence filter")
        for index, finding in enumerate(rules):
            matches = policy_evidence_count(finding, policy_filter)
            if not matches:
                continue
            matching_occurrences += matches
            observations = finding["findings"]
            rows.append(tr(e(module_label(finding["module"])), e(finding["identity"]), e(persona_label(finding["persona"])),
                           str(len(finding["locations"])), str(finding["rules"]), str(finding["unsupported_rules"]),
                           str(len(observations)), str(matches) if policy_filter else "—", badge(pretty(finding["status"])) + ('<small>'+e(pretty(finding["body_shape"]))+'</small>' if finding.get("body_shape") and finding["status"]=="rule_schema_unqualified" else ""),
                           policy_control("rules", index, "Review rules")))
    panel("rules", "Policy rule overlaps", "Inspect duplicate conditions, differing actions, partial intersections and broader matches within captured ordered policies. Role ACLs also compare literal IPv4 and IPv6 destinations within the same explicit source role and VRF. Unsupported matches and missing order remain unqualified; do not treat these as proven unreachable rules.",
          ("Module", "Policy", "Function", "Locations", "Rules", "Unsupported", "Observations", "Matching evidence", "Evidence", ""), rows, counts["rules"])
    if selected == "rules":
        filter_form = (f'<form class="filter-bar" method="get" action="{e(root+"advanced")}">'
                       f'<input type="hidden" name="snapshot" value="{e(name)}">'
                       '<input type="hidden" name="workflow" value="rules">'
                       + select("policy_filter", list(policy_evidence_filters().items()), policy_filter, "Captured evidence")
                       + '<button type="submit">Filter policy bodies</button></form>')
        filter_form += f'<p>{len(rows)} matching policy bodies'
        if policy_filter:
            filter_form += f' · {matching_occurrences} matching evidence occurrences'
        filter_form += '. Counts are captured observations, not proven defects.</p>'
        key, label, count, content = panels[-1]
        panels[-1] = (key, label, count, filter_form + content)
        sequence_rows = []
        sequence_reports=workspace.policy_snapshot(bundle, "sequences")
        for index, report in enumerate(sequence_reports):
            sequence_rows.append(tr(e(report["name"]), e(persona_label(report["persona"])), badge(pretty(report["status"])),
                                    e(pretty(report.get("target_context","unknown"))),
                                    str(len(report["entries"])), str(sum(v["status"] != "rules_observed" for v in report["references"])),
                                    str(sum(v.get("unsupported_rule_count", 0) > 0 for v in report["references"])),
                                    str(len(report["findings"])),
                                    str(len(report["library_preview"]["findings"])) if "library_preview" in report else "—", policy_control("sequences", index, "Review order")))
        section = '<section><h2>Policy group evaluation order</h2><p>Independent of the policy body filter. Compare only policy bodies visible in the same captured scope and function. Missing policy definitions or ambiguous order are not interpreted.</p>' + table(("Scope", "Function", "Sequence evidence", "Target context", "Entries", "Unqualified targets", "Targets with unsupported rules", "Effective candidates", "Library-only candidates", ""), sequence_rows, search=True) + '</section>'
        from .policy_sequence_review import library_candidate_groups
        candidate_groups=library_candidate_groups(sequence_reports)
        if candidate_groups:
            section += '<section><h2>Distinct Library-only policy candidates</h2><p>Identical candidate bodies grouped across captured sequences. Not effective findings. Largest 50 groups shown.</p>'+table(("Earlier policy","Later policy","Relationship","Action bodies","Occurrences","Captures",""),[
                tr(e(g["finding"]["earlier_policy"]),e(g["finding"]["later_policy"]),
                   e(pretty(g["finding"].get("condition_relationship","unverified"))),
                   e("Same" if g["finding"]["same_action"] else "Different"),
                   str(g["occurrences"]),str(g["captures"]),policy_control("sequences",g["representative_index"],"Inspect representative"))
                for g in candidate_groups[:50]])+'</section>'
        key, label, count, content = panels[-1]
        panels[-1] = (key, label, count, content + section)
    rows = []
    if selected == "duplicates":
        for r in data["library_duplicates"]:
            if selected_group and engineering_group_id("duplicates", r) != selected_group:
                continue
            keep = r["suggested_keep"]
            usage = r["usage"]
            from .retention_review import retention_comparison
            retention = retention_comparison(usage, keep)
            if selected_group:
                comparison = [tr(f'<strong>{e(row["identity"])}</strong>' + ('<small>Suggested retention candidate</small>' if row["suggested"] else ""),
                                 str(row["saved_references"]), e(row["assignments"]), str(row["referencing_objects"]),
                                 str(row["shared_devices"]), str(row["different_devices"]), str(row["unknown_devices"]))
                              for row in retention["rows"]]
                choose_keep = '<label>Profile to retain<select data-keep>' + '<option value="">Choose a profile</option>' + "".join(f'<option value="{e(identity)}"{" selected" if identity == keep else ""}>{e(identity)}</option>' for identity in usage) + '</select></label>'
                from .advanced_review import duplicate_migration_preview
                preview_data = {identity: {"assignments": usage_cells(u)[0], "shared_devices": len(u["shared_devices"]), "referencing_objects": u["reference_count"], "unknown_reads": len(u["unknown_devices"])} for identity, u in usage.items()}
                migration_plans = {identity: duplicate_migration_preview(r["module"], usage, identity, bundle=bundle) for identity in usage}
                unresolved = r["unresolved_reference_count"]
                detail = ('<div class="review-decision"><div><strong>Choose the canonical Library profile</strong><p>Use observed references and assignments to estimate migration work. No profile is proven safe to delete.</p></div></div>'
                          + '<p class="note">' + e(retention["explanation"]) + '</p>'
                          + table(("Profile", "Saved referring objects", "Assignments", "All referring objects", "Shared devices", "Different body", "Unknown reads"), comparison)
                          + f'<div data-duplicate-preview data-usage="{e(json.dumps(preview_data))}" data-migration-plans="{e(json.dumps(migration_plans))}"><h3>Migration preview</h3>{choose_keep}<div data-migration-summary aria-live="polite">Choose a profile to preview the observed migration workload.</div></div>'
                          + (f'<p class="note"><strong>{unresolved} unresolved reference observations in this module.</strong> Their target identities are not established; they may affect this migration.</p>' if unresolved else "")
                          + "".join(f'<details><summary>{e(identity)} · Where it is used</summary>{usage_detail(u, root=root, snapshot=name, module=r["module"])}</details>' for identity, u in usage.items())
                          + '<details><summary>Validation before consolidation</summary><ol><li>Choose the canonical name based on usage and naming standards.</li><li>Move assignments and references to that name.</li><li>Verify effective configuration and complete reverse references before deleting the old profile.</li></ol></details>'
                          + raw(r))
                control = inspect(", ".join(r["identities"]), detail, "Plan consolidation")
                if detail_only:
                    return control.replace("<template>", '<template data-advisor-evidence>', 1)
            else:
                control = review_button("duplicates", r, ", ".join(r["identities"]), "Plan consolidation")
            # One decision per duplicate group. Keep all per-profile usage counts
            # aligned, rather than repeating the same review button for every member.
            group_usage = ('<table class="group-usage"><thead><tr>' + "".join(
                f'<th scope="col">{e(label)}</th>' for label in ("Profile", "Assignments", "Devices", "References", "Unknown reads"))
                + '</tr></thead><tbody>' + "".join(
                    tr(f'<strong>{e(identity)}</strong>' + (' <span class="retain-mark">Suggested</span>' if identity == keep else ""),
                       *usage_cells(u)) for identity, u in usage.items()) + '</tbody></table>')
            rows.append(tr(e(module_label(r["module"])), group_usage,
                           f'<strong>{e(keep) if keep else "Manual choice"}</strong><small>{e(retention["short_reason"])}</small>',
                           control))
    if detail_only:
        raise ValueError("Finding or snapshot changed; reopen the worklist")
    panel("duplicates", "Duplicate Library profiles", "Compare observed usage for each name before choosing which profile to retain. Suggested names are based on observed migration effort, not safe deletion.",
          ("Module", "Profiles and observed usage", "Retention candidate", "Action"), rows, counts["duplicates"])
    for key, label in (("references", "Unresolved references"), ("resolved", "Profile references")):
        content = ('<section>' + data_notes("Observed references are not a complete dependency graph. Not observed does not prove a broken dependency.")
                   + reference_worklist(workspace, root, name, bundle, query, reference_rows[key], key) + '</section>') if selected == key else ""
        panels.append((key, label, counts[key], content))
    # One tool per page; the sidebar toolbox and search lead to the others.
    active = next(p for p in panels if p[0] == selected)
    return page("Engineering review", intro(active[1], "", picker)
                + '<div data-no-section-index>' + active[3] + '</div><script>' + DUPLICATE_JS + '</script>',
                workspace.nav(name), context_title=active[1])



DUPLICATE_JS = r"""
(()=>{
function update(panel){
 const keep=panel.querySelector('[data-keep]').value;
 const target=panel.querySelector('[data-migration-summary]');
 const usage=JSON.parse(panel.dataset.usage);
 target.replaceChildren();
 const heading=document.createElement('p');
 heading.textContent=keep?'Retain '+keep+'. Review migration from these other names:':'Choose a profile to preview the observed migration workload.';
 target.append(heading);
 if(!keep)return;
 const wrap=document.createElement('div');wrap.className='table-scroll';
 const table=document.createElement('table');
 const head=table.createTHead().insertRow();
 for(const label of ['Migrate from','Assignments','Shared devices','References','Unknown reads']){
  const cell=document.createElement('th');cell.scope='col';cell.textContent=label;head.append(cell);
 }
 const body=table.createTBody();
 for(const [name,u] of Object.entries(usage)){
  if(name===keep)continue;
  const row=body.insertRow();
  for(const value of [name,u.assignments,u.shared_devices,u.referencing_objects,u.unknown_reads])row.insertCell().textContent=String(value);
 }
 wrap.append(table);target.append(wrap);
 const plan=JSON.parse(panel.dataset.migrationPlans)[keep];
 if(!plan)return;
 const heading2=document.createElement('h4');heading2.textContent='Exact observed migration worklist';target.append(heading2);
 function records(title,headers,values){
  const heading=document.createElement('h4');heading.textContent=title+' ('+values.length+')';target.append(heading);
  if(!values.length){const p=document.createElement('p');p.textContent='No records observed; coverage is incomplete.';target.append(p);return;}
  const wrap=document.createElement('div');wrap.className='table-scroll';
  const table=document.createElement('table'),head=table.createTHead().insertRow(),body=table.createTBody();
  for(const label of headers){const cell=document.createElement('th');cell.scope='col';cell.textContent=label;head.append(cell);}
  for(const valuesRow of values){const row=body.insertRow();for(const v of valuesRow)row.insertCell().textContent=String(v??'Unknown');}
  wrap.append(table);target.append(wrap);
 }
 records('Assignment review',['From','To','Scope ID','Function','Action'],plan.assignments.map(a=>[a.from,a.to,a.scope,a.persona,a.action.replaceAll('_',' ')]));
 records('Saved references to review',['From','To','Scope','Module','Profile','Field'],plan.saved_references.map(r=>[r.from,r.to,r.device,r.source_module,r.source,r.path.join('.')]));
 records('Effective reference impact',['From','Device','Module','Profile','Field'],plan.effective_references.map(r=>[r.from,r.device,r.source_module,r.source,r.path.join('.')]));
 const visibility={matching_shared:'Matching shared profile',matching_source_unverified:'Matching settings; source unverified',different_definition:'Conflicting retained-name definition',count_confirmed_absence:'Confirmed absent from captured view',unverified:'Visibility unverified'};
 records('Affected device visibility',['Device','Function','Retained profile','Membership','Why affected'],plan.recipient_review.map(r=>[r.name,r.persona,visibility[r.target_visibility]||r.target_visibility,r.uncertain_membership?'Uncertain':'Observed',r.observations.map(o=>o.from+': '+o.reason).join('; ')]));
 records('Unresolved recipient observations',['Function','Scope','Source profile','Reason'],plan.unresolved_recipient_observations.map(r=>[r.persona,r.scope,r.from,r.reason]));
 const note=document.createElement('p');note.textContent='Review retained-profile visibility on every listed recipient before changing assignments or references. Matching settings alone do not prove the Library source; unresolved recipients prevent complete impact assessment.';target.append(note);
 const button=document.createElement('button');button.type='button';button.textContent='Export private migration preview JSON';
 button.addEventListener('click',()=>{const u=URL.createObjectURL(new Blob([JSON.stringify({schema:1,kind:'library_migration_preview',...plan},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='library-migration-preview.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);});target.append(button);
}
document.addEventListener('change',event=>{
 if(event.target.matches('[data-keep]'))update(event.target.closest('[data-duplicate-preview]'));
 if(event.target.matches('[data-port-profile]')){
  const review=event.target.closest('[data-port-review]');
  for(const target of review.querySelectorAll('[data-port-target]'))target.textContent=event.target.value||'Not selected';
 }
});
document.addEventListener('workspace-inspector-loaded',()=>{
 for(const panel of document.querySelectorAll('#workspace-inspector-body [data-duplicate-preview]'))update(panel);
});
})();
"""


def keyed_profile_evidence(bundle, persona, scope, module, identity):
    reads = ((bundle.get("keyed_profile_details") or {}).get("profiles", {})
             .get(persona, {}).get(str(scope), {}).get(module, {}).get(identity, {}))
    if not reads:
        return ""
    labels = {"library": "Library", "local": "Saved local", "effective": "Effective"}
    body = '<h3>Individual profile reads</h3><p class="note">Additional evidence from the individual profile endpoint. Source and completeness are not verified; these values do not replace the collection or authorize changes.</p>'
    for kind, evidence in sorted(reads.items()):
        body += '<h4>' + e(labels.get(kind, kind)) + '</h4>' + status(evidence["status"])
        if evidence["status"] == "collection_only_sampled":
            body += '<p class="note">This scope has its own captured collection settings. Individual verification was skipped after two equivalent profiles returned identical details. No detail values were copied from another scope.</p>'
            continue
        if evidence.get("profile") is not None:
            body += property_table(evidence["profile"])
            if evidence.get("differences"):
                body += '<h4>Differences from collection response</h4>' + diff_table(
                    evidence["differences"], "Collection", "Individual read")
        body += raw(evidence, "Individual API evidence")
    return body


def library_profile_detail(bundle, root, name, module, identity, profile, review, usage):
    variants = review.get("local_variants", [])
    detail = '<h3>Profile settings</h3>' + property_table(review.get("profile", profile))
    detail += '<h3>Local instances</h3>' + table(("Scope", "Function", "Comparison", "Action"), [
        tr(e(v["scope_name"]), e(persona_label(v["persona"])), status(v["classification"]),
           f'<a href="{url(root, "report", snapshot=name, persona=v["persona"], scope=v["scope"], module=module, view="all")}">Open configuration</a>') for v in variants], search=True)
    differing = [v for v in variants if v["differences"]]
    if differing:
        detail += '<details><summary>Local configuration differences</summary>' + "".join(
            f'<h3>{e(v["scope_name"])}</h3>' + diff_table(v["differences"], "Local", "Library") for v in differing) + '</details>'
    detail += f'<p><a href="{url(root, "assignments", snapshot=name, module=module, identity=identity)}">Review assignments and recipients</a> · <a href="{url(root, "assignments", snapshot=name, mode="plan", module=module, identity=identity)}">Plan assignment destinations</a></p>'
    detail += f'<p><a href="{url(root, "impact", snapshot=name, module=module, identity=identity)}">Trace all observed references to this name</a></p>'
    detail += keyed_profile_evidence(bundle, "Library", "", module, identity)
    detail += '<details><summary>Observed assignments and usage</summary>' + usage_detail(usage) + '</details>'
    return detail + raw({"profile": profile, **review}, "Complete profile evidence")


def library_view(workspace, query):
    if query.get("mode") == "assignment-matrix":
        from .assignment_matrix_view import assignment_matrix_view
        return assignment_matrix_view(workspace,query)
    if query.get("mode") == "network-groups":
        from .network_group_workbench_view import network_group_workbench_view
        return network_group_workbench_view(workspace,query)
    if query.get("mode") == "services":
        from .service_overlap_view import service_overlap_view
        return service_overlap_view(workspace, query)
    from .config_app import library_profile_comparison
    from .advanced_review import advanced_analysis, library_usage
    loaded, empty = load(workspace, query, "Library", "library", include_fingerprint=True)
    if empty:
        return empty
    root, name, bundle, picker, fingerprint = loaded
    library = bundle.get("library")
    if not library:
        return page("Library", intro("Library", "This snapshot predates Library collection.", picker)
                    + '<section>Refresh from Central to collect Library evidence.</section>', workspace.nav(name))
    modules = library.get("modules", {})
    module = query.get("module", "")
    if module and module not in modules:
        raise ValueError("Unknown module")
    assignments = library.get("assignments") or {}
    additional = bundle.get("unadapted_profiles") or {}
    binding = read_only_view_binding(workspace, name, fingerprint)
    rows = []
    for key, view in sorted(modules.items()):
        if module and key != module:
            continue
        link = url(root, "library", snapshot=name, module=key)
        rows.append(tr(f'<a href="{link}">{e(module_label(key))}</a>',
                       str(len(view["profiles"])) if view["status"] == "list_parsed" else "Unavailable",
                       status(view["status"])))
    body = intro("Library", "", picker)
    actions = [f'<a class="button" href="{url(root,"library",snapshot=name,mode="assignment-matrix",**({"module":module} if module else {}))}">Assignment matrix</a>']
    if "net-services" in modules and module in ("", "net-services"):
        actions.append(f'<a class="button" href="{url(root, "library", snapshot=name, mode="services")}">Review service port relationships</a>')
    if "net-groups" in modules and module in ("","net-groups"):
        actions.append(f'<a class="button" href="{url(root,"library",snapshot=name,mode="network-groups")}">Review address group relationships</a>')
    actions.append(f'<a class="button" href="{url(root, "assignments", snapshot=name, module=module)}">Review Library assignments</a>')
    if not module:
        actions.append(f'<a class="button" href="{url(root, "advanced", snapshot=name, workflow="duplicates")}">Review duplicate Library profiles</a>')
    related_tools = '<nav class="workspace-actions" aria-label="Library tools">' + "".join(actions) + '</nav>'
    if not module:
        body += related_tools
    else:
        related_later = '<details class="context-help"><summary>Related Library tasks</summary>' + related_tools + '</details>'
    if not module:
        for key, evidence in sorted(additional.items()):
            if key in modules:
                continue
            read = evidence.get("library", {})
            link = url(root, "unadapted", snapshot=name, module=key)
            rows.append(tr(f'<a href="{link}">{e(module_label(key))}</a><small>Additional collection</small>',
                           "Unavailable", status(read.get("status", "not_collected"))))
        body += f'<section data-snapshot-binding="{e(binding)}"><h2>Profile collections</h2>' + table(("Module", "Parsed profiles", "State"), rows, search=True, mobile_records=True) + '</section>'
    else:
        body += data_notes(
            "Counts are profiles with at least one observation of the selected type. Categories can overlap; none establishes whether a profile is unused.",
            "Assignments link a Library profile to a scope and device function. A zero count means no assignment was observed in this snapshot, not that the profile is unused.",
        )
        body += (f'<div class="library-toolbar" id="library-toolbar">'
                 + f'<form class="auto-select compact-toolbar" method="get" action="{root}library"><input type="hidden" name="snapshot" value="{e(name)}">'
                 + select("module", [(k, module_label(k)) for k in sorted(modules)], module, "Collection")
                 + '<noscript><button type="submit">Open</button></noscript></form>')
        view = modules[module]
        if module in additional:
            body += f'<p><a href="{url(root, "unadapted", snapshot=name, module=module)}">Inspect supplemental collection evidence</a></p>'
        if view["status"] != "list_parsed":
            body += ('<section><h2>' + e(module_label(module)) + '</h2><p>Profile count unavailable. '
                     'The collection could not be interpreted; this does not mean no profiles exist.</p>'
                     + badge(pretty(view["status"]), "warn") + raw(view, "Captured response") + '</section>')
            from .central_tool import CONFIG_MODULES, observed_profile_candidates
            if module in CONFIG_MODULES:
                candidates = observed_profile_candidates(view, CONFIG_MODULES[module][0])
                if candidates:
                    body += f'<section data-snapshot-binding="{e(binding)}"><h2>Observed profiles (incomplete collection)</h2><p>These individual observations do not establish complete Library contents or usage.</p>' + table(("Profile", "Settings"), [
                        tr(e(title_profile(identity, profile)), inspect(identity, property_table(profile) +
                            keyed_profile_evidence(bundle, "Library", "", module, identity)))
                        for identity, profile in sorted(candidates.items())], search=True) + '</section>'
            return page("Library", body + "</div>", workspace.nav(name))
        from .library_usage_presentation import visibility_filter, usage_summary, STATES
        visibility = query.get("visibility", "all")
        if visibility not in {"all", "individual_conflicts", *(key for key, _ in STATES)} | ({"empty_port_review"} if module == "layer2-vlan" else set()):
            raise ValueError("Unknown Library visibility filter")
        selected_profile = query.get("profile")
        if selected_profile is not None:
            if selected_profile not in view["profiles"]:
                raise ValueError("Unknown Library profile")
            from .library_usage_presentation import device_visibility
            usage = library_usage(bundle, module, [selected_profile], workspace.advanced_snapshot(bundle)["references"])
            comparison = library_profile_comparison(bundle, module, identities=[selected_profile])
            body += '<section><h2>' + e(selected_profile) + ' · Profile review</h2>'
            body += f'<p><a href="{url(root, "library", snapshot=name, module=module, visibility=visibility)}">Back to profile collection</a></p>'
            body += library_profile_detail(bundle, root, name, module, selected_profile,
                                           view["profiles"][selected_profile], comparison.get(selected_profile, {}),
                                           usage[selected_profile])
            body += '</section><section><h2>' + e(selected_profile) + ' · Device visibility</h2>'
            body += device_visibility(usage[selected_profile], root=root, snapshot=name, module=module) + '</section>'
            return page("Library", body + "</div>", workspace.nav(name))
        comparison = library_profile_comparison(bundle, module)
        usage = library_usage(bundle, module, view["profiles"], workspace.advanced_snapshot(bundle)["references"])
        filtered = visibility_filter(usage, visibility)
        body += usage_summary(root, name, module, usage, visibility) + "</div>"
        rows = []
        for identity, profile in sorted(view["profiles"].items()):
            if identity not in filtered:
                continue
            review = comparison.get(identity, {})
            matches = review.get("assignments", [])
            variants = review.get("local_variants", [])
            conflict = sum(v["classification"] == "different_body" for v in variants)
            href = url(root, "library", snapshot=name, module=module, profile=identity, visibility=visibility)
            preview = profile if isinstance(profile, dict) else {}
            shown = " · ".join(e(str(key)) + "=" + e(str(preview[key])[:48]) for key in list(preview)[:4])
            profile_label = title_profile(identity, profile)
            if module == "layer2-vlan" and not profile_label.startswith("VLAN "):
                profile_label = "VLAN " + profile_label
            rows.append(tr(f'<strong><a href="{href}">{e(profile_label)}</a></strong>'
                           + (('<div class="inline-compare">' + shown + '</div>') if shown else ""),
                           *usage_cells(usage[identity]), str(len(variants)),
                           badge(str(conflict), "warn" if conflict else "neutral"),
                           finding_actions(f'<a href="{href}">Review profile</a>',
                                           copy_button(remediation_text(title_profile(identity, profile), module_label(module),
                                                                        "Different bodies: " + str(conflict),
                                                                        "Review Library usage and local variants before any consolidation.")))))
        body += f'<section class="library-card" data-snapshot-binding="{e(binding)}"><h2>{e(module_label(module))} · {len(rows)} profiles</h2>' + table(("Profile", "Observed assignments", "Shared devices", "Referencing objects", "Unknown device reads", "Local instances", "Different bodies", ""), rows, search=True) + '</section>'
        body += related_later
    if not module:
        body += data_notes("Assignments link a Library profile to a scope and device function. A zero count means no assignment was observed in this snapshot, not that the profile is unused.")
    body += raw(assignments, "Assignment capture diagnostics")
    return page("Library", body, workspace.nav(name))


def inventory_view(workspace, query):
    if query.get("mode") == "practical":
        from .practical_review_view import practical_review_view
        return practical_review_view(workspace, query)
    if query.get("mode") == "prospective":
        from .prospective_inheritance_view import prospective_view
        return prospective_view(workspace,query)
    if query.get("mode") == "topology":
        from .scope_topology_view import scope_topology_view
        return scope_topology_view(workspace,query)
    if query.get("mode") == "vlan-lifecycle":
        from .vlan_lifecycle_view import vlan_lifecycle_view
        return vlan_lifecycle_view(workspace,query)
    if query.get("mode") == "routing":
        from .routing_review_view import routing_review_view
        return routing_review_view(workspace, query)
    if query.get("mode") == "wireless":
        from .wireless_review_view import wireless_review_view
        return wireless_review_view(workspace, query)
    if query.get("mode") == "membership":
        from .membership_review_view import membership_review_view
        return membership_review_view(workspace, query)
    if query.get("mode") == "security":
        from .switch_security_view import switch_security_view
        return switch_security_view(workspace, query)
    if query.get("mode") == "groups":
        from .group_review_view import group_review_view
        return group_review_view(workspace, query)
    if query.get("mode") == "device":
        from .device_review import device_view
        return device_view(workspace, query)
    loaded, empty = load(workspace, query, "Scopes", "scopes")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    from .inventory_explorer import inventory_explorer
    return inventory_explorer(workspace,root,name,bundle,picker,query)


def comparison_view(workspace, query):
    if query.get("mode") == "matrix":
        from .comparison_matrix import matrix_view
        return matrix_view(workspace, query)
    from .config_app import compare_devices, snapshot_fingerprint
    from .review_dispositions import digest
    loaded, empty = load(workspace, query, "Compare devices", "compare", include_fingerprint=True)
    if empty:
        return empty
    root, name, bundle, picker, fingerprint = loaded
    personas = sorted(bundle["results"])
    if not personas:
        return page("Compare devices", intro("Compare devices", "No device functions captured.", picker), workspace.nav(name))
    persona = query.get("persona", personas[0])
    if persona not in personas:
        raise ValueError("Unknown persona")
    entry = bundle["results"][persona]
    devices = [(s["id"], s.get("name") or s["id"]) for s in entry["scopes"] if s["kind"] == "device"]
    left, right, module = query.get("left", ""), query.get("right", ""), query.get("module", "")
    if module and module not in entry["modules"]:
        raise ValueError("Unknown module")
    controls = scope_filter_form(root, "compare", name, bundle, persona, (
        ("left", "Reference device", left, lambda entry: device_options(entry, "Select device")),
        ("right", "Compare with", right, lambda entry: device_options(entry, "Select device")),
        ("module", "Module", module, lambda entry: module_options(entry, "Reusable modules"))),
        submit="Compare")
    body = intro("Compare devices", "Compare two devices using captured configuration.", picker) + '<section class="filter-section">' + controls + '</section>'
    comparison_actions = f'<div class="workspace-actions secondary-task"><a class="button" href="{url(root, "compare", snapshot=name, persona=persona, mode="matrix")}">Compare multiple scopes</a></div><p class="filter-hint">Infrastructure modules are excluded unless selected explicitly.</p>'
    if left and right:
        if left == right:
            body += '<section class="empty">Select two different devices.</section>'
        else:
            result = compare_devices(bundle, persona, left, right, module or None)
            counts = Counter(r["status"] for r in result)
            labels = dict(devices)
            gaps = sum(r["unqualified_evidence"] for r in result)
            body += '<p class="compact-review-summary">'+" · ".join('<strong>'+str(counts[key])+'</strong> '+label for key,label in (("different","different modules"),("exact_match","count-confirmed matches"),("unqualified","not comparable")))+'</p>'
            if gaps:
                body += f'<p class="note">{gaps} modules have incomplete or conflicting evidence, including modules with observed differences.</p>'
            rows = []
            for r in result:
                for d in r["differences"]:
                    detail = diff_table(d["fields"], labels[left], labels[right]) if "fields" in d else (
                        '<h3>' + e(labels[left]) + '</h3>' + property_table(d.get("left")) + '<h3>' + e(labels[right]) + '</h3>' + property_table(d.get("right")))
                    if "presence" in d:
                        presence = d["presence"]
                        detail = table(("Device", "Collection / individual evidence"), [
                            tr(e(labels[left]), e(pretty(presence["left_state"]))),
                            tr(e(labels[right]), e(pretty(presence["right_state"])))]) + detail
                    if "individual" in d:
                        evidence = d["individual"]
                        detail = '<h3>Collection comparison</h3>' + detail
                        detail += '<h3>Individual profile comparison</h3>'
                        if evidence["fields"] is not None:
                            detail += diff_table(evidence["fields"], labels[left], labels[right])
                        else:
                            detail += '<p class="note">Individual comparison unavailable. A missing or sampled response is not a configuration value.</p>'
                        for side, device in (("left", left), ("right", right)):
                            detail += '<h4>' + e(labels[device]) + '</h4>' + status(evidence[side + "_status"])
                            if evidence[side] is not None:
                                detail += property_table(evidence[side])
                    fields = d.get("fields") or []
                    field_names = [".".join(map(str, field["path"])) or "(root)" for field in fields[:3]]
                    field_summary = ", ".join(field_names)
                    if len(fields) > 3:
                        field_summary += f" +{len(fields)-3} more"
                    profile = '<strong>' + e(d["identity"]) + '</strong>'
                    if field_summary:
                        profile += '<small>' + e(field_summary) + '</small>'
                    inline = inline_diff(d["fields"], labels[left], labels[right]) if "fields" in d else ""
                    rows.append(tr(e(module_label(r["module"])), profile + (('<div class="inline-compare">' + inline + '</div>') if inline else ""), status(d["status"]),
                                   finding_actions(inspect(d["identity"], detail + raw(d), "Review"),
                                                   copy_button(remediation_text(labels[left], labels[right], module_label(r["module"]), d["identity"], pretty(d["status"]),
                                                                                "Review the captured difference before any Central change.")))))
            if snapshot_fingerprint(workspace.directory, name) != fingerprint:
                raise ValueError("Snapshot changed; reopen comparison")
            binding = digest(fingerprint)
            body += f'<section id="comparison-findings" data-snapshot-binding="{e(binding)}"><h2>Differences and evidence gaps</h2>' + table(("Module", "Profile / changed settings", "Result", ""), rows, search=True) + '</section>'
            body += f'<details id="comparison-module-evidence" data-snapshot-binding="{e(binding)}" open><summary>Module evidence ({len(result)} modules)</summary>' + table(("Module", "Result", "Reference collection", "Comparison collection", "Count evidence"), [
                tr(e(module_label(r["module"])), status(r["status"]), e(pretty(r["left_collection_status"])), e(pretty(r["right_collection_status"])),
                   e(("Confirmed" if r["left_count_confirmed"] else "Unverified") + " / " + ("Confirmed" if r["right_count_confirmed"] else "Unverified")))
                for r in result], search=True, mobile_records=True) + '</details>'
            body += raw([{k: v for k, v in r.items() if k != "differences"} for r in result], "All module comparison states")
    return page("Compare devices", body+comparison_actions, workspace.nav(name))


def collection_gap_rows(bundle):
    """Summarize captured gaps without interpreting failures as missing settings."""
    counts = Counter()
    def record(module, source, view, count_key):
        state = view.get("status", "not_collected")
        error = view.get("http_error")
        if state in ("empty_object", "empty_response"):
            reason = "Unverified empty response"
        elif error is not None:
            reason = "HTTP " + str(error)
        elif state not in ("list_parsed", "response_received"):
            reason = pretty(state)
        elif view.get("pagination_status") not in (None, "complete", "pagination_exhausted"):
            reason = "Pagination unverified: " + pretty(view["pagination_status"])
        elif view.get(count_key) is not True:
            reason = "Record count unverified"
        else:
            return
        counts[module, source, reason] += 1
    for persona, entry in bundle.get("results", {}).items():
        for module, data in entry.get("modules", {}).items():
            for scope in data.get("scope_results", []):
                for side in ("local", "effective"):
                    record(module, persona + " / " + side, scope.get(side + "_view", {}), "count_confirmed")
    for module, view in (bundle.get("library") or {}).get("modules", {}).items():
        record(module, "Library", view, "count_confirmed")
    for module, entry in (bundle.get("unadapted_profiles") or {}).items():
        if not entry.get("library", {}).get("reused_exact_collection"):
            record(module, "Supplemental Library", entry.get("library", {}), "collection_count_verified")
        for scope in entry.get("source_views", []):
            for side in ("committed", "effective"):
                view = scope.get(side, {})
                if not view.get("reused_exact_collection"):
                    record(module, "Supplemental / " + str(scope.get("persona", "unknown")) + " / " + side,
                           view, "collection_count_verified")
        skipped = entry.get("catalog_scope_coverage", {}).get("unfiltered_scopes_not_surveyed")
        if type(skipped) is int and skipped > 0:
            counts[module, "Supplemental scope survey", "Scopes not surveyed"] += skipped
    return [{"module": module, "source": source, "reason": reason, "observations": n}
            for (module, source, reason), n in sorted(counts.items(),
                key=lambda item: (0 if item[0][2].startswith("HTTP ") else 1,
                                  -item[1], item[0]))]


def coverage_view(workspace, query):
    from .config_app import module_coverage
    loaded, empty = load(workspace, query, "Module coverage", "coverage")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    from .coverage_evidence import evidence_link, evidence_view
    from .review_dispositions import snapshot_binding
    binding = snapshot_binding(workspace, name, bundle)
    if "evidence_kind" in query:
        return evidence_view(workspace, query, root, name, bundle, picker, binding)
    def evidence(kind, index, label="Inspect"):
        return evidence_link(root, name, binding, kind, index, label)
    records = module_coverage(bundle)
    counts = Counter(r["status"] for r in records)
    library = bundle.get("library") or {}
    additional = bundle.get("unadapted_profiles") or {}
    discovery = bundle.get("profile_type_discovery") or {}
    tenant_default = set(discovery.get("tenant_default_modules", []))
    unknown = set(discovery.get("unknown_adapter_modules", [])) - tenant_default
    survey = set(discovery.get("survey_modules", []))
    scoped_reads = [s[key + "_view"] for entry in bundle["results"].values()
                    for module in entry["modules"].values() for s in module["scope_results"]
                    for key in ("local", "effective") if key + "_view" in s]
    parsed = sum(v.get("status") == "list_parsed" for v in scoped_reads)
    from .standard_evidence import collection_count_qualified
    counted = sum(collection_count_qualified(v) for v in scoped_reads)
    body = intro("Coverage", "See what this snapshot leaves out.", picker)
    body += data_notes(
        "Full configuration coverage is not verified. Missing values remain unavailable.",
        f"{counts['qualified']} of {len(records)} profile types were read completely in every captured scope.",
        f"{len(unknown)} profile types have no reader in this tool. "
        f"{len(set(library.get('modules', {})) | set(additional))} Library collections were captured.",
        "One gap row can cover several reads. A response reused from another scope counts once.")
    body += (f'<p class="coverage-inline-summary"><strong>{parsed} of {len(scoped_reads)}</strong> site, group and device reads returned usable settings. '
             f'For <strong>{counted}</strong> of them Central also confirmed the total.</p>')
    from .coverage_navigation import section_links, gap_filter, gap_label, gap_groups, coverage_batch, COVERAGE_CSS
    transport = bundle.get("http_get_transport")
    header = body
    def coverage_group(title, purpose, content, tables=()):
        opened = " open" if query.get("coverage_table") in tables else ""
        return f'<details class="coverage-group" data-coverage-group{opened}><summary>{e(title)}<small>{e(purpose)}</small></summary>{section_links(content)}{content}</details>'
    body = ""
    if isinstance(transport, dict):
        body += '<section id="coverage-performance"><h2>Collection request performance</h2>' + metrics([
            ("HTTP GET attempts", transport.get("http_get_attempts", "Unavailable"), "Includes retries"),
            ("HTTP GET retries", transport.get("http_get_retries", "Unavailable"), "Additional transport attempts"),
            ("Rate-limit responses", transport.get("http_get_429", "Unavailable"), "HTTP 429"),
            ("Server error responses", transport.get("http_get_5xx", "Unavailable"), "HTTP 5xx"),
            ("Repeated retry sequences avoided", transport.get("custom_500_retry_sequences_suppressed", "Unavailable"), "Custom GET API only"),
        ]) + '<p class="note">Counts cover GET attempts during this audit, including failed attempts. Authentication and troubleshooting POST requests are excluded. A resumed audit counts only this run, not earlier checkpoint requests.</p></section>'
    matrix = workspace.coverage_qualification_matrix(bundle)
    matrix_rows = matrix["rows"]
    totals = Counter()
    dimensions = {"persona", "module", "scope_kind", "view"}
    for record in matrix_rows:
        totals.update({k: v for k, v in record.items() if k not in dimensions})
    body += '<section id="coverage-qualification"><h2>Expected collection qualification</h2><p>Current named adapter candidates compared against captured scope inventory. Count evidence does not establish semantic completeness or device applicability.</p>' + metrics([
        ("Expected views", totals["expected"], "Current adapter and scope candidates"),
        ("Count-confirmed", totals["counted_positive"] + totals["counted_empty"], "Positive and empty collections"),
        ("Parsed uncounted", totals["parsed_uncounted"], "Count not established"),
        ("Unqualified empty", totals["empty_unqualified"], "Absence not established"),
        ("Partial collections", totals["partial_collection"], "Initial evidence retained"),
        ("Missing selectors or views", totals["missing_selector"] + totals["missing_view"], "Expected evidence not recorded"),
    ])
    batch, controls = coverage_batch(root, name, query, "qualification", matrix_rows,
        lambda r: " ".join((r["persona"], r["module"], module_label(r["module"]), r["scope_kind"], r["view"],
            *(pretty(k) for k, v in r.items() if k not in dimensions and k != "expected" and v))))
    def matrix_outcomes(record):
        return ", ".join(pretty(k) + ": " + str(v) for k, v in sorted(record.items())
                         if k not in dimensions and k != "expected" and v)
    body += controls + table(("Function", "Module", "Scope kind", "View", "Expected", "Observed outcomes"), [
        tr(e(persona_label(r["persona"])), e(module_label(r["module"])), e(pretty(r["scope_kind"])),
           e(pretty(r["view"])), str(r.get("expected", 0)), e(matrix_outcomes(r))) for r in batch], search=True, local_search=False, show_loaded_count=False)
    body += '<p class="note">Device-only Library exclusions: ' + e(", ".join(matrix["device_only_library_exclusions"]) or "None") + '. No excluded view is treated as verified absence.</p></section>'
    from .module_contract_register import module_contract_register
    contracts = module_contract_register(bundle, matrix)["rows"]
    body += '<section id="coverage-contracts"><h2>Named module contract evidence</h2><p>Parser identities and documented keyed selectors are separate from observed profile identity, cardinality and default annotations. No row establishes complete schema, reference semantics, platform support or write safety.</p>'
    batch, controls = coverage_batch(root, name, query, "contracts", contracts,
        lambda r: " ".join((r["module"], r["identity_field"], r["documented_keyed_identity"] or "",
                            pretty(r["inheritance_review_mode"]), *r["candidate_functions"])))
    def side_summary(r, side):
        observed = r["observations"][side]
        if not observed:
            return "No qualified observation"
        return (str(observed.get("matching_identity",0))+" matching identities; "+
                str(observed.get("identity_unqualified",0))+" unqualified; "+
                str(observed.get("counted_multiple",0))+" counted multi-profile collections")
    body += controls + table(("Module","Parser identity","Documented keyed identity","Inheritance review","Local observations","Effective observations","Library observations"),[
        tr(e(r["module"]),e(r["identity_field"]),e(r["documented_keyed_identity"] or "Not qualified"),
           e(pretty(r["inheritance_review_mode"])),e(side_summary(r,"local")),
           e(side_summary(r,"effective")),e(side_summary(r,"library"))) for r in batch], search=True, local_search=False, show_loaded_count=False)+'</section>'
    body += '<section id="coverage-module-references"><h2>Named module reference evidence</h2><p>Existing graph records by source family and captured view; compact VLAN member records count once. Counts describe references, not deployment or complete dependency coverage.</p>'
    if query.get("coverage_table") == "module-references":
        from .module_contract_register import module_reference_evidence
        reference_rows = module_reference_evidence(workspace.advanced_snapshot(bundle)["references"])["rows"]
        batch, controls = coverage_batch(root,name,query,"module-references",reference_rows,
            lambda r: " ".join((r["module"],r["view"],*(pretty(k) for k,v in r.items() if k not in ("module","view") and v))))
        body += controls + table(("Module","Source view","Graph records","Observed or definition","Not observed","Unresolved","Conflicting","Compact member records"),[
            tr(e(r["module"]),e(pretty(r["view"])),str(r["records"]),
               str(r.get("observed",0)+r.get("definition_observed",0)),str(r.get("not_observed",0)),
               str(r.get("unresolved",0)),str(r.get("conflicting_observation",0)),str(r.get("compact_member_records",0)))
            for r in batch],search=True, local_search=False, show_loaded_count=False)
    else:
        body += f'<p><a class="button" href="{url(root,"coverage",snapshot=name,coverage_table="module-references")}#coverage-module-references">Open module reference evidence</a> (compute graph only when requested)</p>'
    body += '</section>'
    from .qualification_gaps import unavailable_evidence_register
    unavailable = unavailable_evidence_register()["entries"]
    body += '<section id="coverage-unavailable"><h2>Known unavailable evidence</h2><p>Maintained Central-only qualification backlog, separate from this snapshot. Entries describe known source limitations and required evidence, not exhaustive platform support.</p>' + table(
        ("Module", "Field or evidence", "State", "Recorded basis", "Required qualification"), [
            tr(e(r["module"]), e(r["field"]), e(pretty(r["state"])), e(r["basis"]), e(r["qualification_required"]))
            for r in unavailable], search=True) + '</section>'
    gaps = collection_gap_rows(bundle)
    reason = query.get("gap_reason", "")
    reason_counts = Counter(g["reason"] for g in gaps)
    if reason and reason not in reason_counts:
        raise ValueError("Unknown collection gap reason")
    supporting_evidence = body
    body = '<section id="coverage-gaps" data-no-section-index><h2>What is missing or uncertain</h2>'
    selected_gaps = gap_groups(g for g in gaps if not reason or g["reason"] == reason)
    gap_batch, gap_controls = coverage_batch(root, name, query, "gaps", selected_gaps,
        lambda g: " ".join((g["module"], module_label(g["module"]), g["source"], g["place"], *(view for view, _ in g["views"]),
                            g["reason"], *gap_label(g["reason"]), str(g["observations"]))),
        filters=gap_filter(gaps, reason))
    gap_rows = []
    for g in gap_batch:
        module, source = g["module"], g["source"]
        if source.startswith("Supplemental"):
            link = url(root, "unadapted", snapshot=name, module=module)
        elif source == "Library":
            link = url(root, "library", snapshot=name, module=module)
        else:
            link = url(root, "report", snapshot=name, persona=source.split(" / ", 1)[0],
                       module=module, view="diagnostics")
        label, meaning = gap_label(g["reason"])
        gap_rows.append(tr(e(module_label(module)), e(g["place"]) +
                           ("<small>" + e(", ".join(f"{n} {view}" for view, n in g["views"]).capitalize()) + "</small>" if g["views"] else ""),
                           e(label) + "<small>" + e(meaning) + "</small>", str(g["observations"]),
                           f'<a href="{link}" aria-label="{e("Show reads: " + module_label(module) + ", " + g["place"])}">Show reads</a>'))
    body += gap_controls if gaps else ""
    body += table(("Profile type", "Where", "What happened", "Reads", ""), gap_rows, search=True, local_search=False,
                  show_loaded_count=False, mobile_records=True,
                  empty_text="No gaps match this search." if gaps else
                  "No gaps were recorded in this snapshot. Settings outside the captured scopes and types are still unknown.") + '</section>'
    gap_content = body
    body = ""
    health = bundle.get("configuration_health")
    if health:
        from .coverage_evidence import health_records
        health_observations=health_records(bundle)
        issues=health.get("active_issues",{})
        def field(row, key):
            value = row.get(key)
            return e(value) if isinstance(value, (str, int, float, bool)) else "Unavailable"
        def issue_summary(value):
            if type(value) is int and value >= 0:
                return e(value) + "<small>Reported count</small>"
            if isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value):
                return e(len(value)) + "<small>Reported list entries; not an incident total</small>"
            return "Unavailable"
        health_rows = []
        for index, record in enumerate(health_observations):
            row=record["summaries"][0] if record["summary_state"]=="observed" else {}
            serial=record["serial"]
            label=row.get("name") or record["inventory_label"] or serial
            health_rows.append(tr(e(label), e(serial),
                field(row,"configStatus") if record["summary_state"]=="observed" else e(pretty(record["summary_state"])),
                issue_summary(row.get("activeIssues")),field(row,"topPriorityIssue"),field(row,"recommendedAction"),
                status(record["active_issue_response"].get("status","not_collected"))+
                "<small>"+e(pretty(record["issue_identity_state"]))+"</small>",
                evidence("health",index)))
        body += '<section id="coverage-health"><h2>Configuration deployment health</h2>' + metrics([
            ("Unambiguous device summaries",sum(r["summary_state"]=="observed" for r in health_observations),
             "Count confirmed" if health.get("count_confirmed") and not any(r["summary_state"]=="ambiguous" for r in health_observations) else "Count unverified"),
            ("Ambiguous summaries",sum(r["summary_state"]=="ambiguous" for r in health_observations),"Conflicting or duplicate serial contexts"),
            ("Issue identity conflicts",sum(r["issue_identity_state"]=="identity_conflict" for r in health_observations),"Response does not match request"),
            ("Active issue responses", f"{sum(v.get('status') == 'response_received' for v in issues.values())}/{len(issues)}", "All observed device identifiers"),
            ("Inventory without health summary", len(health.get("inventory_serials_missing_from_summary", [])), "Missing is not healthy"),
            ("Inventory without serial", health.get("inventory_entries_without_serial", "Unavailable"), "Cannot identify device"),
        ]) + '<p>Summary collection: ' + status(health.get("summary_status", "not_collected")) + '</p>'
        body += '<p class="note">Configuration status, scalar issue counts and issue-list entries are reported separately. Missing data does not establish successful deployment. Issue responses have not been semantically qualified. A request-scoped response is not proof of response identity. Duplicate summary records are retained for inspection without selecting one as authoritative.</p>'
        body += table(("Device", "Serial", "Configuration status", "Active issues", "Top issue", "Recommended action", "Issue read", ""), health_rows, search=True)
        body += '<p>' + evidence("health-pages", 0, "Original health summary responses") + "</p>" + '</section>'
    else:
        body += '<section id="coverage-health"><h2>Configuration deployment health</h2><p class="muted">Not collected in this snapshot. Refresh to retrieve Central health evidence.</p></section>'
    assignments = library.get("assignments") or {}
    scope_maps = library.get("scope_maps") or {}
    outcomes = assignments.get("scope_read_outcomes") or {}
    body += '<section id="coverage-assignments"><h2>Discovery and assignments</h2>' + table(("Source", "Status", "Observed records"), [
        tr("Tenant assignments", status(assignments.get("status", "not_collected")) + '<small>' +
           ("Initial count confirmed" if assignments.get("collection_count_verified") else "Initial count unverified") + '</small>',
           str(len(assignments.get("rows", []))) if assignments.get("rows") or assignments.get("status") == "response_received" else "Unavailable"),
        tr("Local scope maps", status(scope_maps.get("status", "not_collected")) + '<small>' +
           ("Count confirmed" if scope_maps.get("collection_count_verified") else "Count unverified") + '</small>',
           str(len(scope_maps.get("rows", []))) if scope_maps.get("rows") or scope_maps.get("status") == "response_received" else "Unavailable"),
        tr("Scoped assignment reads", e(", ".join(f"{pretty(k)}: {v}" for k, v in sorted(outcomes.items())) or "Not collected"), str(sum(outcomes.values()))),
        tr("Additional assignment identities", "Recovered by scoped queries", str(assignments.get("additional_assignments", "Unavailable"))),
        tr("Unqualified device functions", e(", ".join(bundle.get("unqualified_personas", [])) or "None recorded"), str(len(bundle.get("unqualified_personas", []))))])
    body += '<p class="note">Assignment and profile catalog completeness are not verified.</p></section>'
    hierarchy = bundle.get("scope_hierarchy_evidence") or {}
    individual = bundle.get("keyed_assignment_details") or {}
    if hierarchy or individual:
        body += '<section id="coverage-hierarchy"><h2>Direct hierarchy and assignment evidence</h2>'
        body += '<p class="note">Independent reads of discovered scopes and observed assignment identities. They do not establish complete hierarchy or assignment coverage.</p>'
        if hierarchy:
            body += '<h3>Scope hierarchy</h3>' + table(("Scope", "Type", "Status", "Endpoint", "HTTP result", ""), [
                tr(e(r["scope"]), e(r["kind"]), status(r["status"]), e(r.get("endpoint_version", "v1")),
                   e("HTTP " + str(r["http_error"]) if r.get("http_error") else "Response received" if r["status"] == "response_received" else "Unavailable") +
                   (('<small>Alternative: ' + e("HTTP " + str(r["alternate_read"]["http_error"]) if r["alternate_read"].get("http_error") else pretty(r["alternate_read"].get("status", "unknown"))) + '</small>') if r.get("alternate_read") else ""),
                   evidence("hierarchy", index))
                for index, r in enumerate(hierarchy.get("records", []))], search=True)
        if individual:
            body += '<h3>Individual assignments</h3><p>' + e(", ".join(f"{pretty(k)}: {v}" for k, v in sorted(individual.get("outcomes", {}).items()))) + '</p>'
            if individual.get("selector_rejections"):
                body += '<h4>Selectors not queried</h4>' + table(("Reason", "Records"), [
                    tr(e(pretty(k)), str(v)) for k, v in sorted(individual["selector_rejections"].items())])
            assignment_batch, assignment_controls = coverage_batch(root, name, query, "hierarchy",
                list(enumerate(individual.get("records", []))),
                lambda item: " ".join(str(value) for value in (
                    *item[1]["selector"].values(), persona_label(item[1]["selector"]["device-function"]),
                    module_label(item[1]["selector"]["profile-type"]), pretty(item[1]["status"]),
                    "Identical" if item[1].get("body_matches_inventory") is True else
                    "Different" if item[1].get("body_matches_inventory") is False else "Unavailable")))
            body += assignment_controls
            body += table(("Scope", "Device function", "Module", "Profile", "Status", "Body comparison", ""), [
                tr(e(r["selector"]["scope-id"]), e(persona_label(r["selector"]["device-function"])),
                   e(module_label(r["selector"]["profile-type"])), e(r["selector"]["profile-instance"]),
                   status(r["status"]), "Identical" if r.get("body_matches_inventory") is True else
                   "Different" if r.get("body_matches_inventory") is False else "Unavailable",
                   evidence("assignment", index))
                for index, r in assignment_batch], search=True, local_search=False, show_loaded_count=False)
        body += '</section>'
    from .library_visibility import visibility_summary
    visibility = visibility_summary(bundle)
    visibility_batch, visibility_controls = coverage_batch(root, name, query, "visibility", visibility,
        lambda v: " ".join((v["module"], module_label(v["module"]), str(v["definitions"]),
                           str(v["observed_assignments"]))), page_size=50)
    body += '<section id="coverage-visibility"><h2>Library definitions and scope visibility</h2><p>Library objects can be assigned or referenced by other profiles. Empty scope responses do not prove they are unused. Review observed assignments and references before any cleanup.</p>'
    body += visibility_controls + table(("Module", "Library profiles", "Profiles with observed assignments", "Observed assignments",
                   "Positive effective views", "Empty-object views", "Assigned identity observed",
                   "Assigned identity absent (count confirmed)", "Assignment visibility unknown", ""), [
        tr(e(module_label(v["module"])), str(v["definitions"]), str(v["definitions_with_observed_assignments"]),
           str(v["observed_assignments"]), str(v["effective_views"].get("positive", 0)),
           str(v["effective_views"].get("empty_object", 0)), str(v["assignment_visibility"].get("identity_observed", 0)),
           str(v["assignment_visibility"].get("count_confirmed_absence", 0)),
           str(v["assignment_visibility"].get("unverified", 0) + v["assignment_visibility"].get("library_definition_unobserved", 0)),
           f'<a href="{url(root, "assignments", snapshot=name, module=v["module"])}">Review assignments</a> · <a href="{url(root, "library", snapshot=name, module=v["module"])}">Library and references</a>')
        for v in visibility_batch], search=True, local_search=False, show_loaded_count=False) + '</section>'
    from .nac_authorization import nac_collection
    nac_rows = []
    for module in ("auth-profiles", "authz-policies", "identity-stores", "static-tag"):
        view = nac_collection(bundle, module)
        nac_rows.append(tr(e(module_label(module)), status(view.get("status", "not_collected")),
                           str(len(view.get("profiles", {}))), "Confirmed" if view.get("count_confirmed") is True else "Unverified"))
    macs = bundle.get("nac_registrations") or {}
    nac_rows.append(tr("MAC registrations", status(macs.get("status", "not_collected")),
                       str(len(macs.get("rows", []))), "Confirmed" if macs.get("count_confirmed") is True else "Unverified"))
    body += '<section id="coverage-nac"><h2>Central NAC tenant collection</h2><p>Authentication profiles, authorization policies and identity stores use documented tenant-default parameters. Registration pagination is independent of configuration scope reads.</p>' + table(("Resource", "Read result", "Observed records", "Count evidence"), nac_rows) + f'<p><a href="{url(root, "nac", snapshot=name)}">Review NAC identities and authorization</a></p></section>'
    assets = bundle.get("nac_portal_assets") or {}
    if assets:
        body += '<section id="coverage-assets"><h2>Central NAC portal assets</h2><p>Uploaded image metadata and observed portal references. Binary image contents are not collected.</p>'
        body += metrics([("Images observed", len(assets.get("images", [])), "Count confirmed" if assets.get("count_confirmed") else "Count unverified"),
                         ("Individual metadata reads", len(assets.get("details", {})), "Exact observed image identifiers")])
        body += '<p>Inventory: ' + status(assets.get("status", "not_collected")) + '</p>'
        rows = []
        for image in assets.get("images", []):
            from .nac_assets import image_identity
            identity = image_identity(image)
            detail = assets.get("details", {}).get(identity, {})
            references = image.get("referencedBy")
            rows.append(tr(e(image.get("fileName", identity or "Unresolved identity")), e(image.get("mimeType", "Unavailable")),
                str(len(references)) if isinstance(references, list) else "Unavailable",
                status(detail.get("status", "not_collected")),
                inspect("Image metadata", property_table(image) + raw(detail, "Individual metadata response"), "Inspect")))
        body += table(("Image", "MIME type", "Observed references", "Detail read", ""), rows, search=True)
        body += raw(assets.get("list_read", {}), "Original image inventory response") + '</section>'
    source_evidence = body
    body = ""
    catalog = discovery.get("documented_catalog") or {}
    if catalog:
        surveyed = set(library.get("modules", {})) | set(additional) | set(bundle.get("nac_configuration", {}))
        documented = set(catalog["modules"])
        pending = documented - surveyed - {"ethernet-interfaces"}
        body += '<section id="coverage-catalog"><h2>Vendor API catalog</h2>' + metrics([
            ("Published GET definitions", catalog["get_requests"], f'{catalog["unique_get_paths"]} unique paths'),
            ("Profile collections in catalog", len(documented), f'{len(documented & surveyed)} represented in this capture'),
            ("Catalog categories inspected", f'{catalog["folders_read"]}/{catalog["folders_total"]}', "HPE published collection"),
        ])
        body += '<p class="note">Catalog inclusion does not prove live availability. A deep survey attempts unfiltered reads at every discovered scope for documented unadapted collections; successful attempts do not prove semantic completeness. Non-profile operations, keyed reads and service-specific inventories require their own adapters.</p>'
        if pending:
            body += '<p>Profile collections not captured: ' + e(", ".join(sorted(pending))) + '</p>'
        body += f'<p><a href="{e(catalog["source"])}" target="_blank" rel="noopener noreferrer">HPE published API catalog</a> · Revision {e(catalog["source_updated_at"])}</p></section>'
    from .catalog_reconciliation import release_review
    release = release_review()
    body += '<section id="coverage-release-review"><h2>API release review</h2>'
    body += '<p class="muted">Reviewed vendor release notes through '+e(release["reviewed_through"])+'. This is independent of the saved capture. Catalog state is not availability or authorization to collect.</p>'
    body += metrics([("Documented paths reviewed",len(release["paths"]),"Release-note register"),
                     ("Not in pinned catalog",sum(row["catalog_state"]=="not_listed" for row in release["paths"]),"Candidate or excluded paths"),
                     ("Removed-family paths",sum(row["disposition"]=="vendor_removed_family" for row in release["paths"]),"Vendor lifecycle evidence")])
    body += table(("GET path","Release","Pinned catalog","Review disposition","Source"),[
        tr(e(row["path"]),e(row["month"]),e(pretty(row["catalog_state"])),e(pretty(row["disposition"])),
           f'<a href="{e(row["source"])}" target="_blank" rel="noopener noreferrer">HPE notes</a>')
        for row in release["paths"]],search=True)
    alternatives=release["version_candidates"]
    opened=" open" if query.get("coverage_table") == "versions" else ""
    body += '<details class="evidence-disclosure"'+opened+'><summary>Documented alternative API versions ('+str(len(alternatives))+')</summary><p>Exact resource and selector paths only. Shared query keys do not establish equivalent responses, availability or permission to collect.</p>'
    selected,controls=coverage_batch(root,name,query,"versions",alternatives,
        lambda row: row["resource"]+" "+row["query_relationship"]+" "+str(row["versions"]))
    body += '<div id="coverage-versions">'+controls+table(("Resource / selector","Versions and documented query variants","Query relationship"),[
        tr(e(row["resource"]),''.join('<div><strong>'+e(v["version"])+'</strong><small>'+
            e("; ".join(", ".join(keys) or "No documented query keys" for keys in v["query_variants"]))+'</small></div>'
            for v in row["versions"]),e(pretty(row["query_relationship"]))) for row in selected])+'</div></details>'
    selectors=release["selector_version_candidates"]
    opened=" open" if query.get("coverage_table") == "selectors" else ""
    body += '<details class="evidence-disclosure"'+opened+'><summary>Cross-version selector review ('+str(len(selectors))+')</summary><p>Same literal route segments and selector positions, but different documented selector names. These are investigation candidates, not interchangeable selectors or authorization to collect.</p>'
    selected,controls=coverage_batch(root,name,query,"selectors",selectors,
        lambda row:row["route_shape"]+" "+row["relationship"]+" "+str(row["alternatives"]))
    body += '<div id="coverage-selectors">'+controls+table(("Route shape","Documented alternatives","Selector relationship"),[
        tr(e(row["route_shape"]),''.join('<div><strong>'+e(v["path"])+'</strong><small>'+
            e("; ".join(", ".join(keys) or "No documented query keys" for keys in v["query_variants"]))+'</small></div>'
            for v in row["alternatives"]),e(pretty(row["relationship"]))) for row in selected])+'</div></details>'
    body += '<details class="context-help"><summary>Other documented contract changes</summary>'+table(("Topic","Release","Review note","Source"),[
        tr(e(row["topic"]),e(row["month"]),e(row["note"]),f'<a href="{e(row["source"])}" target="_blank" rel="noopener noreferrer">HPE notes</a>')
        for row in release["contract_notes"]])+'</details></section>'
    keyed = bundle.get("keyed_profile_details")
    if keyed:
        outcomes = keyed.get("outcomes", {})
        body += '<section id="coverage-keyed"><h2>Individual profile reads</h2>' + metrics([
            ("Supported keyed modules", len(keyed.get("supported_modules", [])), "Documented single-key selectors"),
            ("Individual reads", sum(outcomes.values()), "Includes failed or invalid selectors"),
            ("Collection-only observations", sum(keyed.get("collection_only_by_module", {}).values()), "Adaptive verification; no individual GET"),
            ("Identity observed", outcomes.get("identity_observed", 0), "Source not qualified"),
        ]) + '<p class="note">Open a profile in Library or Configuration to compare individual and collection responses. Library and saved local identities receive individual reads. Adaptive verification reduces repeated individual reads for identical inherited effective device profiles; exhaustive mode verifies every observed identity. Other resource types require separate adapters.</p>'
        body += f'<p><a class="button" href="{url(root, "assessment", snapshot=name, mode="keyed")}">Review individual profile discrepancies</a></p>'
        body += '<p>' + e(", ".join(f"{pretty(k)}: {v}" for k, v in sorted(outcomes.items())) or "No observed profile identities") + '</p></section>'
    else:
        body += '<section id="coverage-keyed"><h2>Individual profile reads</h2><p class="muted">Not collected. Select Deep catalog collection to retrieve additional individual profile settings.</p></section>'
    ledger = bundle.get("api_read_coverage")
    if ledger:
        operations = ledger.get("operations", [])
        received = sum(bool(r["received"]) for r in operations)
        attempted = sum(bool(r["attempted"]) for r in operations)
        body += '<section id="coverage-operations"><h2>Documented API operation coverage</h2>' + metrics([
            ("Documented GET paths", len(operations), "Includes supplemental release notes"),
            ("Paths attempted", f"{attempted}/{len(operations)}", "Logical GET calls, not retries"),
            ("Paths with responses", f"{received}/{len(operations)}", "Not proof of complete data"),
            ("Paths not attempted", len(operations) - attempted, "Includes intentionally excluded endpoints"),
        ])
        body += '<p class="note">Search by endpoint or category to identify collection gaps. Path parameters and query values are not recorded. A received response may still be empty, partial or uninterpretable. Not attempted includes endpoints outside the collection scope.</p>'
        labels = {"not_attempted": "Not attempted", "no_response": "No successful response",
                  "mixed_outcomes": "Mixed outcomes", "response_received": "Response received"}
        from .coverage_policy import keyed_gap_context, gap_handling, endpoint_disposition, DISPOSITIONS
        from .coverage_navigation import endpoint_disposition_summary
        gap_context = keyed_gap_context(bundle)
        operations = [{**r, "disposition": endpoint_disposition(r, gap_context)} for r in operations]
        body += endpoint_disposition_summary(root, name, operations, query, DISPOSITIONS)
        priority = ("planned_not_read", "failed_read", "mixed_read", "adapter_available",
                    "plan_unqualified", "contract_review", "selector_review", "observed_id_required",
                    "alternate_unqualified", "no_candidates", "principal_required", "privacy_excluded",
                    "alternate_observed", "response_observed")
        ordered_operations = sorted(operations, key=lambda r: (priority.index(r["disposition"]), r["path"]))
        operation_batch, operation_controls = coverage_batch(root, name, query, "operations", ordered_operations,
            lambda r: " ".join((*r["groups"], r["path"], labels.get(r["status"], r["status"]),
                str(r["attempted"]), str(r["received"]), " ".join(f"{pretty(k)}: {v}" for k, v in r["outcomes"].items()),
                "disposition:" + r["disposition"], DISPOSITIONS[r["disposition"]],
                gap_handling(r, gap_context))))
        body += operation_controls
        operation_rows = []
        for row in operation_batch:
            outcomes = ", ".join(f"{pretty(k)}: {v}" for k, v in sorted(row["outcomes"].items()))
            operation_rows.append(tr(e(", ".join(row["groups"])), e(row["path"]),
                                     e(labels.get(row["status"], row["status"])),
                                     str(row["attempted"]), str(row["received"]), e(outcomes or "None"),
                                     e(DISPOSITIONS[row["disposition"]]) + "<small>" +
                                     e(gap_handling(row, gap_context)) + "</small>"))
        body += table(("Category", "GET path", "Read result", "Attempts", "Responses", "Outcomes", "Current handling / next step"), operation_rows, search=True, local_search=False, show_loaded_count=False)
        body += '<p class="note">Current handling describes tool policy, not whether the saved capture attempted or qualified the endpoint. A path selector is not the only possible required parameter.</p>'
        body += '<p>Other or ambiguous GET paths: ' + str(sum(ledger.get("unmatched_get_outcomes", {}).values())) + ' calls. These are not attributed to a documented path.</p></section>'
    else:
        body += '<section id="coverage-operations"><h2>Documented API operation coverage</h2><p class="muted">Not recorded in this snapshot. Collect a fresh audit.</p></section>'
    api_evidence = body
    body = ""
    structured_records = sorted(records, key=lambda r: ({"unqualified": 0, "partial": 1, "qualified": 2}[r["status"]], r["persona"], r["module"]))
    structured_batch, structured_controls = coverage_batch(root, name, query, "structured", structured_records,
        lambda r: " ".join((r["persona"], persona_label(r["persona"]), r["module"], module_label(r["module"]),
                           r["status"], str(r["qualified"]), str(r["total"]))), page_size=50)
    rows = [tr(e(persona_label(r["persona"])), e(module_label(r["module"])), f'{r["qualified"]}/{r["total"]}', status(r["status"]),
               f'<a href="{url(root, "report", snapshot=name, persona=r["persona"], module=r["module"], view="diagnostics")}">View evidence</a>')
            for r in structured_batch]
    body += '<section id="coverage-structured"><h2>Scoped configuration</h2>' + structured_controls + table(("Device function", "Module", "Qualified scopes", "Read status", ""), rows, search=True, local_search=False, show_loaded_count=False) + '</section>'
    structured_library = library.get("modules", {})
    library_records = [(m, "structured", v) for m, v in sorted(structured_library.items())]
    library_records += [(m, "raw", additional.get(m, {}).get("library", {}))
                        for m in sorted((unknown | survey | set(additional)) - set(structured_library))]
    library_batch, library_controls = coverage_batch(root, name, query, "library", library_records,
        lambda r: " ".join((r[0], module_label(r[0]), "Adapter available" if r[1] == "structured" else "Raw evidence",
                           "Observed type" if r[0] in unknown else "Documented survey",
                           pretty(r[2].get("status", "not_collected")),
                           "Count confirmed" if r[2].get("count_confirmed" if r[1] == "structured" else "collection_count_verified") else "Count unverified",
                           str(len(r[2].get("profiles", {}))))), page_size=50)
    rows = []
    for m, kind, v in library_batch:
        if kind == "structured":
            rows.append(tr(e(module_label(m)), badge("Adapter available"), status(v.get("status", "not_collected")),
                           str(len(v.get("profiles", {}))) if v.get("status") == "list_parsed" else "Unavailable",
                           e("Count confirmed" if v.get("count_confirmed") else "Count unverified"),
                           f'<a href="{url(root, "library", snapshot=name, module=m)}">Open collection</a>'))
        else:
            source = "Observed type" if m in unknown else "Documented survey"
            rows.append(tr(e(module_label(m)), badge("Raw evidence", "warn") + f'<small>{e(source)}</small>',
                           status(v.get("status", "not_collected")), "Unavailable",
                           e("Count confirmed" if v.get("collection_count_verified") else "Count unverified"),
                           f'<a href="{url(root, "unadapted", snapshot=name, module=m)}">Inspect evidence</a>'))
    structured_content=body
    library_content = '<section id="coverage-library"><h2>Distinct Library profile collections</h2>' + library_controls + table(
        ("Profile type", "Interpretation", "Library read", "Parsed profiles", "Collection count", ""), rows, search=True, local_search=False, show_loaded_count=False) + '<details><summary>Library collection counting</summary><p>Modules with both structured and supplemental reads appear once. Supplemental evidence remains available from the collection or the scoped evidence table.</p></details></section>'
    body = ""
    if additional:
        supplemental_records = []
        for m, v in sorted(additional.items()):
            reads = [s[k] for s in v.get("source_views", []) for k in ("committed", "effective")]
            captured = sum(r.get("status") == "response_received" for r in reads)
            counted = sum(r.get("collection_count_verified") is True for r in reads)
            catalog_scope = v.get("catalog_scope_coverage", {})
            gap = catalog_scope.get("unfiltered_scopes_not_surveyed", catalog_scope.get("all_function_scopes_not_surveyed"))
            supplemental_records.append((m, len(v.get("source_views", [])), captured, len(reads), counted, gap))
        supplemental_batch, supplemental_controls = coverage_batch(root, name, query, "supplemental", supplemental_records,
            lambda r: " ".join((r[0], module_label(r[0]), *(str(x) for x in r[1:]))), page_size=50)
        scoped = [tr(e(module_label(m)), str(attempted), f"{captured}/{total}", str(counted),
                     str(gap) if gap is not None else "Unavailable",
                     f'<a href="{url(root, "unadapted", snapshot=name, module=m)}">Inspect settings</a>')
                  for m, attempted, captured, total, counted, gap in supplemental_batch]
        body += '<section id="coverage-supplemental"><h2>Additional scoped configuration</h2><p class="filter-hint">These reads preserve returned data without assuming profile identity or scope applicability. Scopes not surveyed are not verified empty. Fast catalog may miss previously unobserved local-only configuration; use Deep catalog for all supplemental scope surveys. Rejected or incomplete reads remain visible.</p>' + supplemental_controls + table(
            ("Profile type", "Scope views attempted", "Responses captured", "Count-confirmed reads", "Unfiltered scopes not surveyed", ""), scoped, search=True, local_search=False, show_loaded_count=False) + '</section>'

    collections=[("structured",structured_content),("library",library_content),("supplemental",body)]
    active=query.get("coverage_table")
    collections.sort(key=lambda item:item[0]!=active)
    groups=[
        ("Expected reads and known limits","What should have been read for each profile type, and what this tool cannot confirm.",supporting_evidence,("qualification","contracts","module-references")),
        ("Deployment, assignments and NAC","What was read about deployment health, assignments, Library visibility and NAC.",source_evidence,("hierarchy","visibility")),
        ("API requests and versions","Which documented Central requests were made, and which were not.",api_evidence,("operations","versions","selectors")),
        ("Reads by scope and Library collection","The result of every configuration and Library read.","".join(content for _,content in collections),("structured","library","supplemental")),
    ]
    if any(active in tables for *_,tables in groups):
        groups.sort(key=lambda item:active not in item[3])
        body=header+coverage_group(*groups.pop(0))
        body+='<details class="coverage-group"><summary>What is missing or uncertain</summary>'+gap_content+'</details>'
    else:
        body=header+gap_content
    body+='<section data-no-section-index><h2>Read details</h2>'+"".join(coverage_group(*group) for group in groups)+'</section>'
    return page("Module coverage", body, workspace.nav(name), extra_css=COVERAGE_CSS)


def explorer_view(workspace, query):
    if query.get("mode") == "entities":
        from .entity_search import entity_search_view
        return entity_search_view(workspace, query)
    if query.get("mode") == "evidence":
        from .configuration_search import evidence_view
        return evidence_view(workspace, query)
    if query.get("mode") == "search":
        from .configuration_search import search_view
        return search_view(workspace, query)
    from .central_tool import config_review_rows, configuration_view_shape
    loaded, empty = load(workspace, query, "Configuration explorer", "report", include_fingerprint=True)
    if empty:
        return empty
    root, name, bundle, picker, fingerprint = loaded
    personas = sorted(bundle["results"])
    if not personas:
        return page("Configuration explorer", intro("Configuration", "No configuration captured.", picker), workspace.nav(name))
    persona = query.get("persona", personas[0])
    if persona not in personas:
        raise ValueError("Unknown persona")
    entry = bundle["results"][persona]
    scope = query.get("scope", "")
    modules = sorted(entry["modules"])
    module = query.get("module", "" if scope else ("layer2-vlan" if "layer2-vlan" in modules else modules[0] if modules else ""))
    if module and module not in modules:
        raise ValueError("Unknown module")
    if scope and scope not in {s["id"] for s in entry["scopes"]}:
        raise ValueError("Unknown scope")
    mode = query.get("view", "diagnostics" if query.get("diagnostics") else "all" if scope else "local")
    if mode not in ("all", "local", "diagnostics"):
        raise ValueError("Unknown view")
    identity_filter = query.get("identity")
    if identity_filter is not None and (not module or not scope or mode == "diagnostics"):
        raise ValueError("An exact profile filter requires a scope and module")
    detail_only = query.get("detail") == "1"
    if detail_only:
        from .review_dispositions import snapshot_binding
        binding = snapshot_binding(workspace, name, bundle)
    else:
        binding = read_only_view_binding(workspace, name, fingerprint)
    if detail_only and (not module or not scope or query.get("binding") != binding
                        or (mode != "diagnostics" and identity_filter is None)):
        raise ValueError("Profile or snapshot changed; reopen the configuration explorer")
    render_details = detail_only or identity_filter is not None or (mode == "diagnostics" and bool(scope and module))
    def control(mod, view, title, identity=None):
        params = dict(snapshot=name, persona=persona, module=mod, scope=view["scope"], view=mode)
        if identity is not None:
            params["identity"] = identity
        href = url(root, "report", **params)
        endpoint = url(root, "report", **params, detail="1", binding=binding)
        return (f'<button type="button" class="quiet inspect-trigger" data-inspect data-inspect-url="{endpoint}">Inspect</button>'
                f'<noscript><a href="{href}">Inspect {e(title)}</a></noscript>')
    def detail_template(title, content):
        return '<template data-advisor-evidence><div class="inspector-title"><h2>' + e(title) + '</h2></div>' + content + '</template>'
    controls = scope_filter_form(root, "report", name, bundle, persona, (
        ("module", "Module", module, module_options),
        ("scope", "Scope", scope, lambda entry: [("", "All scopes")] + sorted(
            [(s["id"], f'{pretty(s["kind"])} / {s.get("name") or s["id"]}') for s in entry["scopes"]],
            key=lambda pair: pair[1].casefold()))),
        submit="Show", extra_fields=(("view", "View", mode, [("local", "Local profiles"), ("all", "All captured profiles"),
                                  ("diagnostics", "Incomplete API results")]),))
    rows = []
    records = [r for r in config_review_rows(bundle) if r[0] == persona and (not module or r[1] == module) and (not scope or r[3]["scope"] == scope)]
    for _, mod, scope_name, view in records:
        review = view["review"]
        if not review["qualified"]:
            if mode == "diagnostics":
                if render_details:
                    content = raw({"local": configuration_view_shape(view["local_view"]),
                                   "effective": configuration_view_shape(view["effective_view"]), "review": review})
                    if detail_only:
                        return detail_template(scope_name, content)
                    action = inspect(scope_name, content)
                else:
                    action = control(mod, view, scope_name)
                rows.append(tr(e(scope_name), e(module_label(mod)), "—", badge("Not qualified"), action))
            elif mode == "all":
                # Show independently parsed bodies even if the other read failed.
                # Do not feed these incomplete views into consolidation.
                from .central_tool import CONFIG_MODULES, observed_profile_candidates, profile_body
                available = {kind: observed_profile_candidates(view[kind + "_view"], CONFIG_MODULES[mod][0])
                             if mod in CONFIG_MODULES else view[kind + "_view"].get("profiles", {})
                             for kind in ("local", "effective")}
                for identity in sorted(set().union(*(p.keys() for p in available.values()))):
                    if identity_filter is not None and identity != identity_filter:
                        continue
                    saved = available.get("local", {}).get(identity)
                    effective = available.get("effective", {}).get(identity)
                    title = title_profile(identity, saved or effective)
                    if render_details:
                        detail = '<p class="note">Only independently retrieved settings are shown. Source and comparison are not verified.</p>'
                        if saved is not None:
                            detail += '<h3>Saved settings</h3>' + property_table(profile_body(saved))
                        if effective is not None:
                            detail += '<h3>Effective settings</h3>' + property_table(profile_body(effective))
                        detail += keyed_profile_evidence(bundle, persona, view["scope"], mod, identity)
                        if detail_only:
                            return detail_template(title, detail)
                        action = inspect(title, detail)
                    else:
                        action = control(mod, view, title, identity)
                    rows.append(tr(e(scope_name), e(module_label(mod)), e(title),
                                   badge("Partial evidence", "warn") + '<small>Source and comparison are not verified.</small>', action))
            continue
        if mode == "diagnostics":
            continue
        for r in review["profiles"]:
            if identity_filter is not None and r["identity"] != identity_filter:
                continue
            if mode == "local" and (r["local"] is None or r["status"] == "default_profile"):
                continue
            title = title_profile(r["identity"], r["local"] or r["effective"])
            if render_details:
                detail = '<h3>Global comparison</h3>' + diff_table(r["global_differences"], "Local", "Global") + '<h3>Effective settings</h3>' + property_table(r["effective"]) + raw(r)
                detail += keyed_profile_evidence(bundle, persona, view["scope"], mod, r["identity"])
                if detail_only:
                    return detail_template(title, detail)
                action = inspect(title, detail)
            else:
                action = control(mod, view, title, r["identity"])
            preview = '<div class="inline-compare">' + inline_diff(r.get("global_differences"), "Saved / local", "Global") + '</div>'
            action = finding_actions(action, copy_button(remediation_text(
                scope_name, title, module_label(mod), profile_state_label(r["status"]),
                "Review the saved and Global settings before any Central change.")))
            rows.append(tr(f'<strong>{e(scope_name)}</strong><small>{e(pretty(view["scope_kind"]))}</small>', e(module_label(mod)), '<strong>' + e(title) + '</strong>' + preview,
                           badge(profile_state_label(r["status"]), "good" if r["status"] in ("inherited", "shared", "local_matches_global") else "warn" if r["status"] in ("source_conflict", "local_differs_from_global", "local_effective_mismatch") else "neutral"), action))
    if detail_only:
        raise ValueError("Profile evidence no longer available; reopen the configuration explorer")
    q = sum(v["review"]["qualified"] for _, _, _, v in records)
    body = intro("Configuration", "Inspect captured profiles at a selected scope or module.", picker) + '<section class="filter-section">' + controls + '</section>'
    related_searches = (f'<div class="workspace-actions"><a class="button" href="{url(root, "report", snapshot=name, mode="search")}">Search all captured configuration</a>'
                        f'<a class="button" href="{url(root, "report", snapshot=name, mode="entities")}">Find devices and profiles</a></div>')
    if identity_filter is not None:
        body += '<p>Exact profile: <strong>' + e(identity_filter) + '</strong> · '
        body += f'<a href="{url(root, "report", snapshot=name, persona=persona, scope=scope, module=module, view=mode)}">Show all profiles at this scope</a></p>'
    body += f'<section id="configuration-profile-worklist" data-snapshot-binding="{e(binding)}"><h2>Captured profiles</h2><p class="muted">{q}/{len(records)} selected scope views qualified.</p>' + table(("Scope", "Module", "Profile", "Source / state", ""), rows, search=True) + '</section>'
    body += '<details class="context-help"><summary>Related search tasks</summary>' + related_searches + '</details>'
    body += f'<p class="note">For grouped consolidation recommendations, open <a href="{url(root, "advisor", snapshot=name)}">Consolidation</a>. Global comparison does not establish inheritance or safe removal.</p>'
    # Preserve the standalone report and CSV export through a separate optional route.
    body += f'<p><a href="{url(root, "legacy-report", snapshot=name)}">Open full evidence report / CSV export</a></p>'
    return page("Configuration explorer", body, workspace.nav(name))
