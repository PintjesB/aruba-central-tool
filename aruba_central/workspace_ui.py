"""Shared, self-contained UI for the local Central workspace.

All captured data is escaped. No third-party assets or network calls.\nOnly UI preferences are stored in browser session storage.
"""
import re
import json
from html import escape
from pathlib import Path
from urllib.parse import urlencode


def e(value):
    return escape(str(value), quote=True)


MODULES = {
    "layer2-vlan": "VLANs", "vlan-interfaces": "VLAN interfaces",
    "ethernet-interfaces": "Ethernet ports", "portchannels": "Link aggregation",
    "sw-port-profiles": "Switch port profiles", "wlan-ssids": "Wireless networks",
    "roles": "Roles", "system-info": "Device identity", "ap-system": "AP system",
    "switch-system": "Switch system", "auth-profiles": "NAC authentication",
    "auth-servers": "Authentication servers", "ntp": "NTP", "dns": "DNS",
    "snmp": "SNMP", "snmp-trap": "SNMP traps", "qos-global": "Global QoS",
    "qos-queues": "QoS queues",
}
PERSONAS = {"ACCESS_SWITCH": "Access switches", "AGG_SWITCH": "Aggregation switches",
            "CORE_SWITCH": "Core switches", "CAMPUS_AP": "Campus APs",
            "MICROBRANCH_AP": "Microbranch APs", "Library": "Library"}
TITLES = {"Snapshots": "Overview", "Consolidation advisor": "Consolidation",
          "Engineering review": "Compare", "Module coverage": "Coverage",
          "Library": "Library", "Scopes": "Inventory", "Compare devices": "Compare",
          "Configuration explorer": "Inventory", "Profile evidence": "Coverage",
          "Compare": "Compare", "Switch security": "Inventory", "Device groups": "Inventory",
          "Plan one assignment": "Library", "Device overrides": "Overrides",
          "Configuration assessment": "Findings", "Standards compliance": "Findings",
          "Configuration drift": "Findings", "Compliance trends": "Findings",
          "Library assignments": "Library", "NAC identities": "Compare",
          "Dependency impact": "Compare", "Configuration sources": "Compare",
          "Saved filters": "Coverage", "Find devices and profiles": "Overview"}


def module_label(value):
    return MODULES.get(value, str(value).replace("-", " ").capitalize())


def persona_label(value):
    return PERSONAS.get(value, str(value).replace("_", " ").capitalize())


def profile_cell(row):
    """The profile first, then its type, as engineers name it."""
    return f'<strong>{e(row["identity"])}</strong><small>{e(module_label(row["module"]))}</small>'


def audit_rule_criteria(rule):
    """Show the exact evaluated predicate without rounding or hiding its type."""
    body='<p class="compact-review-summary audit-criteria">'+e(persona_label(rule["persona"]))+' · '+e(module_label(rule["module"]))+' · '+e(rule["field"])+' · '+e(pretty(rule["operator"]))
    literal=None if rule["operator"] in ("present","absent") else json.dumps(rule["expected"],ensure_ascii=True,allow_nan=False)
    if literal is not None and len(literal)<=100:
        body+=' <code data-audit-expected>'+e(literal)+'</code>'
    body+='</p>'
    if literal is not None and len(literal)>100:
        body+='<details class="context-help audit-criteria"><summary>Expected JSON value</summary><pre data-audit-expected>'+e(literal)+'</pre></details>'
    selectors=[]
    if rule.get("scope"):selectors.append("Scope ID: "+rule["scope"])
    if rule.get("identity"):selectors.append("Profile: "+rule["identity"])
    if selectors:body+='<p class="compact-review-summary">'+e(" · ".join(selectors))+'</p>'
    return body


def empty_collection_evidence(result, noun, coverage_href):
    """Empty captured collections are not interchangeable with unavailable reads."""
    status=result["collection_status"]
    if status=="list_parsed" and result["count_confirmed"]:
        title=f"No {noun} in the count-confirmed capture"
        explanation="This describes only the selected captured collection, not live configuration."
    elif status=="list_parsed":
        title=f"No {noun} returned"
        explanation="The collection count is unverified. Absence is not established. Treat it as unknown, not as empty."
    else:
        title=f"{noun.capitalize()} unavailable"
        explanation="Collection evidence: "+pretty(status)+". Absence is not established. Treat it as unknown, not as empty."
    return ('<section class="evidence-empty"><h2>'+e(title)+'</h2><p>'+e(explanation)
            +'</p><p><a href="'+coverage_href+'">Review capture coverage</a></p></section>')


def pretty(value):
    if value is None:
        return "Not available"
    return str(value).replace("_", " ").replace("-", " ").capitalize()


PROFILE_STATES = {
    "default_profile": "Central default profile",
    "local_matches_global": "Local copy matches Global",
    "local_differs_from_global": "Local settings differ from Global",
    "local_without_global_match": "No matching Global profile",
    "global_reference_unverified": "Global comparison unavailable",
    "device_local_profile": "Device-specific configuration",
    "global_local_profile": "Defined locally at Global",
    "inherited": "Inherited from a higher scope",
    "shared": "Shared Library profile",
    "source_conflict": "Source information disagrees",
    "local_effective_mismatch": "Saved and effective settings differ",
    "effective_source_unverified": "Effective source unknown",
    "effective_only_unverified": "Effective settings only",
}


def profile_state_label(value):
    return PROFILE_STATES.get(value, pretty(value))


def raw(value, label="Technical evidence"):
    return f'<details class="raw"><summary>{e(label)}</summary><pre>{e(json.dumps(value, indent=2, ensure_ascii=False))}</pre></details>'


def badge(label, tone="neutral"):
    return f'<span class="tag {e(tone)}">{e(label)}</span>'


def status(value):
    tone = ("good" if value in ("qualified", "list_parsed", "matching", "observed", "exact_match", "response_received")
            else "warn" if value in ("partial", "different", "not_observed", "different_body", "count_mismatch")
            else "neutral")
    labels = {"list_parsed": "Retrieved", "response_received": "Retrieved", "empty_object": "Unverified empty",
              "not_observed": "Not observed", "exact_match": "Identical", "different_body": "Different",
              "schema_unresolved": "Response format not recognized", "unqualified": "Not qualified",
              "qualified": "Complete", "partial": "Partial read", "absent": "Profile not returned",
              "unknown": "Cannot compare", "matching": "Identical settings", "different": "Different settings",
              "left_only": "Only on reference device", "right_only": "Only on compared device",
              "request_rejected": "API request rejected", "count_mismatch": "API counts disagree"}
    return badge(labels.get(value, pretty(value)), tone)


def table(headers, rows, *, search=False, label="Search", style="", default_hidden=(), local_search=True, export_csv=True, view_options=True, force_search=False, toolbar_prefix="", sticky_action=True, mobile_records=None, toolbar_actions="", before_rows="", show_loaded_count=True, order_visible_page=False, empty_text=""):
    rows = list(rows)
    # Default visibility affects presentation only; search and CSV retain every cell.
    fixed = {"action", "actions", "review", "evidence", "select"}
    hidden_columns = [str(index) for index, name in enumerate(headers)
                      if search and len(headers) >= 4 and index and name and name.lower() not in fixed
                      and name in default_hidden]
    no_records = not rows and not style
    # Short lists need no local search unless hidden metadata is searchable.
    show_search = local_search and (force_search or len(rows) > 8 or bool(hidden_columns))
    view_options = view_options and (bool(hidden_columns) or len(rows) > 15)
    header = "".join(
        f'<th scope="col"><button type="button" class="table-sort" data-sort-column="{index}">{e(h)}<span aria-hidden="true" class="sort-indicator"></span></button></th>'
        if search and h else f'<th scope="col">{e(h)}</th>'
        for index, h in enumerate(headers))
    table_class = f' class="{e(style)}"' if style else ""
    if sticky_action and search and len(headers) >= 4 and headers[-1].lower() in ("", "action", "actions", "review", "evidence"):
        table_class += ' data-sticky-action="true"'
    controls = ""
    if search:
        search_control = (f'<div class="searchbox table-search"><label><span class="search-label">{e(label)}</span>'
                    '<span class="search-field">' + icon("search") + '<input type="search" data-table-search placeholder="Search records">'
                    '<button type="button" class="table-search-clear" data-clear-table-search aria-label="Clear table search" title="Clear table search" hidden>' + icon("close") + '</button></span></label></div>') if show_search else ""
        controls = ('<div class="table-toolbar">' + toolbar_prefix + search_control +
                    '<div class="table-options"><span data-table-count class="' + ("muted" if show_loaded_count or local_search else "sr-only") + '" aria-live="polite"></span>' + toolbar_actions +
                    '<label>Rows per page<select data-page-size><option>30</option><option>50</option><option>100</option></select></label>'
                    + ('<details class="table-view-control" data-table-view hidden><summary>View</summary><div class="table-view-panel">'
                    '<strong>Table appearance</strong><label><input type="checkbox" data-compact-table> Compact rows</label>'
                    '<div data-column-options></div><small>Search and CSV still include all named columns.</small>'
                    '<button type="button" data-reset-table-view>Restore default view</button></div></details>' if view_options else "")
                    + (('<button type="button" data-export-csv title="Download all matching row summaries, not just the current page">Export filtered CSV</button>'
                       if local_search else '<button type="button" data-export-csv title="Download every record in this loaded batch">Export batch CSV</button>') if export_csv else "") + '</div></div>')
    pager = ('<div class="table-toolbar paging"><button type="button" data-prev aria-label="Previous page">Previous</button>'
             '<span data-page class="muted" tabindex="-1"></span><button type="button" data-next aria-label="Next page">Next</button></div>') if search else ""
    empty = ('<p data-table-empty class="empty-grid-message">' + e(empty_text or "No records in this view.") + '</p>' if no_records else
             '<p data-table-empty class="empty" hidden>No matching records.</p>' if search else "")
    narrow = not style and len(headers) <= 3
    select_column = bool(headers and headers[0].casefold() == "select")
    if mobile_records is None:
        mobile_records = search and style in ("", "override-table") and len(headers) >= 4 and headers[-1].lower() in ("", "action", "actions", "review", "evidence")
    return ('<div class="data-grid"' + (' data-record-worklist' if mobile_records else '') + (' data-paginated' if search else '') + (' data-batch-grid' if search and not local_search else '') + (' data-narrow-grid' if narrow else '')
            + (' data-order-visible-page' if order_visible_page else '')
            + (' data-empty-grid' if no_records else '') + (' data-selection-grid' if select_column else '')
            + (f' data-default-hidden="{e(",".join(hidden_columns))}"' if hidden_columns else '') + '>' + controls + before_rows
            + f'<div class="table-scroll"><table{table_class}><thead><tr>{header}</tr></thead><tbody>'
            + "".join(rows) + '</tbody></table></div>' + empty + pager + '</div>')


def choice_list(groups, *, label, attribute, placeholder="Find a choice"):
    """Compact checkbox picker. Each item is (value, accessible name, title,
    secondary text, selected); group names and all captured text are escaped."""
    count = sum(len(items) for _, items in groups)
    content = (f'<div class="choice-list" data-choice-list role="group" aria-label="{e(label)}">'
               + (f'<div class="choice-toolbar"><label class="choice-search"><span class="sr-only">{e(placeholder)}</span>'
                  + icon("search") + f'<input type="search" data-choice-search placeholder="{e(placeholder)}"></label>'
                  '<label class="choice-selected"><input type="checkbox" data-choice-selected> Selected only</label></div>' if count else "")
               + '<div class="choice-scroll">')
    for heading, items in groups:
        if not items:
            continue
        content += '<div class="choice-group" data-choice-group><h3>' + e(heading) + '</h3>'
        for value, accessible, title, detail, checked in items:
            content += (f'<label class="choice-row" data-choice-row><input type="checkbox" {attribute}="{e(value)}" '
                        f'aria-label="{e(accessible)}"{" checked" if checked else ""}>'
                        f'<span class="choice-name">{e(title)}</span>'
                        + (f'<small>{e(detail)}</small>' if detail else "") + '</label>')
        content += '</div>'
    return content + ('</div><p class="choice-empty muted" data-choice-empty hidden>No matching choices.</p>' if count else '<p class="muted">No choices available.</p></div>') + '</div>'


def tr(*cells, attrs=""):
    return f"<tr{attrs}>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


READ_ONLY_NOTE = "Read-only workspace — copy remediation steps; live push disabled."


def copy_button(text, label="Copy steps"):
    """One-click clipboard action. Text must already be derived from saved evidence."""
    return (f'<button type="button" class="quiet copy-action" data-copy-text="{e(text)}" '
            f'aria-label="{e(label)}">{e(label)}</button>')


def finding_actions(*parts):
    return '<div class="finding-actions">' + "".join(parts) + '</div>'


def remediation_text(*lines):
    body = [str(line).strip() for line in lines if str(line).strip()]
    body.append(READ_ONLY_NOTE)
    return "\n".join(body)


def inspect(title, content, label="Inspect"):
    return (f'<button class="quiet inspect-trigger" type="button" data-inspect>{e(label)}{icon("chevron")}</button>'
            f'<template><div class="inspector-title"><h2>{e(title)}</h2></div>{content}</template>')


def setting_value(value):
    """Render typed configuration data without converting it to a JSON string.

    Keep exact field names and values; null, missing, false and empty
    containers remain distinct. All Central-controlled text is escaped.
    """
    if value is None:
        return '<span class="value-empty">Null</span>'
    if isinstance(value, bool):
        return '<span class="value-bool">' + ("True" if value else "False") + '</span>'
    if isinstance(value, dict):
        if not value:
            return '<span class="value-empty">Empty object</span>'
        return '<dl class="value-object">' + "".join(
            f'<div><dt>{e(key)}</dt><dd>{setting_value(item)}</dd></div>'
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))) + '</dl>'
    if isinstance(value, list):
        if not value:
            return '<span class="value-empty">Empty list</span>'
        return '<ul class="value-list">' + "".join(f'<li>{setting_value(item)}</li>' for item in value) + '</ul>'
    if isinstance(value, str) and value == "":
        return '<span class="value-empty">Empty string</span>'
    return '<span class="value-scalar">' + e(value) + '</span>'


def ordered_list_movement(left, right):
    """Map exact occurrences only; never infer semantic equivalence."""
    from collections import defaultdict, deque
    from .central_tool import canonical
    if not isinstance(left, list) or not isinstance(right, list) or len(left) != len(right):
        return None
    positions = defaultdict(deque)
    for index, value in enumerate(right, 1):
        positions[canonical(value)].append(index)
    moves = []
    for index, value in enumerate(left, 1):
        available = positions.get(canonical(value))
        if not available:
            return None
        destination = available.popleft()
        if index != destination:
            moves.append((index, destination))
    return moves


def inline_diff(fields, left="Local", right="Reference"):
    """Compact comparison that stays inside a worklist cell on small screens."""
    if fields is None:
        return status_pill(None)
    if not fields:
        return status_pill([])
    rows = []
    for item in fields:
        path = ".".join(map(str, item.get("path") or [])) or "(root)"
        rows.append('<div class="inline-diff-row"><strong>' + e(path) + '</strong>'
                    + '<span><small>' + e(left) + '</small>' + setting_value(item.get("local_value") if "local_value" in item else None) + '</span>'
                    + '<span><small>' + e(right) + '</small>' + setting_value(item.get("reference_value") if "reference_value" in item else None) + '</span></div>')
    keys = ", ".join(".".join(map(str, item.get("path") or [])) or "(root)" for item in fields[:3])
    return status_pill(fields) + ' <span class="mono">' + e(keys) + "</span>"


def diff_table(fields, left="Local", right="Reference"):
    if fields is None:
        return '<p class="empty">No comparable reference captured.</p>'
    if not fields:
        return '<p class="inline-good">Captured configuration bodies are identical.</p>'
    kinds = {"missing_local": "Missing from first observation", "missing_reference": "Missing from second observation",
             "null_vs_value": "Null vs explicit value", "type_difference": "Value types differ",
             "value_difference": "Values differ"}
    types = {"str": "String", "int": "Integer", "float": "Number", "bool": "Boolean",
             "dict": "Object", "list": "Ordered list", "NoneType": "Null"}
    def value(d, key, type_key):
        if key not in d:
            return '<span class="value-empty">Not returned</span>'
        kind = d.get(type_key, type(d[key]).__name__)
        value = d[key]
        if isinstance(value, list) and value:
            rendered = '<ol class="diff-ordered-list">' + "".join(
                '<li>' + setting_value(item) + '</li>' for item in value) + '</ol>'
        else:
            rendered = setting_value(value)
        return '<small class="diff-type">' + e(types.get(kind, pretty(kind))) + '</small>' + rendered
    def field(d):
        path = ".".join(map(str, d["path"])) or "(root)"
        kind = kinds.get(d.get("kind"), "Observed difference")
        movement = ordered_list_movement(d.get("local_value"), d.get("reference_value"))
        details = ""
        if movement:
            kind = "Same exact list members, different order"
            # Match repeated equal entries by occurrence, not inferred identity.
            details = '<small>' + e(f"{len(movement)} positions differ. Order may be significant.") + '</small>'
            details += '<details><summary>Position changes</summary><ol class="diff-moves">' + "".join(
                f'<li>Position {start} to {end}</li>' for start, end in movement) + '</ol></details>'
        return '<strong class="diff-path">' + e(path) + '</strong><small>' + e(kind) + '</small>' + details
    return table(("Setting", left, right), [tr(field(f), value(f, "local_value", "local_type"),
                value(f, "reference_value", "reference_type")) for f in fields], style="setting-table typed-diff")


def property_table(data):
    if not isinstance(data, dict) or not data:
        return '<p class="empty">No settings captured.</p>'
    return table(("Setting", "Value"), [tr(e(key), setting_value(value))
                                        for key, value in sorted(data.items())], style="setting-table")


def review_table(headers, rows, *, search=False):
    """Report-owned export; small result sets need no worklist toolbar."""
    rows = list(rows)
    return table(headers, rows, search=search and len(rows) > 8,
                 export_csv=False, view_options=False, mobile_records=len(headers) >= 4)


def metrics(items):
    cards = []
    for item in items:
        label, value, note = item[:3]
        # Counts and ratios deserve prominent typography; status text does not.
        numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
        if isinstance(value, str):
            numeric = bool(re.fullmatch(r"[0-9][0-9., /%+-]*", value))
        value_class = "metric-value" if numeric else "metric-value metric-status"
        content = f'<span>{e(label)}</span><strong class="{value_class}">{e(value)}</strong>' + (f'<small>{e(note)}</small>' if note else "")
        if len(item) == 4:
            cards.append(f'<a class="metric-card metric-link" href="{e(item[3])}">' + content + icon("arrow") + '</a>')
        else:
            cards.append('<div class="metric-card">' + content + '</div>')
    return '<div class="overview-metrics">' + "".join(cards) + '</div>'


def verification_tabs(root,snapshot,route,active,tasks):
    from .workspace_views import url
    return '<nav class="verification-tabs" aria-label="Review task">'+"".join(
        f'<a href="{url(root,route,snapshot=snapshot,task=task)}"'+(' aria-current="page"' if task==active else '')+'>'+e(label)+'</a>'
        for task,label in tasks)+'</nav>'


# Result, detail and export pages that have no catalog entry of their own.
DETAIL_PURPOSES = {
    "Invalid request": "This link or form selection does not match the open snapshot.",
    "Page not found": "There is no tool at this address.",
    "Snapshot unavailable": "The selected snapshot could not be opened.",
    "Collection performance history": "See how long the last five snapshots took to collect.",
    "Live collection": "See what the running collection has read so far.",
    "Connection test": "See whether Central accepted the credentials. Nothing was saved.",
    "Customer workspaces": "Pick the customer folder you want to work in.",
    "Configuration consistency": "Compare one profile type across devices to see which ones differ.",
    "Profile field templates": "Turn settings from a profile you trust into checks you can run on other devices.",
    "Cohort configuration sources": "Pick a group of devices and a profile to see which scope each device gets it from.",
    "Assignment review": "See which devices would receive this Library profile at the scopes you picked.",
    "Multi-profile assignment review": "See which devices would receive these Library profiles at the scopes you picked.",
    "Assignment evidence": "See the captured record behind this assignment.",
    "Create audit collection": "Group several setting checks so you can run them together.",
    "Edit audit collection": "Change the checks in this collection, then run or save it.",
    "Review group changes": "See what a device move or a new group name would affect.",
    "Port profile review": "See which settings the selected ports share.",
    "Port template review": "See where the selected ports differ from the template.",
    "Portable project template": "Match each item in the template to a profile in this snapshot.",
    "VLAN identity review": "Compare the captured VLAN names with the name you propose.",
    "Registration evidence": "See everything captured for this registered client.",
    "NAC policy evidence": "See the conditions and results of this captured policy.",
    "NAC tag review": "See which clients carry this tag and which policies use it.",
    "Policy evidence": "See the captured rules in evaluation order.",
    "Captured configuration evidence": "See the captured response that contains this setting.",
    "Private reference report": "Save every reference that matches your filters as a JSON file.",
    "Private dependency report": "Save everything that uses this profile, and everything it needs, as a JSON file.",
    "Private identity report": "Save the exact profile names found in this snapshot as a JSON file.",
    "Export private NAC report": "Save the captured clients, tags and policies as a JSON file.",
    "Export private assignment review": "Save the captured assignments as a JSON file.",
}


def page_purpose(title):
    """One plain sentence per page, so a tool explains itself on arrival."""
    from .workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
    title = {"Compare devices": "Compare"}.get(title, title)
    catalog = (*(entry for _, entries in NAVIGATION for entry in entries), *WORKBENCHES, *QUICK_WORKBENCHES)
    return next((entry[3] for entry in catalog if entry[1] == title), DETAIL_PURPOSES.get(title, ""))


def intro(title, subtitle="", action="", *, lead=""):
    # The catalog sentence is the visible lead; longer evidence caveats passed as
    # subtitles belong beside the result they qualify.
    lead = lead or page_purpose(title)
    return (f'<div class="page-intro"><div><h1>{e(title)}</h1></div>' + action + '</div>'
            + (f'<p class="page-lead">{e(lead)}</p>' if lead else ""))


def start_here(title, detail, content=""):
    """First-visit guidance for a tool that needs one choice before it can answer."""
    return (f'<section class="start-here"><h2>{e(title)}</h2>' + (f'<p>{e(detail)}</p>' if detail else "") + content + '</section>')


def data_notes(*paragraphs):
    notes = [str(item).strip() for item in paragraphs if str(item).strip()]
    if not notes:
        return ""
    return ('<details class="data-notes"><summary>Notes</summary>'
            + "".join("<p>" + e(note) + "</p>" for note in notes) + "</details>")


def status_pill(differences):
    if differences is None:
        return '<span class="tag neutral">No reference</span>'
    if not differences:
        return '<span class="tag good">Identical</span>'
    return '<span class="tag warn">Differs</span>'


class FormValidationError(ValueError):
    """A safe, already escaped form response with the user's editable input."""

    def __init__(self, body):
        super().__init__("Invalid form")
        self.body = body


def snapshot_task_params(route, query=None):
    """Keep the catalog task, never snapshot-bound selections or export parameters."""
    from .workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
    catalog = tuple(entry for _, entries in NAVIGATION for entry in entries) + WORKBENCHES + QUICK_WORKBENCHES
    query = query or {}
    return next((params for target, _, _, _, _, params in catalog
                 if params and (target == route or (target == "find" and route == "report"))
                 and all(query.get(key) == value for key, value in params.items())), {})


def snapshot_picker(root, route, files, selected, *, query=None):
    task = dict(snapshot_task_params(route, query))
    if route in ("remediation","standards"):
        selected_task=(query or {}).get("task")
        if selected_task in (("plan","opportunity") if route=="remediation" else ("assess","saved")):
            task["task"]=selected_task
        elif route=="remediation" and any((query or {}).get(k) for k in ("previous","candidate")):
            task["task"]="opportunity"
        elif route=="standards" and (query or {}).get("standard"):
            task["task"]="saved"
    if route == "assessment" and task.get("mode") == "projects":
        project_task = (query or {}).get("project_task")
        if project_task in ("create", "import"):
            task["project_task"] = project_task
    elif route == "assessment" and task.get("mode") == "audit-collections":
        selector = query or {}
        if selector.get("collection_task") == "edit" and not any(
            selector.get(key) for key in ("collection_id", "combine", "rebind")
        ):
            task["collection_task"] = "edit"
    context = "".join(f'<input type="hidden" name="{e(key)}" value="{e(value)}">'
                      for key, value in task.items())
    options = "".join(f'<option value="{e(p.name)}"{" selected" if p.name == selected else ""}>'
                      f'{e(p.name.removeprefix("config-audit-").removesuffix(".json"))}</option>' for p in files)
    open_snapshot = '<button type="submit" class="quiet snapshot-open" aria-label="Open snapshot">Open</button>'
    return (f'<form class="snapshot-picker" method="get" action="{e(root + route)}">'
            + context + f'<label><span class="snapshot-label">Snapshot</span><select name="snapshot">{options}</select></label>'
            + (open_snapshot if len(files) > 1 else f'<noscript>{open_snapshot}</noscript>') + '</form>')


# Inline, monochrome SVGs keep the local workspace independent of external assets.
ICONS = {
    "overview": '<rect x="3" y="3" width="7" height="7" rx="1.3"/><rect x="14" y="3" width="7" height="7" rx="1.3"/><rect x="3" y="14" width="7" height="7" rx="1.3"/><rect x="14" y="14" width="7" height="7" rx="1.3"/>',
    "overrides": '<path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="3" fill="currentColor" stroke="none"/><circle cx="15" cy="17" r="3" fill="currentColor" stroke="none"/>',
    "advisor": '<path d="M12 3 3 8l9 5 9-5-9-5ZM3 12l9 5 9-5M3 16l9 5 9-5"/>',
    "advanced": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3m6 0h4"/>',
    "report": '<path d="M6 3h9l4 4v14H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM14 3v5h5M8 12h7m-7 4h7"/>',
    "scopes": '<rect x="8" y="3" width="8" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-4h12v4"/>',
    "library": '<rect x="3" y="4" width="5" height="16" rx="1"/><rect x="10" y="4" width="4" height="16" rx="1"/><path d="m17 5 4 14-4 1-3-14 3-1Z"/>',
    "compare": '<path d="M4 7h15m-4-4 4 4-4 4M20 17H5m4-4-4 4 4 4"/>',
    "coverage": '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    "wireless": '<path d="M2 8a16 16 0 0 1 20 0M5 12a11 11 0 0 1 14 0M8 16a6 6 0 0 1 8 0"/><circle cx="12" cy="20" r="1"/>',
    "routing": '<path d="M3 7h18m-4-4 4 4-4 4M21 17H3m4-4-4 4 4 4"/>',
    "sources": '<path d="M12 3v18m-5-5 5 5 5-5M5 7h14"/>',
    "impact": '<circle cx="5" cy="12" r="2"/><circle cx="19" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="m7 11 10-5M7 13l10 5"/>',
    "assignments": '<rect x="3" y="4" width="7" height="7" rx="1"/><rect x="14" y="13" width="7" height="7" rx="1"/><path d="M10 8h8v5m-3-3 3 3 3-3"/>',
    "remediation": '<path d="M4 12a8 8 0 1 1 2 5M4 12V5m0 7h7m-1 1 2 2 5-5"/>',
    "assessment": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="m8 9 2 2 5-5M8 16h8"/>',
    "standards": '<path d="M4 5h16v14H4zM8 5v5m4-5v3m4-3v5"/>',
    "drift": '<path d="M4 17 9 12l4 3 7-8m-5 0h5v5"/>',
    "trends": '<path d="M4 20V4m0 16h16M8 16l4-6 4 3 4-8"/>',
    "filters": '<path d="M4 5h16l-6 7v6l-4 2v-8Z"/>',
    "search": '<circle cx="10.8" cy="10.8" r="6.3"/><path d="m16 16 4 4"/>',
    "arrow": '<path d="M5 12h14m-5-5 5 5-5 5"/>',
    "chevron": '<path d="m9 18 6-6-6-6"/>',
    "bookmark": '<path d="M6 4h12v16l-6-4-6 4z"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "shield": '<path d="m12 3 8 3v6c0 4-3 7-8 9-5-2-8-5-8-9V6l8-3Z"/><path d="m9 12 2 2 4-4"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
    "moon": '<path d="M20.5 14.2A9 9 0 0 1 9.8 3.5 9 9 0 1 0 20.5 14.2Z"/>',
    "database": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "close": '<path d="m6 6 12 12M18 6 6 18"/>',
    "brand": '<path d="M8 7V5a1.5 1.5 0 0 1 1.5-1.5h5A1.5 1.5 0 0 1 16 5v2"/><rect x="3" y="7" width="18" height="13" rx="1.5"/><path d="M3 12.5h18M9 11v3m6-3v3"/>',
}


def icon(name):
    return ('<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            + ICONS.get(name, ICONS["chevron"]) + '</svg>')


# Decorative: the drawer name always sits beside its swatch.
JACKET = '<span class="jacket" aria-hidden="true"></span>'


def tool_target(root, snapshot, entry):
    route, _, _, _, _, params = entry
    query = {**({"snapshot": snapshot} if snapshot else {}), **params}
    return root + ("report" if route == "find" else route) + ("?" + urlencode(query) if query else "")


def tool_launcher(root, snapshot, *, inventory=False):
    from .workspace_catalog import WORKBENCHES, QUICK_WORKBENCHES, TOOL_GROUPS, TOOL_JACKETS
    entries = {entry[1]: entry for entry in (*WORKBENCHES, *QUICK_WORKBENCHES)
               if not inventory or entry[0] == "scopes"}
    groups = []
    for group, labels in TOOL_GROUPS:
        cards = []
        for label in labels:
            if label not in entries:
                continue
            entry = entries[label]
            _, _, _, description, aliases, _ = entry
            action_label = "Review " + label[0].lower() + label[1:] if inventory else label
            cards.append(f'<a class="tool-card" aria-label="{e(action_label)}" href="{e(tool_target(root,snapshot,entry))}" data-tool-search="{e(label+" "+description+" "+aliases)}">'
                         '<strong>' + e(label) + '</strong><small>' + e(description) + '</small></a>')
        if cards:
            groups.append(f'<details class="tool-category" data-jacket="{e(TOOL_JACKETS[group])}" data-tool-category open><summary>{JACKET}<strong>{e(group)}</strong>'
                          f'<span class="muted" data-tool-group-count>{len(cards)} tool{"" if len(cards) == 1 else "s"}</span></summary>'
                          '<div class="tool-grid">' + "".join(cards) + '</div></details>')
    heading = "Device and scope workbenches" if inventory else "Engineering toolbox"
    return ('<section class="tool-launcher" data-tool-launcher><div class="tool-launcher-head"><div><h2>' + heading
            + '</h2></div>'
            '<label class="searchbox"><span class="sr-only">Filter tools</span><span class="search-field">' + icon("search")
            + '<input type="search" data-tool-filter placeholder="Filter tools"></span></label></div>'
            '<p class="sr-only" data-tool-status role="status" aria-atomic="true"></p>'
            '<div class="tool-category-grid">' + "".join(groups) + '</div><p class="empty" data-tool-empty hidden>No matching tools.</p></section>')


def dashboard_tasks(root, snapshot):
    """Common task entry points above the fold, no new evidence queries."""
    from .workspace_catalog import NAVIGATION
    by_route = {entry[0]: entry for _, items in NAVIGATION for entry in items}
    routes = (("find", "Find an object"), ("overrides", "Review device overrides"),
              ("compare", "Compare settings"), ("advanced", "Engineering findings"))
    return '<nav class="dashboard-tasks" aria-label="Common engineering tasks">' + "".join(
        f'<a href="{e(tool_target(root,snapshot,by_route[route]))}">' + icon(by_route[route][2]) +
        f'<span>{e(label)}</span>' + icon("chevron") + '</a>' for route,label in routes) + '</nav>'


PRIMARY_NAV = (
    ("Overview", "", "overview"),
    ("Overrides", "overrides", "overrides"),
    ("Findings", "assessment", "assessment"),
    ("Consolidation", "advisor", "advisor"),
    ("Inventory", "scopes", "scopes"),
    ("Library", "library", "library"),
    ("Compare", "compare", "compare"),
    ("Coverage", "coverage", "coverage"),
)

WORKSPACE_TABS = {
    "Overview": (("Overview", "", {}), ("Find", "report", {"mode": "entities"})),
    "Findings": (("Assessment", "assessment", {}), ("Compliance", "standards", {}),
                 ("Drift", "drift", {}), ("Trends", "trends", {})),
    "Inventory": (("Devices", "scopes", {}), ("Switch security", "scopes", {"mode": "security"}),
                  ("Wireless", "scopes", {"mode": "wireless"}), ("Configuration", "report", {})),
    "Library": (("Profiles", "library", {}), ("Assignments", "assignments", {})),
    "Compare": (("Diff", "compare", {}), ("References", "advanced", {}), ("NAC", "nac", {}),
                ("Dependencies", "impact", {}), ("Sources", "sources", {})),
    "Coverage": (("Gaps", "coverage", {}), ("Saved filters", "filters", {})),
}


def navigation(root, snapshot=None):
    from .workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES, TOOL_GROUPS, TOOL_JACKETS
    links = ['<div class="nav-group" data-nav-group="Workspace"><button class="nav-group-toggle" type="button" aria-expanded="true" aria-label="Workspace">Workspace' + icon("chevron") + '</button><div class="nav-group-items">']
    for label, route, glyph in PRIMARY_NAV:
        href = root + route + (("?snapshot=" + snapshot) if snapshot else "")
        links.append(f'<a data-nav="{e(label)}" aria-label="{e(label)}" title="{e(label)}" href="{e(href)}">'
                     f'{icon(glyph)}<span class="nav-label">{e(label)}</span></a>')
    links.append('</div></div><p class="nav-section-label">Toolbox</p>')
    # Every drawer is reachable from every page. These links carry no data-nav,
    # so quick search still lists each tool once, from the template below.
    tools = {entry[1]: entry for entry in (*WORKBENCHES, *QUICK_WORKBENCHES)}
    drawers = {label: group for group, labels in TOOL_GROUPS for label in labels}
    for group, labels in TOOL_GROUPS:
        links.append(f'<div class="nav-group nav-drawer" data-nav-group="{e(group)}" data-jacket="{e(TOOL_JACKETS[group])}">'
                     f'<button class="nav-group-toggle" type="button" aria-expanded="true">{JACKET}{e(group)}{icon("chevron")}</button><div class="nav-group-items">'
                     + "".join(f'<a data-nav-tool href="{e(tool_target(root, snapshot, tools[label]))}">{e(label)}</a>' for label in labels)
                     + '</div></div>')
    links.append('<template id="workspace-tool-commands">')
    catalog = tuple(entry for _, items in NAVIGATION for entry in items) + WORKBENCHES + QUICK_WORKBENCHES
    for entry in catalog:
        _, label, glyph, description, aliases, _ = entry
        group = drawers.get(label, "Pages")
        jacket = f' data-jacket="{e(TOOL_JACKETS[group])}"' if group in TOOL_JACKETS else ""
        links.append(f'<a data-nav="{e(label)}" aria-label="{e(label)}" data-command-description="{e(description)}" data-command-search="{e(aliases)}" data-command-group="{e(group)}"{jacket} href="{e(tool_target(root,snapshot,entry))}">'
                     f'{icon(glyph)}<span class="nav-label">{e(label)}</span></a>')
    links.append('</template>')
    return "".join(links)


def workspace_tabs(active, nav):
    tabs = WORKSPACE_TABS.get(active)
    if not tabs:
        return ""
    snapshot = ""
    marker = "snapshot="
    if marker in nav:
        snapshot = nav.split(marker, 1)[1].split("&", 1)[0].split('"', 1)[0]
    root = "/"
    href_start = nav.find('href="')
    if href_start >= 0:
        href = nav[href_start + 6:].split('"', 1)[0]
        root = href.split("?", 1)[0]
        for _, route, _ in PRIMARY_NAV:
            if route and root.endswith(route):
                root = root[: -len(route)]
                break
        if not root.endswith("/"):
            root += "/"
    items = []
    for label, route, params in tabs:
        query = dict(params)
        if snapshot:
            query["snapshot"] = snapshot
        href = root + route + (("?" + urlencode(query)) if query else "")
        items.append(f'<a href="{e(href)}">{e(label)}</a>')
    return '<nav class="workspace-tabs" aria-label="' + e(active) + ' views">' + "".join(items) + "</nav>"


def page(title, content, nav="", extra_css="", *, context_title=None):
    active = TITLES.get(title, title)
    context = context_title or active
    breadcrumb = ('<span class="breadcrumb" id="workspace-parent">' + e(active) + '</span>'
                  if context != active else '<span class="breadcrumb">Workspace</span>')
    # The navigation is generated by navigation(), not supplied by the API.
    nav = nav.replace(f'data-nav="{e(active)}"', f'data-nav="{e(active)}" aria-current="page"', 1)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(context)} · Central Workspace</title><style>{extra_css}\n{CSS}</style></head>'
            '<body class="app-shell"><a class="skip-link" href="#main-content">Skip to content</a>'
            '<aside class="sidebar" id="workspace-sidebar"><div class="brand"><span class="brand-mark">' + icon("brand") + '</span>'
            '<div><strong>Central</strong><small>Configuration toolbox</small></div>'
            '<button class="nav-close icon-button" id="workspace-nav-close" type="button" aria-label="Close navigation">' + icon("close") + '</button></div>'
            f'<nav aria-label="Main navigation">{nav}</nav>'
            '<div class="nav-footer"><details class="readonly-badge"><summary>' + icon("shield") + '<span><strong>Read-only</strong><small>Private local data</small></span></summary><p>' + e(READ_ONLY_NOTE) + '</p></details></div></aside>'
            '<button id="workspace-nav-scrim" class="nav-scrim" type="button" tabindex="-1" aria-hidden="true" aria-label="Close navigation overlay" hidden></button>'
            '<div class="app-body"><header class="topbar"><div class="topbar-left">'
            '<button id="workspace-menu" class="icon-button" type="button" aria-label="Toggle navigation" aria-controls="workspace-sidebar" aria-expanded="false">' + icon("menu") + '</button>'
            + breadcrumb + icon("chevron") + f'<strong id="workspace-context" title="{e(context)}">{e(context)}</strong></div>'
            '<div class="topbar-actions">'
            '<button id="workspace-command" class="command-trigger" type="button" aria-label="Find a tool or setting" aria-haspopup="dialog">' + icon("search") + '<span>Find a tool or setting</span><kbd>Ctrl K</kbd></button>'
            '<div id="snapshot-slot"></div>'
            '<button id="workspace-theme" class="icon-button" type="button" aria-label="Switch color theme" aria-pressed="false">' + '<span class="theme-moon">' + icon("moon") + '</span><span class="theme-sun">' + icon("sun") + '</span></button></div></header>'
            f'<main id="main-content" tabindex="-1">{workspace_tabs(active, nav)}{content}</main></div>'
            '<dialog class="inspector" id="workspace-inspector" aria-labelledby="workspace-inspector-title"><div class="inspector-head">'
            '<div><small>Configuration review</small><h2 id="workspace-inspector-title"></h2></div>'
            '<div class="inspector-actions"><button type="button" class="quiet" id="workspace-inspector-back" hidden>Back</button>'
            '<button type="button" class="icon-button" id="workspace-close" autofocus aria-label="Close inspector">' + icon("close") + '</button></div></div>'
            '<div id="workspace-inspector-body"></div></dialog>'
            '<dialog id="workspace-palette" class="command-palette" aria-label="Find a tool or setting"><div class="command-input">' + icon("search")
            + '<input id="command-query" type="search" placeholder="Find a tool or search captured configuration..." maxlength="200" aria-label="Find a workspace page"><kbd>Esc</kbd></div>'
            '<div id="command-results" class="command-results"></div><p id="command-empty" class="empty" hidden>No matching tools.</p>'
            '<p id="command-selection-status" class="sr-only" role="status" aria-live="polite" aria-atomic="true"></p>'
            '<div class="command-footer">Navigate <kbd>↑</kbd> <kbd>↓</kbd><span>Open <kbd>Enter</kbd></span></div></dialog>'
            f'<script>{SCRIPT}</script></body></html>')




_UI_DIR = Path(__file__).resolve().parent
CSS = (_UI_DIR / "workspace.css").read_text(encoding="utf-8")

# Search and export record data, not inert markup or fallback link URLs.
RECORD_TEXT_JS = r"""
function recordText(element){
 if(!element.querySelector('noscript,script,style,template'))return element.textContent;
 const walker=document.createTreeWalker(element,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT,{
  acceptNode(node){
   if(node.nodeType===Node.TEXT_NODE)return NodeFilter.FILTER_ACCEPT;
   return node.matches('noscript,script,style,template')?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_SKIP;
  }
 });
 let text='';
 while(walker.nextNode())text+=walker.currentNode.nodeValue;
 return text;
}
"""


SCRIPT = "(()=>{\n'use strict';\n" + RECORD_TEXT_JS + (_UI_DIR / "workspace.js").read_text(encoding="utf-8")
