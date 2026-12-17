"""Shared, self-contained UI for the local Central workspace.

All captured data is escaped. No third-party assets or network calls.\nOnly UI preferences are stored in browser session storage.
"""
import re
import json
from html import escape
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
          "Engineering review": "Engineering", "Module coverage": "Coverage",
          "Library": "Library", "Scopes": "Inventory", "Compare devices": "Compare",
          "Configuration explorer": "Configuration", "Profile evidence": "Coverage",
          "Compare": "Compare", "Switch security evidence": "Inventory", "Device groups": "Inventory",
          "Bulk assignment planning": "Library assignments"}


def module_label(value):
    return MODULES.get(value, str(value).replace("-", " ").capitalize())


def persona_label(value):
    return PERSONAS.get(value, str(value).replace("_", " ").capitalize())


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
        explanation="The collection count is unverified. Absence is not established."
    else:
        title=f"{noun.capitalize()} unavailable"
        explanation="Collection evidence: "+pretty(status)+". Absence is not established."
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


def table(headers, rows, *, search=False, label="Search", style="", default_hidden=(), local_search=True, export_csv=True, view_options=True, force_search=False, toolbar_prefix="", sticky_action=True, mobile_records=None, toolbar_actions="", before_rows="", show_loaded_count=True, mobile_sort=False, initially_paged=False, order_visible_page=False):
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
        search_control = (f'<div class="searchbox table-search"><label><span class="sr-only">{e(label)}</span>'
                    + icon("search") + '<input type="search" data-table-search placeholder="Search records"></label>'
                    '<button type="button" class="table-search-clear" data-clear-table-search aria-label="Clear table search" title="Clear table search" hidden>' + icon("close") + '</button></div>') if show_search else ""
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
    empty = ('<p data-table-empty class="empty-grid-message">No records in this view.</p>' if no_records else
             '<p data-table-empty class="empty" hidden>No matching records.</p>' if search else "")
    narrow = not style and len(headers) <= 3
    select_column = bool(headers and headers[0].casefold() == "select")
    if mobile_records is None:
        mobile_records = search and style in ("", "override-table") and len(headers) >= 4 and headers[-1].lower() in ("", "action", "actions", "review", "evidence")
    return ('<div class="data-grid"' + (' data-record-worklist' if mobile_records else '') + (' data-paginated' if search else '') + (' data-batch-grid' if search and not local_search else '') + (' data-narrow-grid' if narrow else '')
            + (' data-mobile-sort' if mobile_sort else '') + (' data-initially-paginated' if initially_paged else '')
            + (' data-order-visible-page' if order_visible_page else '')
            + (' data-empty-grid' if no_records else '') + (' data-selection-grid' if select_column else '')
            + (f' data-default-hidden="{e(",".join(hidden_columns))}"' if hidden_columns else '') + '>' + controls + before_rows
            + f'<div class="table-scroll"><table{table_class}><thead><tr>{header}</tr></thead><tbody>'
            + "".join(rows) + '</tbody></table></div>' + empty + pager + '</div>')


def choice_list(groups, *, label, attribute, placeholder="Find a choice", field=None):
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
            form_value = f' name="{e(field)}" value="{e(value)}"' if field else ""
            content += (f'<label class="choice-row" data-choice-row><input type="checkbox" {attribute}="{e(value)}" '
                        f'aria-label="{e(accessible)}"{form_value}{" checked" if checked else ""}>'
                        f'<span class="choice-name">{e(title)}</span>'
                        + (f'<small>{e(detail)}</small>' if detail else "") + '</label>')
        content += '</div>'
    return content + ('</div><p class="choice-empty muted" data-choice-empty hidden>No matching choices.</p>' if count else '<p class="muted">No choices available.</p></div>') + '</div>'


def tr(*cells, attrs=""):
    return f"<tr{attrs}>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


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


def intro(title, subtitle="", action=""):
    return (f'<div class="page-intro"><div><h1>{e(title)}</h1>'
            + (f'<p class="muted">{e(subtitle)}</p>' if subtitle else "")
            + '</div>' + action + '</div>')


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
    context = "".join(f'<input type="hidden" name="{e(key)}" value="{e(value)}">'
                      for key, value in task.items())
    options = "".join(f'<option value="{e(p.name)}"{" selected" if p.name == selected else ""}>'
                      f'{e(p.name.removeprefix("config-audit-").removesuffix(".json"))}</option>' for p in files)
    target = ' id="saved-snapshots"' if route == "" else ""
    return (f'<form class="snapshot-picker" method="get" action="{e(root + route)}">'
            + context + f'<label><span class="snapshot-label">Snapshot</span><select name="snapshot"{target}>{options}</select></label>'
            '<noscript><button type="submit" class="quiet">Open</button></noscript></form>')


# Inline, monochrome SVGs keep the local workspace independent of external assets.
ICONS = {
    "cloud": '<path d="M7 18H6a4 4 0 0 1-.7-8A6.5 6.5 0 0 1 18 9a4.5 4.5 0 0 1 0 9h-1"/><path d="M12 11v9m-3-3 3 3 3-3"/>',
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
    "brand": '<path d="M9 5h6M5 9v6m4 4h6m4-4V9M8 16l8-8"/><circle cx="5" cy="5" r="3"/><circle cx="19" cy="5" r="3"/><circle cx="5" cy="19" r="3"/><circle cx="19" cy="19" r="3"/>',
}


def icon(name):
    return ('<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            + ICONS.get(name, ICONS["chevron"]) + '</svg>')


def tool_target(root, snapshot, entry):
    route, _, _, _, _, params = entry
    query = {**({"snapshot": snapshot} if snapshot else {}), **params}
    return root + ("report" if route == "find" else route) + ("?" + urlencode(query) if query else "")


def tool_launcher(root, snapshot, *, inventory=False):
    from .workspace_catalog import WORKBENCHES, QUICK_WORKBENCHES, TOOL_GROUPS
    entries = {entry[1]: entry for entry in (*WORKBENCHES, *QUICK_WORKBENCHES)
               if not inventory or entry[0] == "scopes"}
    groups = []
    for group, labels in TOOL_GROUPS:
        cards = []
        for label in labels:
            if label not in entries:
                continue
            entry = entries[label]
            _, _, glyph, description, aliases, _ = entry
            action_label = "Review " + label[0].lower() + label[1:] if inventory else label
            cards.append(f'<a class="tool-card" aria-label="{e(action_label)}" href="{e(tool_target(root,snapshot,entry))}" data-tool-search="{e(label+" "+description+" "+aliases)}">'
                         '<span class="tool-glyph">' + icon(glyph) + '</span><span class="tool-description"><strong>' + e(label)
                         + '</strong><small>' + e(description) + '</small></span>' + icon("chevron") + '</a>')
        if cards:
            groups.append(f'<details class="tool-category" data-tool-category{" open" if inventory else ""}><summary><strong>{e(group)}</strong>'
                          f'<span class="muted" data-tool-group-count>{len(cards)} tools</span></summary>'
                          '<div class="tool-grid">' + "".join(cards) + '</div></details>')
    heading = "Device and scope workbenches" if inventory else "Engineering toolbox"
    return ('<section class="tool-launcher" data-tool-launcher><div class="tool-launcher-head"><div><h2>' + heading
            + '</h2></div>'
            '<label class="searchbox"><span class="sr-only">Filter tools</span>' + icon("search")
            + '<input type="search" data-tool-filter placeholder="Filter tools"></label></div>'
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


def navigation(root, snapshot=None, *, source_only=False):
    from .workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
    links = []
    for group, items in NAVIGATION:
        if source_only:
            items = tuple(entry for entry in items if entry[0] in ("", "local-network"))
            if not items:
                continue
        links.append(f'<div class="nav-group" data-nav-group="{e(group)}"><button class="nav-group-toggle" type="button" aria-expanded="true" aria-label="{e(group)}">'
                     + e(group) + icon("chevron") + '</button><div class="nav-group-items">')
        for entry in items:
            _, label, glyph, description, aliases, _ = entry
            links.append(f'<a data-nav="{e(label)}" data-command-description="{e(description)}" data-command-search="{e(aliases)}" data-command-group="{e(group)}" aria-label="{e(label)}" title="{e(label)}" href="{e(tool_target(root,snapshot,entry))}">'
                         f'{icon(glyph)}<span class="nav-label">{e(label)}</span></a>')
        links.append('</div></div>')
    if source_only:
        return "".join(links)
    links.append('<template id="workspace-tool-commands">')
    for entry in (*WORKBENCHES, *QUICK_WORKBENCHES):
        _, label, glyph, description, aliases, _ = entry
        links.append(f'<a data-nav="{e(label)}" data-command-description="{e(description)}" data-command-search="{e(aliases)}" data-command-group="Workbenches" href="{e(tool_target(root,snapshot,entry))}">'
                     f'{icon(glyph)}<span class="nav-label">{e(label)}</span></a>')
    links.append('</template>')
    return "".join(links)


def page(title, content, nav="", extra_css="", *, context_title=None):
    active = TITLES.get(title, title)
    context = context_title or active
    breadcrumb = ('<span class="breadcrumb" id="workspace-parent">' + e(active) + '</span>'
                  if context != active else '<span class="breadcrumb">Workspace</span>')
    # The navigation is generated by navigation(), not supplied by the API.
    nav = nav.replace(f'data-nav="{e(active)}"', f'data-nav="{e(active)}" aria-current="page"')
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(context)} · Central Workspace</title><style>{extra_css}\n{CSS}</style></head>'
            '<body class="app-shell"><a class="skip-link" href="#main-content">Skip to content</a>'
            '<aside class="sidebar" id="workspace-sidebar"><div class="brand"><span class="brand-mark">' + icon("brand") + '</span>'
            '<div><strong>Central<span class="brand-accent">.</span></strong><small>Network audits</small></div>'
            '<button class="nav-close icon-button" id="workspace-nav-close" type="button" aria-label="Close navigation">' + icon("close") + '</button></div>'
            f'<nav aria-label="Main navigation">{nav}</nav>'
            '<div class="nav-footer">' + icon("shield") + '<div><strong>Read-only workspace</strong><small>Private local data</small></div></div></aside>'
            '<button id="workspace-nav-scrim" class="nav-scrim" type="button" tabindex="-1" aria-hidden="true" aria-label="Close navigation overlay" hidden></button>'
            '<div class="app-body"><header class="topbar"><div class="topbar-left">'
            '<button id="workspace-menu" class="icon-button" type="button" aria-label="Toggle navigation" aria-controls="workspace-sidebar" aria-expanded="false">' + icon("menu") + '</button>'
            + breadcrumb + icon("chevron") + f'<strong id="workspace-context" title="{e(context)}">{e(context)}</strong></div>'
            '<div class="topbar-actions"><div id="snapshot-slot"></div>'
            '<button id="workspace-command" class="command-trigger" type="button" aria-label="Quick navigation" aria-haspopup="dialog">' + icon("search") + '<span>Quick navigation</span><kbd>Ctrl K</kbd></button>'
            '<button id="workspace-theme" class="icon-button" type="button" aria-label="Switch color theme" aria-pressed="false">' + '<span class="theme-moon">' + icon("moon") + '</span><span class="theme-sun">' + icon("sun") + '</span></button></div></header>'
            f'<main id="main-content" tabindex="-1">{content}</main></div>'
            '<dialog class="inspector" id="workspace-inspector" aria-labelledby="workspace-inspector-title"><div class="inspector-head">'
            '<div><small>Configuration review</small><h2 id="workspace-inspector-title"></h2></div>'
            '<div class="inspector-actions"><button type="button" class="quiet" id="workspace-inspector-back" hidden>Back</button>'
            '<button type="button" class="icon-button" id="workspace-close" autofocus aria-label="Close inspector">' + icon("close") + '</button></div></div>'
            '<div id="workspace-inspector-body"></div></dialog>'
            '<dialog id="workspace-palette" class="command-palette" aria-label="Quick navigation"><div class="command-input">' + icon("search")
            + '<input id="command-query" type="search" placeholder="Find a tool or search captured configuration..." maxlength="200" aria-label="Find a workspace page"><kbd>Esc</kbd></div>'
            '<div id="command-results" class="command-results"></div><p id="command-empty" class="empty" hidden>No matching tools.</p>'
            '<p id="command-selection-status" class="sr-only" role="status" aria-live="polite" aria-atomic="true"></p>'
            '<div class="command-footer">Navigate <kbd>↑</kbd> <kbd>↓</kbd><span>Open <kbd>Enter</kbd></span></div></dialog>'
            f'<script>{SCRIPT}</script></body></html>')



CSS = """
:root {
  font: 14px/1.5 "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
  color-scheme: light;
  --font-mono: ui-monospace, "Cascadia Mono", Consolas, Menlo, "DejaVu Sans Mono", "Liberation Mono", monospace;
  --bg: #f4f7fa; --surface: #fff; --text: #142a3a; --muted: #536779;
  --line: #dce5ec; --control-line: #78899a; --accent: #006963; --primary: #007167; --primary-hover: #005950;
  --soft: #e8f6f3; --green: #176c50; --green-bg: #e7f5ee;
  --warn: #875112; --warn-bg: #fdf3df; --nav: #102331; --nav-text: #c4d5e0;
  --nav-muted: #91aaba; --nav-active: #1d4050; --nav-line: #314958;
  --radius: 12px; --shadow: 0 1px 2px #14262209;
  --shadow-overlay: 0 20px 72px #0f293c36; --shadow-popover: 0 6px 24px #0f293c26;
  /* Shared spacing: related controls, content, and independent tasks. */
  --space-control: 8px; --space-content: 16px; --space-section: 20px; --space-panel: 20px;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme=light]) {
    color-scheme: dark; --bg: #0c1924; --surface: #142734; --text: #ecf5f9;
    --muted: #a8bfce; --line: #304956; --control-line: #748e9e; --accent: #75e2cd; --primary: #007167;
    --primary-hover: #005950; --soft: #153c42; --green: #8be0b3;
    --green-bg: #203d30; --warn: #efc47d; --warn-bg: #403522; --shadow: none;
    --shadow-overlay: 0 20px 76px #030e1bd9; --shadow-popover: 0 8px 26px #030e1b8c;
  }
}
:root[data-theme=dark] {
  color-scheme: dark; --bg: #0c1924; --surface: #142734; --text: #ecf5f9;
  --muted: #a8bfce; --line: #304956; --control-line: #748e9e; --accent: #75e2cd; --primary: #007167;
  --primary-hover: #005950; --soft: #153c42; --green: #8be0b3;
  --green-bg: #203d30; --warn: #efc47d; --warn-bg: #403522; --shadow: none;
  --shadow-overlay: 0 20px 76px #030e1bd9; --shadow-popover: 0 8px 26px #030e1b8c;
}
* { box-sizing: border-box; }
body.app-shell { margin: 0; background: var(--bg); color: var(--text);
  display: grid; grid-template-columns: 236px minmax(0,1fr); min-height: 100vh; }
.ui-icon { width: 18px; height: 18px; flex: none; vertical-align: middle; }
.app-shell .sidebar { position: sticky; top: 0; height: 100vh; height: 100dvh;
  background: var(--nav); color: var(--nav-text); padding: 20px 14px 16px;
  display: flex; flex-direction: column; overflow: hidden; }
.sidebar > nav{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;scrollbar-width:thin;scrollbar-color:#385665 transparent;padding-right:2px}
.brand { flex:none; display: flex; gap: 11px; align-items: center; padding: 0 8px 16px; color: #f0f8f4; }
.brand strong { font-size: 21px; line-height: 1.1; display: block; letter-spacing: -.8px; font-weight: 750; }
.brand-accent { color: #7de0bb; }
.brand small { font-size: 11px; color: var(--nav-muted); display: block; margin-top: 4px; white-space: nowrap; }
.brand-mark { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 11px;
  background: #194556; color: #8df9da; flex: none; }
.brand-mark .ui-icon { width: 25px; height: 25px; }
.nav-close { display: none !important; }
.theme-sun { display: none; } #workspace-theme[data-mode=dark] .theme-sun { display: inline-flex; }
#workspace-theme[data-mode=dark] .theme-moon { display: none; }
.nav-group { margin: 0 0 12px; }
.nav-group+.nav-group { border-top: 1px solid var(--nav-line); padding-top: 10px; }
.nav-group-toggle { display:flex; width:100%; justify-content:space-between; align-items:center; font-size:11px; letter-spacing:.065em; text-transform:uppercase; color:var(--nav-muted); background:transparent; border:0; min-height:30px; padding:4px 10px; margin:0; }
.nav-group-toggle:hover { background:var(--nav-active); color:var(--nav-text); }
.nav-group-toggle .ui-icon { width:13px; height:13px; transform:rotate(90deg); }
.nav-group-toggle[aria-expanded=false] .ui-icon { transform:none; }
.nav-group.collapsed .nav-group-items { display:none; }
.compact-nav .nav-group-toggle { display:none; }
.compact-nav .nav-group.collapsed .nav-group-items { display:block; }
@media(max-width:820px) { .mobile-nav .nav-group-toggle { display:flex; } .mobile-nav .nav-group.collapsed .nav-group-items { display:none; } }
.nav-group > span { display: block; font-size: 10px; font-weight: 650; letter-spacing: .1em;
  text-transform: uppercase; padding: 0 12px 7px; color: var(--nav-muted); }
.sidebar nav a { position: relative; display: flex; gap: 11px; align-items: center; color: var(--nav-text);
  padding: 8px 10px; border-radius: 7px; text-decoration: none; margin: 2px 0; font-weight: 500; font-size:13px; }
.sidebar nav a:hover { background: var(--nav-active); color: #eefbf5; }
.sidebar nav a[aria-current=page] { background: var(--nav-active); color: #dcfaed; font-weight: 650; }
.sidebar nav a[aria-current=page]::before { content: ""; position: absolute; left: 0; width: 3px;
  height: 20px; border-radius: 2px; background: #76eed4; }
.nav-footer { flex:none; margin-top: 6px; padding: 12px 8px 0; display: flex; align-items: center; gap: 10px;
  border-top: 1px solid var(--nav-line); font-size: 11px; color: var(--nav-text); }
.nav-footer .ui-icon { color: #8bdbb6; width: 20px; height: 20px; }
.nav-footer small { display: block; color: var(--nav-muted); font-size: 10px; }
.lock-dot { display: inline-block; background: var(--green); width: 7px; height: 7px; border-radius: 50%; margin-right: 6px; }
.app-body { min-width: 0; }
.app-shell .topbar { position: sticky; top: 0; z-index: 4; background: var(--surface);
  border-bottom: 1px solid var(--line); color: var(--text); padding: 11px 26px; min-height: 65px;
  display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.topbar-left,.topbar-actions { display: flex; align-items: center; gap: 12px; min-width: 0; }
.topbar-left .ui-icon { width: 15px; height: 15px; color: var(--muted); }
.topbar-left strong { font-size: 13px; white-space: nowrap; min-width:0; overflow:hidden; text-overflow:ellipsis; }
.topbar-left .breadcrumb { overflow:hidden; text-overflow:ellipsis; max-width:145px; }
.topbar-left a.breadcrumb { text-decoration:none; color:var(--accent); }
.topbar-left a.breadcrumb:hover { text-decoration:underline; }
.breadcrumb { font-size: 12px; color: var(--muted); white-space: nowrap; }
.topbar-actions { justify-content: flex-end; flex: 0 0 auto; }
#snapshot-slot:empty { display: none; }
#snapshot-slot { min-width: 0; }
.snapshot-picker { margin: 0; }
.snapshot-picker label { display: flex; align-items: center; gap: 9px; font-size: 11px; white-space: nowrap; }
.snapshot-picker select { max-width: 210px; min-width: 0; font-weight: 600; font-size: 12px; text-overflow: ellipsis; }
.command-trigger { gap: 8px; color: var(--muted); background: var(--bg); }
.command-trigger .ui-icon { width: 15px; height: 15px; }
kbd { font: 12px/1.4 var(--font-mono); border: 1px solid var(--line);
  border-radius: 4px; padding: 2px 4px; color: var(--muted); background: var(--surface); }
.icon-button { width: 36px; height: 36px; padding: 8px; background: transparent; }
.topbar :is(.icon-button,.command-trigger) { flex-shrink: 0; }
.icon-button .ui-icon { width: 18px; height: 18px; }
.compact-nav body.app-shell { grid-template-columns: 66px minmax(0,1fr); }
.compact-nav .sidebar { padding-left: 9px; padding-right: 9px; }
.compact-nav .brand { padding: 0 6px 31px; }
.compact-nav .brand > div,.compact-nav .nav-label,.compact-nav .nav-group > span,.compact-nav .nav-footer > div { display: none; }
.compact-nav .sidebar nav a { justify-content: center; padding: 12px 0; }
.compact-nav .nav-footer { justify-content: center; padding: 14px 0 0; }
.app-shell main { max-width: 1720px; margin: 0 auto; padding: 24px 28px 36px; min-width: 0; }
.page-intro { display: flex; align-items: center; justify-content: space-between; gap: var(--space-content); flex-wrap: wrap; margin-bottom: var(--space-section); }
h1 { font-size: clamp(24px,2vw,29px); font-weight: 700; letter-spacing: -.7px; line-height: 1.16; margin: 0 0 7px; }
h2 { font-size: 18px; letter-spacing: -.4px; font-weight: 670; line-height: 1.35; margin: 0 0 12px; }
h3 { font-size: 14px; font-weight: 680; margin: 0 0 8px; }
h4 { font-size: 13px; margin: 0 0 6px; }
p { margin: 0 0 12px; }
.muted,small { color: var(--muted); } small { font-size: 12px; }
.row-context { display:block; font-size:12px; color:var(--text); line-height:1.35; }
.muted { font-size: 13px; } .page-intro p { margin: 0; font-size: 14px; max-width: 760px; }
.page-intro h1:only-child { margin-bottom:0; }
.verification-tabs{display:flex;flex-wrap:wrap;gap:4px 16px;border-bottom:1px solid var(--line);margin:0 0 16px}
.verification-tabs a{padding:8px 2px;color:var(--muted);text-decoration:none;border-bottom:2px solid transparent;font-size:13px;font-weight:600}
.verification-tabs a[aria-current=page]{color:var(--accent);border-bottom-color:var(--accent)}
.baseline-choice{margin-bottom:14px}
.baseline-choice[open] > summary{margin-bottom:8px}
.task-heading{display:flex;align-items:center;gap:8px;min-width:0}
.task-heading h1{min-width:0;overflow-wrap:anywhere}
.task-back{display:inline-flex;align-items:center;justify-content:center;flex:none;width:32px;height:32px;color:var(--muted);border-radius:6px;text-decoration:none}
.task-back:hover,.task-back:focus-visible{background:var(--soft);color:var(--accent)}
.task-back svg{width:18px;height:18px}
.task-back[data-parent-back]{display:none}
.saved-view-menu{position:relative;margin:0;padding:0;flex:none;border:0;background:transparent}
.saved-view-menu > summary{list-style:none;display:flex;align-items:center;gap:6px;font-size:12px;font-weight:600;cursor:pointer;padding:7px 9px;border-radius:6px;color:var(--muted)}
.saved-view-menu > summary::-webkit-details-marker{display:none}
.saved-view-menu[open] > summary,.saved-view-menu > summary:hover{background:var(--soft);color:var(--accent)}
.saved-view-menu > summary .ui-icon{width:16px;height:16px}
.saved-view-panel{position:absolute;right:0;top:calc(100% + 6px);z-index:8;width:min(280px,calc(100vw - 32px));padding:12px;background:var(--surface);border:1px solid var(--line);border-radius:8px;box-shadow:var(--shadow-popover);display:grid;gap:10px}
.saved-view-list{display:grid;gap:2px;max-height:220px;overflow:auto}
.saved-view-list a{display:block;padding:7px 8px;overflow-wrap:anywhere;text-decoration:none;border-radius:5px}
.saved-view-list a[aria-current=true],.saved-view-list a:hover{background:var(--soft);color:var(--accent)}
.saved-view-form{display:grid;gap:8px;margin:0}
.saved-view-form label{display:grid;gap:5px;min-width:0}
.saved-view-form input{width:100%;min-width:0}
.saved-view-manage{font-size:12px;color:var(--muted)}
@media(max-width:1100px){.task-back[data-parent-back]{display:inline-flex}}
@media(max-width:820px){
 .page-intro:has(.saved-view-menu){flex-wrap:nowrap;gap:8px}
 .page-intro:has(.saved-view-menu)>div:first-child{min-width:0}
 .saved-view-menu > summary{padding:7px 5px}
 .saved-view-panel{position:fixed;top:auto;right:16px;max-width:calc(100vw - 32px)}
}
/* Let the page scroll to keyboard focus instead of clipping the floating
   Saved Views form against the bottom of a short viewport. */
@media(max-height:560px){
 .page-intro:has(.saved-view-menu[open]){flex-wrap:wrap}
 .page-intro .saved-view-menu[open]{flex:1 1 100%;min-width:0}
 .saved-view-menu[open] > summary{width:fit-content;margin-inline-start:auto}
 .saved-view-menu[open] > .saved-view-panel{position:static;width:min(280px,100%);max-width:100%;margin:6px 0 0 auto}
}

.app-shell section { background: var(--surface); border: 1px solid var(--line);
  border-radius: var(--radius); box-shadow: none; padding: var(--space-panel); margin: 0 0 var(--space-content); min-width: 0; }
.section-head { display: flex; align-items: center; justify-content: space-between;
  gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.section-head h2 { margin: 0; }
a { color: var(--accent); text-decoration: none; } a:hover { text-decoration: underline; }
button,input,select,textarea { font: inherit; color: var(--text); }
button,.button { display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  padding: 8px 13px; min-height: 36px; border: 1px solid var(--line); border-radius: 7px;
  background: var(--surface); cursor: pointer; text-decoration: none; color: var(--text);
  font-weight: 600; font-size: 12px; white-space: nowrap;  }
:is(button,.button,.metric-link,.dashboard-tasks a,.sidebar nav a) {
  transition: border-color 140ms ease; }
button:hover,.button:hover { background: var(--soft); border-color: var(--accent); text-decoration: none; }
button.primary,.button.primary,button[type=submit]:not(.quiet) { background: var(--primary); color: #fff; border-color: var(--primary); }
button.primary:hover,.button.primary:hover,button[type=submit]:not(.quiet):hover { background: var(--primary-hover); }
button.quiet { background: transparent; }
.inspect-trigger { color: var(--accent); border-color: transparent; padding: 5px 7px; min-height: 32px; }
.inspect-trigger .ui-icon { width: 13px; height: 13px; }
.inspect-trigger:hover { background: var(--soft); border-color: transparent; }
.reset-link { border: 0; background: transparent; color: var(--muted); }
button:disabled { opacity: .45; cursor: default; }
button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible,summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.sidebar :is(a,button,summary):focus-visible{outline-color:#8bdbb6}
main p a:not(.button){text-decoration:underline;text-underline-offset:2px}
input:not([type=checkbox]):not([type=radio]),select,textarea { border: 1px solid var(--control-line); border-radius: 7px;
  background: var(--surface); padding: 8px 10px; min-height: 36px; max-width: 100%; }
textarea { resize:vertical; min-width:0; }
input::placeholder,textarea::placeholder { color:var(--muted); opacity:1; }
input[type=checkbox] { accent-color: var(--primary); width: 16px; height: 16px; vertical-align: middle; margin: 0; }
label { display: grid; gap: 5px; color: var(--muted); font-weight: 600; font-size: 11px; }
form,.toolbar,.table-toolbar,.snapshot-picker { display: flex; flex-wrap: wrap; align-items: end; gap: 10px; }
.worklist { padding: 20px; }
.worklist-controls { padding: 0 0 12px; border-bottom: 1px solid var(--line); margin-bottom: 12px; }
.secondary-review-filters{flex:1 1 100%;min-width:0;margin:0;padding:0}
.secondary-review-filters[open] > summary{margin-bottom:8px}
.secondary-review-filters > .filter-bar{gap:8px 12px}
.compact-review-summary{margin:0 0 12px;font-size:13px;line-height:1.55;overflow-wrap:anywhere}
.compact-review-summary strong{font-variant-numeric:tabular-nums}
.audit-criteria code,.audit-criteria pre{white-space:pre-wrap;overflow-wrap:anywhere;word-break:normal}
.worklist-summary { display: flex; align-items: baseline; justify-content: space-between; gap: 14px; flex-wrap: wrap; margin-bottom: 16px; }
.worklist-summary h2,.worklist-summary .result-summary { margin: 0; }
.worklist .filter-bar label { flex-basis: 175px; }
.override-table th:first-child { width: 12%; }
.override-table th:nth-child(2) { width: 15%; }
.override-table th:nth-child(3) { width: 11%; }
.override-table th:nth-child(4) { width: 18%; }
.override-table th:nth-child(5) { width: 17%; }
.override-table th:nth-child(6) { width: 17%; }
.override-table td:last-child { text-align: right; }
.override-table td small { line-height: 1.4; }
.setting-table th:first-child { width: 28%; }
.setting-table td { vertical-align: top; }
.typed-diff .diff-type { font-weight:600; color:var(--muted); margin:0 0 4px; }
.typed-diff .diff-path { overflow-wrap:anywhere; }
.diff-ordered-list,.diff-moves { padding-left:24px; margin:6px 0; }
.diff-ordered-list > li { padding:4px 0; }
.diff-ordered-list > li::marker { font-weight:600; color:var(--muted); }
.diff-moves { list-style:none; padding-left:0; font-variant-numeric:tabular-nums; }
.typed-diff td:first-child small { color:var(--muted); }
.value-scalar { white-space: pre-wrap; overflow-wrap: anywhere; }
.value-empty { color: var(--muted); font-style: italic; }
.value-bool { font-weight: 600; }
.value-object { margin: 0; min-width: 0; }
.value-object > div { display: grid; grid-template-columns: minmax(70px,1fr) minmax(0,1.5fr); gap: 10px; padding: 5px 0; border-bottom: 1px solid var(--line); }
.value-object > div:last-child { border-bottom: 0; }
.value-object dt { color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
.value-object dd { margin: 0; min-width: 0; }
.value-list { margin: 0; padding-left: 17px; }
.value-list li + li { margin-top: 6px; }
@media(max-width: 680px) { .override-table { min-width: 560px; } .worklist-summary { align-items: flex-start; flex-direction: column; } .value-object > div { grid-template-columns: 1fr; gap: 3px; } }
.filter-section { padding: 15px 18px !important; }
.filter-bar { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; }
.filter-bar label { flex: 1 1 165px; min-width: 0; }
.filter-bar select,.filter-bar input:not([type=checkbox]):not([type=radio]) { width: 100%; min-width: 0; }
.filter-bar label > span{overflow-wrap:anywhere}
.filter-bar input:is([type=checkbox],[type=radio]){width:16px;flex:none}
.select-value-shell{display:block;position:relative;width:100%;min-width:0;max-width:100%;overflow:hidden;border-radius:7px}
.select-value-shell > select{width:100%;min-width:0}
.select-value-shell > .select-value-display{display:none}
.select-value-shell:focus-within{outline:2px solid var(--accent);outline-offset:2px}
.select-value-shell[data-wrapped-value] > select{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer}
.select-value-shell[data-wrapped-value] > .select-value-display{display:block;min-height:36px;padding:8px 26px 8px 10px;border:1px solid var(--control-line);border-radius:7px;background:var(--surface);color:var(--text);font:inherit;line-height:1.35;overflow-wrap:anywhere;white-space:normal;pointer-events:none}
.select-value-shell[data-wrapped-value] > .select-value-display::after{content:"";position:absolute;right:11px;top:50%;width:7px;height:7px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:translateY(-65%) rotate(45deg)}
.select-value-shell[data-wrapped-value]:has(select:disabled) > .select-value-display{opacity:.55}
.filter-bar .searchbox { max-width: none; }
.filter-bar button { min-height: 36px; }
.filter-hint { font-size: 12px; color: var(--muted); margin: 12px 0 0; }
.profile-heading { display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:start; gap:8px 14px; margin-bottom:12px; }
.profile-heading h2 { margin: 0 0 3px; }
.profile-heading p { margin: 0; }
.profile-heading > a { align-self: center; }
.profile-search { gap: var(--space-control); max-width: 560px; }
.profile-results { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between;
  gap: var(--space-control); margin: 10px 0; padding-bottom: 10px; border-bottom: 1px solid var(--line); }
.profile-results p { color:var(--muted); font-size:12px; margin:0; }
.profile-results p a { display:inline-flex; align-items:center; min-height:28px; margin-inline-start:8px; }
.profile-batches { display:flex; flex-wrap:wrap; gap:6px; }
.collection-nav { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 0 0 16px; flex-wrap: wrap; }
.collection-nav > form{flex:0 1 220px;min-width:0;max-width:100%}
.collection-nav > form > label{width:100%;min-width:0}
.collection-nav select{width:100%;min-width:0;max-width:100%}
.overview-metrics { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,155px),1fr)); gap: 8px; margin: 0 0 14px; }
.metric-card { padding: 10px 12px; min-width:0; overflow-wrap:anywhere; background: var(--surface); border: 1px solid var(--line);
  border-radius: var(--radius); display: grid; grid-template-rows:auto minmax(22px,1fr) auto; gap: 3px; box-shadow: none; }
.metric-card span { color: var(--muted); font-weight: 600; font-size: 12px; }
.metric-card strong { font-size: clamp(20px,1.8vw,24px); font-variant-numeric: tabular-nums; line-height: 1.15; letter-spacing: -1px; font-weight: 680; align-self:center; }
.metric-card strong.metric-status { font-size: 15px; line-height:1.3; letter-spacing:0; overflow-wrap:normal; word-break:normal; }
.metric-card small { font-size: 12px; }
@media(max-width:420px){.metric-card strong.metric-status{font-size:13px}}
.workspace-actions{display:flex;gap:var(--space-control);flex-wrap:wrap;align-items:center;margin:0 0 var(--space-content)}
.workspace-actions .button{font-size:12px}
.inventory-row-actions{display:flex;gap:5px 10px;flex-wrap:wrap;align-items:center}
.inventory-row-actions a{font-size:12px;white-space:nowrap}
.inventory-row-actions a:first-child{font-weight:650}

@media(max-width:600px) { .metric-card { padding:12px; } .metric-card.metric-link { padding-right:30px; } .metric-card strong { letter-spacing:-.7px; } }
.metric-link { position:relative; color:var(--text); text-decoration:none; padding-right:36px; }
.metric-link:hover { text-decoration:none; border-color:var(--accent); background:var(--soft); }
.metric-link > .ui-icon { position:absolute; top:12px; right:12px; width:15px; color:var(--accent); }
.dashboard-tasks { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:9px; margin:0 0 16px; }
.dashboard-tasks a { display:flex; align-items:center; gap:8px; padding:11px 12px; border:1px solid var(--line); border-radius:9px; color:var(--text); background:var(--surface); font-size:12px; font-weight:600; text-decoration:none; min-width:0; }
.dashboard-tasks a:hover { border-color:var(--accent); background:var(--soft); }
.dashboard-tasks a .ui-icon { color:var(--accent); width:16px; }
.dashboard-tasks a span { flex:1; min-width:0; overflow-wrap:anywhere; }
.dashboard-tasks a .ui-icon:last-child { width:12px; color:var(--muted); }
@media(max-width:1180px) { .dashboard-tasks { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media(max-width:410px) { .dashboard-tasks a { padding:9px 8px; gap:5px; } .dashboard-tasks a .ui-icon:last-child { display:none; } }
@media(max-width:540px) {
  .dashboard-tasks + .overview-metrics { grid-template-columns:repeat(3,minmax(0,1fr)); gap:6px; }
  .dashboard-tasks + .overview-metrics .metric-link { grid-template-columns:minmax(0,1fr) 12px; grid-template-rows:1fr auto; padding:9px; }
  .dashboard-tasks + .overview-metrics .metric-link > span { grid-column:1/-1; }
  .dashboard-tasks + .overview-metrics .metric-link > small { display:none; }
  .dashboard-tasks + .overview-metrics .metric-link > .ui-icon { position:static; width:12px; align-self:center; }
}
.overview-layout { display: grid; grid-template-columns: minmax(0,2fr) minmax(245px,1fr); gap: 16px; align-items: stretch; }
.overview-layout > section { min-width: 0; }
.app-shell .overview-focus { display: grid; grid-template-columns: minmax(0,1.15fr) minmax(0,1fr); align-items: center; gap: 14px; padding: 16px; background: var(--surface); color: var(--text); border: 1px solid var(--line); }
.focus-stat { color: var(--muted); margin: 0 0 10px; }
.focus-stat strong { color: var(--text); font-size: 30px; letter-spacing: -.035em; line-height: 1; font-variant-numeric:tabular-nums; }
.overview-focus h2,.coverage-focus h2 { margin-bottom: 8px; }
.overview-focus .button.primary { background: var(--primary); color: #fff; border-color: var(--primary); white-space: normal; }
.overview-focus .button.primary:hover { background: var(--primary-hover); }
.overview-focus .button .ui-icon { width: 14px; height: 14px; }
.overview-breakdown { border-left: 1px solid var(--line); padding-left: 14px; min-width: 0; }
.overview-breakdown .opportunity-row:first-child { padding-top: 0; }
.overview-breakdown .opportunity-row:last-child { padding-bottom: 0; }
.opportunity-row { display: grid; grid-template-columns: minmax(0,1fr) auto 13px; gap: 5px 9px; align-items: center; padding: 8px 0; border-bottom: 1px solid var(--line); color: var(--text); }
.opportunity-row:last-child { border-bottom: 0; }
.opportunity-row:hover { text-decoration: none; color: var(--accent); }
.opportunity-row strong { font-size: 12px; display: block; }
.opportunity-row small { font-size: 12px; color: var(--muted); display: block; }
.opportunity-row b { font-size: 20px; font-weight: 650; grid-column: 2; grid-row: 1; font-variant-numeric: tabular-nums; }
.opportunity-row .ui-icon { width: 13px; height: 13px; grid-column: 3; grid-row: 1; }
.opportunity-meter { grid-column: 1/-1; height: 4px; background: var(--line); border-radius: 4px; overflow: hidden; }
.opportunity-meter span { display: block; height: 100%; border-radius: 4px; background: var(--primary); }
.app-shell .coverage-focus { display: flex; flex-direction: column; align-items: flex-start; padding: 16px; }
.coverage-number { font-size: 30px; line-height: 1.15; font-weight: 690; letter-spacing: -1px; margin: 0 0 4px; font-variant-numeric: tabular-nums; }
.coverage-number small { font-size: 18px; letter-spacing: -.4px; font-weight: 500; }
.coverage-meter { width: 100%; height: 9px; background: var(--bg); border-radius: 5px; margin: 12px 0; overflow: hidden; }
.coverage-meter span { height: 100%; display: block; background: var(--primary); border-radius: 5px; }
.coverage-focus p { color: var(--muted); font-size: 12px; margin-bottom: 16px; }
.coverage-focus .coverage-label { color:var(--text); font-size:13px; font-weight:600; margin:0; }
.coverage-focus > a { margin-top: auto; font-size: 13px; font-weight: 600; display: inline-flex; align-items: center; gap: 8px; }
.coverage-focus > a .ui-icon,.overview-links a .ui-icon { width: 14px; height: 14px; }
.overview-links { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.overview-links p { color: var(--muted); font-size: 13px; }
.overview-links a { display: inline-flex; align-items: center; gap: 7px; font-weight: 600; font-size: 12px; }
.overview-links > div + div { border-left: 1px solid var(--line); padding-left: 24px; }
@media(max-width: 1120px) { .overview-layout { grid-template-columns: 1fr; } .coverage-focus { min-height: 0; } }
@media(max-width: 650px) { .app-shell .overview-focus { grid-template-columns: 1fr; padding: 14px; } }
.snapshot-summary { font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.page-intro:has(+ .snapshot-summary) { margin-bottom: 6px; }
.collect-link { color:var(--accent); }
.connection-details > summary { font-weight: 650; font-size: 15px; color: var(--text); margin: 0; }
.connection-details[open] > summary { margin-bottom: 14px; }
.result-summary { display: flex; gap: 10px 18px; flex-wrap: wrap; align-items: center; margin: 0 0 16px; color: var(--muted); font-size: 12px; }
.result-summary strong { font-size: 17px; color: var(--text); font-variant-numeric: tabular-nums; }
.workflow-grid { display: grid; grid-template-columns: repeat(auto-fit,minmax(210px,1fr)); gap: 12px; margin-bottom: 20px; }
.workflow-card { display: block; color: var(--text); padding: 17px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); }
.workflow-card:hover { border-color: var(--accent); text-decoration: none; }
.workflow-card strong { display: block; margin-bottom: 6px; } .workflow-card span { display: block; color: var(--muted); font-size: 13px; }
.workflow-card .arrow { color: var(--accent); margin-top: 10px; }
.data-grid { min-width: 0; }
.table-scroll { overflow-x: auto; max-width: 100%; border: 1px solid var(--line); border-radius: 8px; }
table { width: 100%; border-collapse: separate; border-spacing: 0; text-align: left; font-variant-numeric: tabular-nums; font-size: 13px; }
.data-grid[data-narrow-grid]:not([data-paginated]) {width:fit-content;max-width:min(100%,760px);min-width:min(100%,280px)}
.data-grid[data-narrow-grid][data-paginated] {max-width:760px}
.data-grid[data-narrow-grid] > .table-scroll > table > :is(thead,tbody) > tr > :is(th,td) {padding:9px 12px}
.data-grid[data-narrow-grid] > .table-scroll > table {table-layout:auto}
.data-grid[data-empty-grid] > :is(.table-scroll,.table-toolbar){display:none!important}
.empty-grid-message{margin:4px 0;padding:10px 12px;border:1px dashed var(--line);border-radius:7px;color:var(--muted);font-size:12px;max-width:fit-content}
.data-grid[data-selection-grid] > .table-scroll > table > :is(thead,tbody) > tr > :is(th,td):first-child {width:46px;min-width:36px;max-width:46px;white-space:nowrap;text-align:center;padding-left:6px;padding-right:6px}
.data-grid[data-selection-grid] > .table-scroll > table > thead > tr > th:first-child .sort-indicator{display:none}

.choice-list{min-width:0;border:1px solid var(--line);border-radius:8px;background:var(--surface)}
.choice-toolbar{display:flex;align-items:center;gap:10px;padding:9px 10px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.choice-search{position:relative;flex:1;min-width:120px}
.choice-search .ui-icon{position:absolute;top:9px;left:9px;color:var(--muted);width:15px;height:15px}
.choice-search input[type=search]{width:100%;padding-left:32px!important;font-size:12px;min-width:0}
.choice-selected{display:flex;align-items:center;gap:6px;white-space:nowrap;font-size:11px}
.choice-scroll{max-height:320px;overflow:auto;overscroll-behavior:contain}
.choice-group h3{position:sticky;top:0;z-index:1;background:var(--bg);font-size:11px;font-weight:650;color:var(--muted);margin:0;padding:7px 12px;border-bottom:1px solid var(--line)}
.choice-row{display:grid;grid-template-columns:16px minmax(0,1fr) auto;align-items:center;gap:9px;padding:8px 12px;cursor:pointer;border-bottom:1px solid var(--line);color:var(--text);font-size:13px;font-weight:500;min-height:36px}
.choice-group:last-child .choice-row:last-child{border-bottom:0}
.choice-row:has(input:checked){background:var(--soft);color:var(--accent)}
.choice-row:hover{background:var(--soft)}
.choice-name{overflow-wrap:anywhere}.choice-row small{font-size:11px;color:var(--muted);text-align:right;max-width:150px;overflow-wrap:anywhere}
.choice-empty,.choice-list>p{padding:10px 12px;margin:0}
.choice-row:has(input:disabled){cursor:default;opacity:.66}
.placement-feedback{border-left:3px solid var(--line);color:var(--muted);font-size:12px;padding:8px 10px;margin:6px 0}
.assignment-summary{margin:12px 0 16px;padding:12px 14px;border:1px solid var(--line);border-radius:var(--radius);background:var(--surface);line-height:1.75;overflow-wrap:anywhere}
.assignment-support{margin-top:12px}.assignment-support>summary{padding:10px 0;font-weight:650}.assignment-support[open]>summary{margin-bottom:10px}
.placement-result-heading{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin:0 0 14px}.placement-result-heading h2,.placement-result-heading p{margin:0}.placement-result-heading span{font-size:12px}
.placement-editor>summary{display:flex;align-items:center;gap:12px;justify-content:space-between;margin:0;flex-wrap:wrap;color:var(--accent)}
.placement-editor>summary::before{content:"›";font-size:16px}.placement-editor[open]>summary::before{transform:rotate(90deg)}
.placement-editor>summary span{margin-left:auto;max-width:100%;overflow-wrap:anywhere;color:var(--muted);font-size:12px;font-weight:500}
.placement-editor[open]>summary{padding-bottom:12px;margin-bottom:12px;border-bottom:1px solid var(--line)}
.app-shell .placement-selection:has(.placement-editor:not([open])){padding:12px 16px}

[data-placement-results][hidden],.placement-feedback[hidden]{display:none!important}
@media(max-width:450px){.choice-row{grid-template-columns:16px minmax(0,1fr);gap:4px 9px}.choice-row small{grid-column:2;text-align:left;max-width:none}.choice-scroll{max-height:330px}}

th { font-size: 11px; font-weight: 650; color: var(--muted); background: var(--bg); white-space: normal; }
td,th { padding: 12px 13px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: middle; }
td { overflow-wrap: anywhere; } tbody tr:hover { background: var(--soft); }
@media(min-width:821px){:is(#scope-health-worklist,#assignment-worklist) .data-grid > .table-scroll > table > :is(thead,tbody) > tr > :is(th,td){padding-inline:8px}}
tbody tr:last-child td { border-bottom: 0; } td strong { font-weight: 650; } td small { display: block; margin-top: 3px; }
table[data-sticky-action] > :is(thead,tbody) > tr > :is(th,td):last-child {
  position:sticky; right:0; z-index:1; min-width:105px; max-width:170px; border-left:1px solid var(--line);
  box-shadow:-3px 0 6px #00000009; background:var(--surface);
}
table[data-sticky-action] > thead > tr > th:last-child { background:var(--bg); }
table[data-sticky-action] > tbody > tr:hover > td:last-child { background:var(--soft); }
table[data-sticky-action] > tbody > tr > td:last-child :is(a,button) { white-space:normal; overflow-wrap:anywhere; }
table[data-sticky-action] > tbody > tr > td:last-child .inspect-trigger { text-align:left; max-width:100%; }
.group-usage { font-size: 12px; min-width: 350px; }
.group-usage th,.group-usage td { padding: 6px 9px; vertical-align: middle; }
.group-usage th { font-size: 11px; background: transparent; } .group-usage tr:hover { background: transparent; }
.group-usage td:first-child { min-width: 100px; } .retain-mark { font-size: 10px; color: var(--accent); font-weight: 650; }
.table-toolbar { align-items: center; justify-content: space-between; margin: 0 0 12px; row-gap:var(--space-control); }
main .assessment-nav { gap:var(--space-control); margin:0 0 var(--space-section); }
main .assessment-nav + section, main .assessment-nav + [data-nac-task] { margin-top:0; }
main .filter-bar + :is(.data-grid,#bulk-review-table) { margin-top:var(--space-content); }
main section > :last-child { margin-bottom:0; }
main section > h3:not(:first-child) { margin-top:var(--space-content); }
main > details:not(.section-index) + details:not(.section-index) { margin-top:var(--space-control); }
.paging { margin: 12px 0 0; justify-content: flex-end; }
.table-options { display:flex;align-items:center;gap:12px;flex-wrap:wrap; }
.table-options label { display:flex;align-items:center;gap:6px;font-size:12px; }
.table-options select { min-width:0;width:auto; }
.table-view-control { position:relative; }
.table-view-control > summary { color:var(--text); border:1px solid var(--line); border-radius:7px; font-weight:600; font-size:12px; margin:0; padding:7px 10px; background:var(--surface); }
.table-view-control[open] > summary { border-color:var(--accent); color:var(--accent); }
.table-view-panel { position:absolute; z-index:3; right:0; top:calc(100% + 6px); width:min(250px,calc(100vw - 55px)); background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:12px; box-shadow:var(--shadow-popover); display:grid; gap:9px; }
.table-view-panel label { color:var(--text); font-weight:500; }
.table-view-panel input[type=checkbox] { flex:none; }
.table-view-panel [data-column-options] { display:grid; gap:5px; max-height:230px; overflow:auto; }
.table-view-panel [data-column-options]:empty { display:none; }
.table-view-panel small { color:var(--muted); font-size:11px; }
.table-view-panel button { justify-content:center; font-size:12px; }
.data-grid.compact-table > .table-scroll > table > :is(thead,tbody) > tr > :is(th,td) { padding:6px 9px; }
.inspector .table-view-panel { position:static; box-shadow:none; width:min(250px,100%); }
.inspector .table-view-panel [data-column-options] { max-height:none; overflow:visible; }
@media(max-width: 820px) { .table-view-control { position:static; } .table-options { position:relative; } .table-view-panel { right:0; } }
.table-sort { display:inline-flex;align-items:center;justify-content:flex-start;gap:6px;background:transparent;border:0;padding:0;color:inherit;font:inherit;text-align:left;cursor:pointer;white-space:normal;min-width:0;max-width:100%; }
.table-sort:hover { color:var(--accent);background:transparent; }
.sort-indicator { opacity:.55; }
.sort-indicator::after { content:"↕"; }
th[aria-sort=ascending] .sort-indicator::after { content:"↑";opacity:1; }
th[aria-sort=descending] .sort-indicator::after { content:"↓";opacity:1; }

.searchbox { flex: 1; max-width: 340px; } .searchbox input { width: 100%; }
.table-search { position: relative; display: block; }
.table-search .ui-icon { position: absolute; left: 10px; top: 9px; color: var(--muted); width: 16px; height: 16px; }
.table-search input { padding-left: 34px !important; padding-right:34px!important; font-size: 12px; }
.table-search input::-webkit-search-cancel-button{display:none}
.table-search-clear{position:absolute;top:4px;right:4px;width:27px;height:27px;min-height:0;padding:0;display:grid;place-items:center;background:transparent;border:0;color:var(--muted)}
.table-search-clear .ui-icon{position:static;width:14px;height:14px}
.table-search-clear[hidden]{display:none}
.table-search-clear:hover{background:var(--soft);color:var(--text)}
.data-grid[data-long-grid] > .table-scroll{max-height:min(62vh,640px);overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable}
.data-grid[data-long-grid] > .table-scroll > table > thead > tr > th{position:sticky;top:0;z-index:2;background:var(--bg)}
.data-grid[data-long-grid] > .table-scroll > table[data-sticky-action] > thead > tr > th:last-child{z-index:3}
.data-grid > .table-scroll[tabindex]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.inspector .data-grid[data-long-grid] > .table-scroll{max-height:none;overflow-x:auto;overflow-y:hidden;scrollbar-gutter:auto;overscroll-behavior:auto}
.inspector .data-grid[data-long-grid] > .table-scroll > table > thead > tr > th{top:auto}
.inspector .data-grid[data-long-grid] > .table-scroll > table:not([data-sticky-action]) > thead > tr > th{position:static}
.inspector .data-grid[data-long-grid] > .table-scroll > table[data-sticky-action] > thead > tr > th:not(:last-child){position:static}
.data-grid[data-filter-empty] > .table-scroll{display:none}
@media(max-width:600px){.data-grid[data-long-grid] > .table-scroll{max-height:56vh}}
.mobile-record-sort,.record-label {display:none}
@media screen and (max-width:820px){
  /* A sticky action must never cover configuration columns on a narrow screen. */
  main table[data-sticky-action] > :is(thead,tbody) > tr > :is(th,td):last-child{
    position:static;min-width:0;max-width:none;box-shadow:none;border-left:0
  }
  main .data-grid > .table-toolbar:not(.paging) > .table-search{flex:1 1 100%;width:100%;min-width:0}
  main .data-grid > .table-toolbar .table-search input{width:100%;min-width:0}
  main .data-grid > .table-toolbar > .table-options{flex-wrap:wrap;justify-content:space-between}
  main .data-grid[data-mobile-records] > .table-scroll{overflow:visible;max-height:none;scrollbar-gutter:auto;border:0;border-radius:0}
  main .data-grid[data-mobile-records] > .table-scroll > table{display:block;width:100%;min-width:0;table-layout:auto}
  main .data-grid[data-mobile-records] > .table-scroll > table > thead{
    position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;
    clip:rect(0,0,0,0);clip-path:inset(50%);white-space:nowrap;border:0
  }
  main .data-grid[data-mobile-records] > .table-scroll > table > tbody{display:grid;gap:12px}
  main .data-grid[data-mobile-records] > .table-scroll > table > tbody > tr{
    display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 14px;padding:14px;
    background:var(--surface);border:1px solid var(--line);border-radius:var(--radius)
  }
  main .data-grid[data-mobile-records] > .table-scroll > table > tbody > tr[hidden],
  main .data-grid[data-mobile-records] > .table-scroll > table > tbody > tr > td[hidden]{display:none!important}
  main .data-grid[data-mobile-records] > .table-scroll > table > tbody > tr > td{
    display:block;position:static;width:auto;min-width:0;max-width:none;padding:0;border:0;
    background:transparent;box-shadow:none;white-space:normal;overflow-wrap:anywhere;align-self:start;text-align:left
  }
  main .data-grid[data-mobile-records] td > .record-label{
    display:block;font-size:11px;font-weight:600;color:var(--muted);margin-bottom:3px
  }
  main .data-grid[data-mobile-records] td > .record-label::before{content:attr(data-label)}
  main .data-grid[data-mobile-records] td[data-record-primary]{grid-column:1/-1;font-weight:650;font-size:14px}
  main .data-grid[data-mobile-records] td[data-record-select]{grid-column:1/-1}
  main .data-grid[data-mobile-records][data-selection-grid] > .table-scroll > table > tbody > tr > td[data-record-select]{
    grid-column:2;grid-row:1;justify-self:end;width:auto;min-width:0;max-width:none;padding:0;
  }
  main .data-grid[data-mobile-records][data-selection-grid] td[data-record-select] + td[data-record-primary]{
    grid-row:1;padding-inline-end:40px;
  }
  main .data-grid[data-mobile-records][data-selection-grid] td[data-record-select] input[type=checkbox]{
    width:24px;height:24px;cursor:pointer;
  }
  main .data-grid[data-mobile-records] td[data-record-action]{grid-column:1/-1;justify-self:start}
  main .data-grid[data-mobile-records] td :is(button,a){max-width:100%;min-width:0;white-space:normal;overflow-wrap:anywhere;text-align:left}
  main .data-grid[data-mobile-records] td .inspect-trigger{justify-content:flex-start}
  main .data-grid[data-mobile-records] .mobile-record-sort{display:flex;flex:1 1 100%;width:100%;min-width:0;max-width:100%;gap:8px;align-items:center}
  main .data-grid[data-mobile-records] .mobile-record-sort select{flex:1 1 0;width:0;min-width:0;max-width:100%}
  #configuration-profile-worklist .mobile-record-sort { flex:1 1 135px; width:auto; }
}

.tag { display: inline-flex; align-items: center; gap: 5px; border-radius: 5px; padding: 4px 7px; font-size: 11px; font-weight: 600; white-space: normal; }
.tag.neutral { background: var(--bg); color: var(--muted); }
.tag.good,.inline-good { background: var(--green-bg); color: var(--green); }
.tag.warn,.pill { background: var(--warn-bg); color: var(--warn); }
.tag.info { background: var(--soft); color: var(--accent); }
.tag.good::before,.tag.warn::before { content: ""; width: 6px; height: 6px; flex: none; border-radius: 50%; background: currentColor; }
.inline-good { padding: 10px 12px; border-radius: 7px; }
.empty { color: var(--muted); padding: 20px 0; }
.note { font-size: 12px; color: var(--muted); padding: 10px 12px; border-left: 3px solid var(--line); margin: 8px 0 12px; }
.context-help{font-size:12px;margin:8px 0 12px;color:var(--muted)}
.context-help>summary{color:var(--muted);font-weight:550;margin:0;padding:4px 0}
.context-help>summary:hover,.context-help[open]>summary{color:var(--accent)}
.context-help>p{margin:6px 0 0;padding-left:12px;border-left:2px solid var(--line);max-width:90ch;line-height:1.55}
.context-help[open]{margin-bottom:14px}
.section-diagnostic{border-top:1px solid var(--line);margin-top:12px;padding-top:10px}

.raw { border-top: 1px solid var(--line); margin-top: 16px; padding-top: 8px; }
.raw summary { font-size: 12px; color: var(--muted); }
summary { cursor: pointer; color: var(--accent); font-weight: 600; margin: 8px 0; }
pre,code { font: 12px/1.55 var(--font-mono); font-variant-numeric: slashed-zero; white-space: pre-wrap; overflow-wrap: anywhere; }
pre { background: var(--bg); border: 1px solid var(--line); padding: 12px; max-height: 420px; overflow: auto; border-radius: 7px; margin: 8px 0; }
html:has(.inspector[open]),html:has(.command-palette[open]),html.inspector-open { overflow: hidden; scrollbar-gutter: stable; }
.inspector { position: fixed; inset: 0; margin: auto; width: min(1320px,calc(100vw - 64px)); height: calc(100vh - 64px); height: calc(100dvh - 64px);
  max-height: none; max-width: none; border: 1px solid var(--line); border-radius: 16px; background: var(--surface); color: var(--text);
  padding: 0; overflow: hidden; box-shadow: var(--shadow-overlay); }
.inspector[open] { display: flex; flex-direction: column; }
.inspector::backdrop,.command-palette::backdrop { background: #0b1918a0; backdrop-filter: blur(2px); }
.inspector-head { flex: none; display: flex; justify-content: space-between; align-items: center; gap: 16px; background: var(--surface); padding: 20px 28px; border-bottom: 1px solid var(--line); }
.inspector-head small { display: block; font-size: 11px; margin-bottom: 3px; }
.inspector-head h2 { font-size: 24px; line-height: 1.3; margin: 0; overflow-wrap: anywhere; letter-spacing: -.6px; }
.inspector-actions { display: flex; align-items: center; gap: 8px; }
#workspace-inspector-body { flex: 1; min-height: 0; min-width: 0; padding: 24px 28px 32px; overflow-y: auto; overflow-x: hidden; overscroll-behavior: contain; scrollbar-gutter: stable; }
.inspector h3 { margin: 24px 0 10px; }
.inspector .table-scroll { max-height: none; overflow-x: auto; overflow-y: hidden; }
.inspector .data-grid { min-width: 0; }
.inspector th { white-space: normal; } .inspector td { vertical-align: top; }
.inspector pre { max-height: none; overflow: visible; }
.inspector ul,.inspector ol { padding-left: 22px; margin: 8px 0 16px; }
.inspector .note { border: 0; background: var(--bg); border-radius: 6px; padding: 10px 12px; }
.inspector details:not(.raw) { border-top: 1px solid var(--line); padding: 5px 0; }
.review-decision { display: flex; justify-content: space-between; align-items: flex-start; gap: 20px;
  padding: 18px 20px; margin: 0 0 22px; background: var(--bg); border: 1px solid var(--line); border-radius: 10px; }
.review-decision p { margin: 8px 0 0; } .review-context { min-width: 0; text-align: right; }
.review-context strong { display: block; overflow-wrap: anywhere; }
.comparison-summary { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0 0 12px; }
.comparison-summary .tag { font-size: 12px; padding: 5px 9px; }
.comparison-table { table-layout: fixed; } .comparison-table th,.comparison-table td { padding: 10px 12px; }
.comparison-table th:nth-child(1) { width: 23%; } .comparison-table th:nth-child(2) { width: 15%; }
.comparison-table th:nth-child(3) { width: 25%; } .comparison-table th:nth-child(4) { width: 20%; }
.comparison-table th:nth-child(5) { width: 17%; } .comparison-table td:first-child { font-weight: 600; }
.comparison-table td small { font-size: 11px; line-height: 1.3; } .comparison-table td .tag { white-space: normal; }
.comparison-table tbody tr[data-comparison=different] { background: var(--warn-bg); }
.inspector li { margin-bottom: 5px; }
.workflow-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 18px; }
.workflow-tabs a { display: inline-flex; align-items: center; gap: 8px; padding: 10px 13px; color: var(--muted);
  border: 1px solid var(--line); border-radius: 8px; background: var(--surface); font-size: 12px; font-weight: 600; }
.workflow-tabs a span { font-variant-numeric: tabular-nums; color: var(--muted); font-size: 11px; }
.workflow-tabs a[aria-current=true] { color: var(--accent); border-color: var(--accent); background: var(--soft); }
.workflow-tabs a:hover { text-decoration: none; border-color: var(--accent); }
[data-port-review] label { max-width: 400px; margin-bottom: 12px; }
[data-port-target] { color: var(--accent); font-weight: 600; }
.tabs { display: flex; gap: 5px; flex-wrap: wrap; border-bottom: 1px solid var(--line); margin-bottom: 16px; }
.tabs button { border: 0; border-radius: 0; border-bottom: 2px solid transparent; background: transparent; font-size: 13px; padding: 10px 13px; color: var(--muted); }
.tabs button[aria-selected=true] { border-bottom-color: var(--accent); color: var(--accent); font-weight: 650; }
.tabs button span { font-size: 11px; color: var(--muted); margin-left: 4px; }
.audit-state { border-left: 3px solid var(--accent); background: var(--bg); padding: 12px 15px; border-radius: 6px; margin: 0 0 16px; }
.audit-state[data-state=idle],.audit-state[data-state=submitting] :is(h4,#audit-history),
.audit-state[data-state=running] + .connection-setup { display:none; }
.audit-state[data-state=complete] { border-color: var(--green); } .audit-state[data-state=failed] { border-color: #cc5246; }
.audit-state p { margin: 5px 0; } progress { width: 100%; height: 13px; accent-color: var(--primary); }
.first-collection,.connection-setup { max-width: 720px; }
.first-collection > h2 { margin-bottom: 5px; }
.first-collection > p { margin-bottom: 18px; }
.connection-form { display:grid; gap:12px; }
.connection-fields { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px 12px; }
.connection-fields :is(input,select) { width:100%; min-width:0; }
.connection-actions { display:flex; flex-wrap:wrap; gap:var(--space-control); align-items:center; }
.connection-options { border-top:1px solid var(--line); margin-top:2px; padding-top:6px; }
.connection-options > summary { min-height:32px; padding-block:5px; }
.connection-options[open] > summary { margin-bottom:8px; }
.connection-options p { margin:10px 0 0; }
.connection-note { margin:8px 0 14px; }
.connection-history { display:inline-flex; align-items:center; min-height:32px; font-size:12px; font-weight:600; }
.split { display: grid; grid-template-columns: minmax(0,1fr) minmax(280px,.7fr); gap: 18px; align-items: start; }
.command-palette { position: fixed; inset: 12vh 0 auto; margin: 0 auto; width: min(680px,calc(100vw - 28px)); max-width: none; max-height: 76vh;
  background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 0; color: var(--text); box-shadow: var(--shadow-overlay); overflow: hidden; }
.command-palette[open] { display: flex; flex-direction: column; }
.command-input { display: flex; align-items: center; gap: 12px; padding: 15px 18px; border-bottom: 1px solid var(--line); }
.command-input .ui-icon { color: var(--muted); }
.command-input input { flex: 1; min-width: 0; border: 0 !important; background: transparent !important; font-size: 15px; }
.command-results { padding: 7px; overflow-y: auto; min-height: 0; }
.command-result { display: flex; gap: 12px; padding: 11px 12px; color: var(--text); border-radius: 6px; align-items: center; text-decoration: none; }
.command-result:hover,.command-result.selected { background: var(--soft); color: var(--accent); text-decoration: none; }
.command-result .ui-icon { color: var(--muted); }
.command-footer { display: flex; align-items: center; gap: 5px; padding: 10px 16px; color: var(--muted); font-size: 11px; border-top: 1px solid var(--line); }
.command-footer span { margin-left: auto; } #command-empty { padding: 20px; margin: 0; }
[hidden] { display: none !important; }
.skip-link,.sr-only { position: absolute; left: -10000px; }
.context-task-link{display:inline-flex;align-items:center;min-height:24px;max-width:100%;overflow-wrap:anywhere}
.skip-link:focus { left: 12px; top: 12px; background: var(--surface); padding: 12px; z-index: 50; }
@media(max-width: 1100px) {
  .app-shell main { padding: 25px; } .app-shell .topbar { padding: 10px 18px; }
  .breadcrumb,.topbar-left > .ui-icon,.command-trigger kbd,.command-trigger span { display: none; }
  .command-trigger { width: 36px; height: 36px; padding: 8px; }
  .split { grid-template-columns: 1fr; }
}
@media(max-width: 820px) {
  body.app-shell,.compact-nav body.app-shell { display: block; }
  .app-shell .sidebar { position: fixed; top: 0; left: 0; width: 236px; height: 100vh; height: 100svh; transform: translateX(-100%); visibility: hidden; z-index: 20; box-shadow: var(--shadow-overlay); }
  /* Preserve focus until the breakpoint handler can move it to the menu.
     Chromium otherwise blurs the hidden link before the media query fires. */
  .app-shell .sidebar:focus-within { visibility: visible; }
  .mobile-nav .sidebar { transform: none; visibility: visible; }
  .mobile-nav .brand { padding-left: 0; padding-right: 0; gap: 7px; }
  .mobile-nav .nav-close { display: inline-flex !important; width: 28px; min-height: 28px; height: 28px; margin-left: auto; color: #d8e9e0; border-color: var(--nav-line); }
  .mobile-nav .nav-close:hover { background: var(--nav-active); }
  .mobile-nav .sidebar .brand > div,.mobile-nav .sidebar .nav-label,.mobile-nav .sidebar .nav-group > span,.mobile-nav .sidebar .nav-footer > div { display: block; }
  .mobile-nav .sidebar nav a { justify-content: flex-start; padding: 10px 11px; }
  .mobile-nav .sidebar .nav-footer { justify-content: flex-start; }
  .mobile-nav .nav-scrim { display:block; position:fixed; inset:0; z-index:10; width:100%; height:100%; background:#14262285; border:0; border-radius:0; padding:0; }
  .app-shell .topbar { padding: 8px 14px; min-height: 58px; gap: 8px; }
  .topbar-left,.topbar-actions { gap: 6px; }
  .topbar-actions { flex:0 0 auto; }
  .topbar :is(.icon-button,.command-trigger) { width:42px;height:42px; }
  #snapshot-slot label { gap: 0; } #snapshot-slot .snapshot-label{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;}
  #snapshot-slot .snapshot-picker select { max-width:clamp(90px,28vw,165px); min-height:42px; }
  .overview-layout,.app-shell .overview-focus,.overview-links { grid-template-columns: 1fr; gap: 16px; }
  .overview-breakdown,.overview-links > div + div { border-left: 0; padding-left: 0; border-top: 1px solid var(--line); padding-top: 12px; }
  .overview-breakdown { border-top-color: var(--line); }
  :root { --space-panel: 16px; --space-section: 16px; }
  .app-shell main { padding: 20px 16px; } .app-shell section { padding: var(--space-panel); }
  main .assessment-nav .button, main .workspace-actions .button, main .filter-bar button,
  main .filter-bar select, main .filter-bar input:not([type=hidden]):not([type=checkbox]):not([type=radio]) { min-height:40px; }
  main .assessment-nav .button { white-space:normal; text-align:center; }
  .filter-bar label { flex-basis: calc(50% - 10px); max-width:100%; min-width:0; }
  main :is(form,.filter-bar,.toolbar,.table-toolbar,.table-options) {min-width:0;max-width:100%}
  main :is(form,.filter-bar,.toolbar,.table-toolbar,.table-options) > :is(label,div,details,fieldset,span) {min-width:0;max-width:100%}
  main :is(form,.filter-bar,.toolbar,.workspace-actions) :is(button,.button){max-width:100%;white-space:normal;overflow-wrap:anywhere;text-align:center}
  main :is(form,.filter-bar) label > :is(input:not([type=checkbox]):not([type=radio]),select,textarea){min-width:0;max-width:100%}
  main :is(form,.filter-bar) label > span{min-width:0;max-width:100%}
  main .context-help label input:not([type=checkbox]):not([type=radio]){width:100%;min-width:0;max-width:100%}
  .filter-bar :is(input:not([type=checkbox]):not([type=radio]),select,textarea){min-width:0;max-width:100%}
  .filter-bar input[type=file]{width:100%}
  .filter-bar label:has(input[type=file]){flex-basis:100%}
  .filter-section { padding: 14px !important; }
  .connection-fields :is(input,select,.select-value-display),.connection-actions button { min-height:42px; }
}
@media(max-width:480px) {
  .connection-fields { grid-template-columns:1fr; }
  .profile-heading > a { min-height:32px; padding-inline:8px; }
}
@media(max-width:350px) {
  .topbar:has(.snapshot-picker) .topbar-left strong { display:none; }
}
@media(max-width: 760px) {
  .inspector { width: 100vw; height: 100vh; height: 100svh; border-radius: 0; border: 0; }
  .inspector-head { padding: 12px 16px; } #workspace-inspector-body { padding: 16px; }
  .comparison-table { min-width: 560px; } .review-decision { flex-wrap: wrap; } .review-context { text-align: left; }
}
.tool-launcher-head { display:flex; align-items:flex-start; justify-content:space-between; flex-wrap:wrap; gap:12px; margin-bottom:16px; }
.tool-launcher-head h2 { margin-bottom:4px; }
.tool-launcher-head p { color:var(--muted); margin:0; }
.tool-launcher-head .searchbox { display:block; position:relative; min-width:min(230px,100%); }
.tool-launcher-head .searchbox .ui-icon { position:absolute; left:10px; top:9px; color:var(--muted); width:16px; height:16px; }
.tool-launcher-head .searchbox input { padding-left:34px; font-size:12px; }
.workflow-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr)); gap:10px; margin:0 0 16px; }
.workflow-path { border:1px solid var(--line); border-radius:9px; padding:12px; min-width:0; }
.workflow-path h3 { margin:0 0 8px; font-size:13px; }
.workflow-path a { display:flex; align-items:center; justify-content:space-between; gap:8px; font-size:12px; padding:6px 0; overflow-wrap:anywhere; }
.workflow-path a .ui-icon { width:12px; flex-shrink:0; }
.tool-category-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr)); gap:10px; align-items:start; }
.tool-category { border:1px solid var(--line); border-radius:10px; min-width:0; }
.tool-category[hidden] { display:none; }
.tool-category > summary { cursor:pointer; padding:13px 15px; }
.tool-category > summary strong { margin-right:12px; }
.tool-category > summary span { font-size:12px; }
.tool-category[open] { grid-column:1/-1; }
.tool-category > .tool-grid { padding:0 12px 12px; }
.tool-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr)); gap:10px; }
.tool-card { display:flex; align-items:flex-start; gap:9px; padding:10px; border:1px solid var(--line); border-radius:10px; color:var(--text); text-decoration:none; min-width:0; background:var(--surface);  }
.tool-card[hidden], .workflow-grid[hidden] { display:none; }
.tool-card:hover,.tool-card:focus-visible { border-color:var(--accent); background:var(--soft); text-decoration:none; }
.tool-glyph { display:grid; place-items:center; border-radius:8px; width:30px; height:30px; flex:none; background:var(--soft); color:var(--accent); }
.tool-description { min-width:0; flex:1; }
.tool-description strong,.tool-description small { display:block; overflow-wrap:anywhere; }
.tool-description small { color:var(--muted); font-size:12px; margin-top:2px; }
.tool-card > .ui-icon { color:var(--muted); margin-top:5px; width:15px; }
.command-text { flex:1; min-width:0; display:grid; gap:3px; }
.command-text small { color:var(--muted); font-size:12px; line-height:1.4; }
.command-label { font-weight:600; }
.command-section-label { color:var(--muted); font-size:12px; font-weight:650; border-top:1px solid var(--line); margin:6px 5px 2px; padding:10px 7px 3px; }
.command-group { flex:none; color:var(--muted); font-size:12px; font-weight:550; }
@media(max-width: 480px) { .command-group { display:none; } }
.nav-scrim { display:none; }
html { scroll-padding-top:80px; }
#main-content :is(section,h2)[data-section-anchor] { scroll-margin-top:10px; }
@media(max-width:820px){html{scroll-padding-top:70px}}
#main-content:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.section-index { margin:0 0 14px; border:1px solid var(--line); background:var(--surface); border-radius:8px; padding:8px 12px; width:fit-content;max-width:100%; }
.section-index[open]{width:100%;padding:12px 14px}
.section-index summary { margin:0; color:var(--text); font-size:12px; }
.section-index-links { display:flex; gap:6px; flex-wrap:wrap; margin-top:10px; }
.section-index-links button { font-size:12px; min-height:30px; padding:5px 9px; background:var(--bg); color:var(--text); border:1px solid var(--line); }
.section-index-links button:hover { color:var(--accent); border-color:var(--accent); background:var(--soft); }
.section-index-links button[aria-current=location] { border-color:var(--accent); background:var(--soft); color:var(--accent); }
.section-index-links button.section-top { margin-left:auto; }
@media(max-width: 600px) { .section-index-links { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); } .section-index-links button { text-align:left; white-space:normal; justify-content:flex-start; overflow-wrap:anywhere; } .section-index-links button.section-top { margin-left:0; } }
@media(prefers-reduced-motion: reduce) { * { transition: none !important; } }
"""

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

SCRIPT = r"""
(()=>{
'use strict';
""" + RECORD_TEXT_JS + r"""
const dialog=document.getElementById('workspace-inspector');
const body=document.getElementById('workspace-inspector-body');
const title=document.getElementById('workspace-inspector-title');
const closeButton=document.getElementById('workspace-close');
const backButton=document.getElementById('workspace-inspector-back');
const history=[];
let opener=null,inspectionRequest=0;
function rememberInspector(button){
 if(!dialog.open||!body.contains(button))return;
 // Move existing nodes, preserving initialized grids, filters and handlers.
 history.push({nodes:Array.from(body.childNodes),title:title.textContent,scroll:body.scrollTop,focus:button});
 // Bound memory retained by repeated nested navigation.
 if(history.length>8)history.shift();
 backButton.hidden=false;
}
backButton.addEventListener('click',()=>{
 if(!history.length)return;
 inspectionRequest++;
 const prior=history.pop();
 title.textContent=prior.title;
 body.replaceChildren(...prior.nodes);
 backButton.hidden=!history.length;
 body.scrollTop=prior.scroll;
 if(prior.focus.isConnected)prior.focus.focus({preventScroll:true});
});
function openInspector(button,keepBackFocus=false){
 if(!dialog.open){
  opener=button;
  dialog.showModal();
  document.documentElement.classList.add('inspector-open');
 }
 body.scrollTop=0;
 if(!keepBackFocus)closeButton.focus({preventScroll:true});
}
function renderInspector(template,button,keepBackFocus=false){
 const content=template.content.cloneNode(true);
 const heading=content.querySelector('.inspector-title');
 title.textContent=heading?heading.textContent.trim():'Configuration review';
 if(heading)heading.remove();
 body.replaceChildren(content);
 for(const grid of body.querySelectorAll('[data-paginated]'))initGrid(grid);
 openInspector(button,keepBackFocus);
 document.dispatchEvent(new Event('workspace-inspector-loaded'));
}
async function loadInspector(endpoint,button){
 const request=++inspectionRequest;
 title.textContent='Configuration review';
 const loading=document.createElement('p');loading.textContent='Loading captured evidence…';loading.setAttribute('role','status');
 body.replaceChildren(loading);openInspector(button);
 let retryable=true;
 try{
  const response=await fetch(endpoint,{credentials:'same-origin',cache:'no-store',redirect:'error'});
  retryable=response.status>=500||response.status===429;
  if(!response.ok)throw Error('Evidence unavailable');
  const documentCopy=new DOMParser().parseFromString(await response.text(),'text/html');
  const template=documentCopy.querySelector('template[data-advisor-evidence]');
  if(!template)throw Error('Evidence unavailable');
  if(request!==inspectionRequest||!dialog.open)return;
  // An operator may have moved to Back while waiting for nested evidence.
  renderInspector(template,button,document.activeElement===backButton);
 }catch(error){
  if(request!==inspectionRequest||!dialog.open)return;
  const message=document.createElement('p');
  message.textContent=retryable?'Unable to load captured evidence. Retry this finding.':'Unable to load the exact finding. Close the inspector and reopen the worklist; the snapshot or selection may have changed.';
  message.setAttribute('role','alert');body.replaceChildren(message);
  if(retryable){
   const retry=document.createElement('button');
   retry.type='button';retry.textContent='Retry evidence';
   retry.addEventListener('click',()=>loadInspector(endpoint,button));
   body.append(retry);
   if(document.activeElement!==backButton)retry.focus({preventScroll:true});
  }
 }
}
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-inspect]');
 if(!button)return;
 if(button.dataset.inspectUrl){
  const endpoint=new URL(button.dataset.inspectUrl,location.href);
  if(endpoint.origin!==location.origin)return;
  rememberInspector(button);
  loadInspector(endpoint,button);
  return;
 }
 const template=button.nextElementSibling;
 if(!template||template.tagName!=='TEMPLATE')return;
 inspectionRequest++;
 rememberInspector(button);
 renderInspector(template,button);
});
function inspectorCanClose(){
 return dialog.dispatchEvent(new Event('workspace-inspector-before-close',{bubbles:true,cancelable:true}));
}
closeButton.addEventListener('click',()=>{if(inspectorCanClose())dialog.close();});
dialog.addEventListener('cancel',event=>{if(!inspectorCanClose())event.preventDefault();});
dialog.addEventListener('close',()=>{
 inspectionRequest++;
 document.documentElement.classList.remove('inspector-open');
 body.replaceChildren();title.textContent='';
 history.length=0;backButton.hidden=true;
 if(opener&&opener.isConnected)opener.focus({preventScroll:true});
 opener=null;
});
const theme=document.getElementById('workspace-theme');
const menu=document.getElementById('workspace-menu');
const shell=document.documentElement;
const mobile=matchMedia('(max-width: 820px)');
const sidebar=document.getElementById('workspace-sidebar');
const navClose=document.getElementById('workspace-nav-close');
const scrim=document.getElementById('workspace-nav-scrim');
const appBody=document.querySelector('.app-body');
const skipLink=document.querySelector('.skip-link');
try{if(sessionStorage.getItem('central-compact-nav')==='true')shell.classList.add('compact-nav');}catch{}
const navGroups=[...sidebar.querySelectorAll('[data-nav-group]')];
let collapsedGroups=new Set(['Engineering','Change planning','Assurance']);
if(!document.querySelector('.snapshot-picker')&&document.querySelector('.audit-start,.net-map')){
 collapsedGroups.add('Explore configuration');
}
try{const raw=sessionStorage.getItem('central-nav-groups');if(raw!==null){const stored=JSON.parse(raw);if(Array.isArray(stored))collapsedGroups=new Set(stored.filter(name=>navGroups.some(group=>group.dataset.navGroup===name)));}}catch{}
function setGroup(group,collapsed){
 group.classList.toggle('collapsed',collapsed);
 group.querySelector('.nav-group-toggle').setAttribute('aria-expanded',String(!collapsed));
}
for(const group of navGroups){
 const name=group.dataset.navGroup;
 setGroup(group,collapsedGroups.has(name)&&!group.querySelector('[aria-current=page]'));
 group.querySelector('.nav-group-toggle').addEventListener('click',()=>{
  const collapsed=!group.classList.contains('collapsed');
  setGroup(group,collapsed);
  if(collapsed)collapsedGroups.add(name);else collapsedGroups.delete(name);
  try{sessionStorage.setItem('central-nav-groups',JSON.stringify([...collapsedGroups]));}catch{}
 });
}
function scrollActiveNav(){
 const nav=sidebar.querySelector('nav'),active=nav.querySelector('[aria-current=page]');
 if(active){const a=active.getBoundingClientRect(),s=nav.getBoundingClientRect();if(a.bottom>s.bottom||a.top<s.top)nav.scrollTop+=a.top-s.top-12;}
}
function syncMenu(){
 const opened=mobile.matches&&shell.classList.contains('mobile-nav');
 menu.setAttribute('aria-expanded',String(mobile.matches?opened:!shell.classList.contains('compact-nav')));
 scrim.hidden=!opened;appBody.inert=opened;skipLink.inert=opened;
 if(opened){
  sidebar.setAttribute('role','dialog');
  sidebar.setAttribute('aria-modal','true');
  sidebar.setAttribute('aria-label','Workspace navigation');
  scrollActiveNav();
 }else{
  sidebar.removeAttribute('role');
  sidebar.removeAttribute('aria-modal');
  sidebar.removeAttribute('aria-label');
 }
}
function closeMobileNav(){
 shell.classList.remove('mobile-nav');syncMenu();menu.focus({preventScroll:true});
}
menu.addEventListener('click',()=>{
 shell.classList.toggle(mobile.matches?'mobile-nav':'compact-nav');
 if(!mobile.matches){try{sessionStorage.setItem('central-compact-nav',String(shell.classList.contains('compact-nav')));}catch{}}
 syncMenu();
 if(mobile.matches&&shell.classList.contains('mobile-nav'))navClose.focus({preventScroll:true});
});
navClose.addEventListener('click',closeMobileNav);scrim.addEventListener('click',closeMobileNav);
sidebar.addEventListener('keydown',event=>{
 if(event.key!=='Tab'||!mobile.matches||!shell.classList.contains('mobile-nav'))return;
 const controls=[...sidebar.querySelectorAll('a[href],button:not([disabled]),[tabindex]')].filter(el=>el.tabIndex>=0&&el.getClientRects().length&&getComputedStyle(el).visibility!=='hidden');
 if(!controls.length){event.preventDefault();return;}
 const first=controls[0],last=controls[controls.length-1];
 if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
 else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
});
function sidebarWillHide(target){
 return mobile.matches&&!shell.classList.contains('mobile-nav')&&sidebar.contains(target);
}
mobile.addEventListener('change',()=>{
 const returnToMenu=shell.classList.contains('mobile-nav')||sidebarWillHide(document.activeElement);
 shell.classList.remove('mobile-nav');syncMenu();
 if(returnToMenu)menu.focus({preventScroll:true});
});
syncMenu();if(!mobile.matches)scrollActiveNav();
const parentLabel=document.getElementById('workspace-parent');
const parentNav=sidebar.querySelector('a[aria-current=page]');
if(parentLabel&&parentNav){const link=document.createElement('a');link.className='breadcrumb';link.id=parentLabel.id;link.href=parentNav.getAttribute('href');link.textContent=parentLabel.textContent;link.title='Open '+parentLabel.textContent;parentLabel.replaceWith(link);}
const picker=document.querySelector('.page-intro .snapshot-picker');
if(picker)document.getElementById('snapshot-slot').append(picker);
const sources=document.querySelector('.audit-sources');
if(sources){
 // Re-activate even an unchanged hash: a user may have closed the form
 // since the previous click. No new request and no native form submission.
 function revealSource(anchor){
  if(anchor!=='#saved-snapshots'&&anchor!=='#snapshot-collection')return;
  const target=document.getElementById(anchor.slice(1));
  if(!target)return;
  // The fragment is on the focusable summary, not its details wrapper, so
  // native initial fragment navigation lands on the same control as clicks.
  if(target.tagName==='SUMMARY'&&target.parentElement?.tagName==='DETAILS')target.parentElement.open=true;
  target.focus({preventScroll:true});
  if(!target.closest('.topbar'))target.scrollIntoView({block:'start'});
 }
 document.getElementById('main-content').addEventListener('click',event=>{
  const link=event.target.closest('a[href^="#"]');
  if(link&&!event.defaultPrevented&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey){
   if(link.hash===location.hash&&(link.hash==='#snapshot-collection'||link.hash==='#saved-snapshots')){
    event.preventDefault();
    revealSource(link.hash);
   }
  }
 });
 revealSource(location.hash);
 window.addEventListener('hashchange',()=>revealSource(location.hash));
}
// Integrate existing exact-context return links with the task heading. Never
// substitute browser history or infer a destination from captured data.
const taskMain=document.getElementById('main-content');
const taskIntro=taskMain.querySelector(':scope > .page-intro');
const taskTitle=taskIntro?.querySelector('h1');
if(taskTitle){
 const returns=[...taskMain.querySelectorAll(':scope > p')].map(p=>({p,a:p.querySelector(':scope > a:only-child')}))
  .find(({p,a})=>a&&/^(Return to|Back to) /i.test(a.textContent.trim())&&p.textContent.trim()===a.textContent.trim()&&a.origin===location.origin&&a.pathname.split('/')[1]===location.pathname.split('/')[1]);
 let back=returns?.a;
 if(!back&&parentLabel&&parentNav){
  back=parentNav.cloneNode(false);back.removeAttribute('data-nav');back.removeAttribute('aria-current');back.removeAttribute('title');back.removeAttribute('aria-label');back.textContent='Return to '+parentLabel.textContent;back.dataset.parentBack='';
 }
 if(back){
  const label=back.textContent.trim();
  back.className='task-back';back.setAttribute('aria-label',label);back.title=label;
  back.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 19-7-7 7-7M5 12h14"/></svg>';
  const heading=document.createElement('div');heading.className='task-heading';taskTitle.before(heading);heading.append(back,taskTitle);
  returns?.p.remove();
 }
}
for(const menu of document.querySelectorAll('[data-saved-view-menu]')){
 menu.addEventListener('keydown',event=>{if(event.key==='Escape'&&menu.open){event.preventDefault();menu.open=false;menu.querySelector('summary').focus();}});
 document.addEventListener('pointerdown',event=>{if(menu.open&&!menu.contains(event.target))menu.open=false;});
 menu.querySelector('.saved-view-panel').addEventListener('focusin',event=>{
  if(!matchMedia('(max-height:560px)').matches)return;
  const target=event.target;
  // Some engines scroll an in-flow native focus target only partly into view.
  requestAnimationFrame(()=>{
   if(menu.open&&document.activeElement===target)target.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
  });
 });
}
const palette=document.getElementById('workspace-palette');
const query=document.getElementById('command-query');
const results=document.getElementById('command-results');
const commandButton=document.getElementById('workspace-command');
const extraCommands=document.getElementById('workspace-tool-commands');
const pages=[...document.querySelectorAll('.sidebar a[data-nav]'),...(extraCommands?extraCommands.content.querySelectorAll('a[data-nav]'):[])];
let selected=0, matching=[], paletteOpener=null;
function highlight(){
 matching.forEach((link,index)=>link.classList.toggle('selected',index===selected));
 const active=matching[selected];
 const status=document.getElementById('command-selection-status');
 status.textContent=active?(selected+1)+' of '+matching.length+': '+(active.querySelector('.command-label')?.textContent||active.textContent.trim()):'No matching tools.';
 if(active)active.scrollIntoView({block:'nearest'});
}
function renderCommands(){
 const terms=query.value.trim().toLowerCase().split(/\s+/);
 matching=pages.filter(a=>terms.every(term=>[a.dataset.nav,a.dataset.commandDescription,a.dataset.commandSearch,a.dataset.commandGroup].join(' ').toLowerCase().includes(term))).map(a=>{
  const item=a.cloneNode(true);
  item.removeAttribute('aria-current');
  item.removeAttribute('data-nav');
  item.className='command-result';item.dataset.commandKind='tool';
  const label=item.querySelector('.nav-label');
  if(label){const stack=document.createElement('span');stack.className='command-text';label.className='command-label';stack.append(label);const description=document.createElement('small');description.textContent=a.dataset.commandDescription||'';stack.append(description);item.append(stack);}
  if(a.dataset.commandGroup){const group=document.createElement('small');group.className='command-group';group.textContent=a.dataset.commandGroup;item.append(group);}
  return item;
 });
 const searchText=query.value.trim();
 const snapshotActions=[];
 if(searchText&&searchText.length<=200){
  for(const [name,label,description] of [
   ['Find devices and profiles','Search captured objects','Find matching names, identities and scopes in the selected snapshot.'],
   ['Configuration field search','Search configuration fields','Find matching captured paths and values in the selected snapshot.']
  ]){
   const source=pages.find(a=>a.dataset.nav===name);
   if(!source)continue;
   const href=source.getAttribute('href');
   const at=href.indexOf('?');
   if(at<0)continue;
   const params=new URLSearchParams(href.slice(at+1));
   if(!params.get('snapshot'))continue;
   params.set('q',searchText);
   const item=document.createElement('a');
   item.className='command-result snapshot-command';item.dataset.commandKind='snapshot';
   item.setAttribute('href',href.slice(0,at)+'?'+params.toString());
   const glyph=source.querySelector('.ui-icon');if(glyph)item.append(glyph.cloneNode(true));
   const stack=document.createElement('span');stack.className='command-text';
   const title=document.createElement('span');title.className='command-label';title.textContent=label;
   const detail=document.createElement('small');detail.textContent=description;
   stack.append(title,detail);item.append(stack);
   const type=document.createElement('small');type.className='command-group';type.textContent='Snapshot search';item.append(type);
   snapshotActions.push(item);
  }
 }
 const items=[...matching];
 if(snapshotActions.length){
  const divider=document.createElement('div');divider.className='command-section-label';divider.textContent='Search the selected snapshot';
  items.push(divider,...snapshotActions);
 }
 matching.push(...snapshotActions);
 results.replaceChildren(...items);selected=0;
 document.getElementById('command-empty').hidden=matching.length>0;
 highlight();
}
function openPalette(){
 if(palette.open||shell.classList.contains('mobile-nav')||document.querySelector('.inspector[open]'))return;
 paletteOpener=document.activeElement;query.value='';palette.showModal();query.focus();renderCommands();
}
commandButton.addEventListener('click',openPalette);
query.addEventListener('input',renderCommands);
query.addEventListener('keydown',event=>{
 if(event.key==='Escape'){event.preventDefault();event.stopPropagation();palette.close();return;}
 if(event.key==='ArrowDown'||event.key==='ArrowUp'){
  event.preventDefault();if(matching.length){selected=(selected+(event.key==='ArrowDown'?1:-1)+matching.length)%matching.length;highlight();}
 }else if(event.key==='Enter'&&matching[selected]){
  event.preventDefault();matching[selected].click();
 }
});
document.addEventListener('keydown',event=>{
 if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){
  if(shell.classList.contains('mobile-nav')||document.querySelector('.inspector[open]'))return;
  event.preventDefault();if(palette.open)palette.close();else openPalette();
 }else if(event.key==='Escape'&&!palette.open&&shell.classList.contains('mobile-nav')){
  event.preventDefault();closeMobileNav();
 }
});
palette.addEventListener('click',event=>{if(event.target===palette)palette.close();});
palette.addEventListener('close',()=>{
 if(palette.open||!paletteOpener?.isConnected)return;
 const target=sidebarWillHide(paletteOpener)?menu:paletteOpener;
 target.focus({preventScroll:true});
});
for(const launcher of document.querySelectorAll('[data-tool-launcher]')){
 const input=launcher.querySelector('[data-tool-filter]'), groups=[...launcher.querySelectorAll('[data-tool-category]')];
 let searching=false, previousOpen=new Map();
 input.addEventListener('input',()=>{
  const terms=input.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  if(terms.length&&!searching)previousOpen=new Map(groups.map(g=>[g,g.open]));
  let count=0;
  for(const group of groups){
   const cards=[...group.querySelectorAll('[data-tool-search]')];let matches=0;
   for(const card of cards){card.hidden=!terms.every(term=>card.dataset.toolSearch.toLowerCase().includes(term));if(!card.hidden)matches++;}
   group.hidden=matches===0;
   if(terms.length)group.open=matches>0;
   else if(searching)group.open=previousOpen.get(group)===true;
   group.querySelector('[data-tool-group-count]').textContent=matches+' tool'+(matches===1?'':'s');
   count+=matches;
  }
  searching=terms.length>0;
  launcher.querySelector('[data-tool-empty]').hidden=count!==0;
 });
}

function updateThemeLabel(){
 const dark=getComputedStyle(document.documentElement).colorScheme==='dark';
 theme.title=dark?'Switch to light mode':'Switch to dark mode';
 theme.setAttribute('aria-label',theme.title);
 theme.dataset.mode=dark?'dark':'light';
 theme.setAttribute('aria-pressed',String(dark));
}
theme.addEventListener('click',()=>{
 const dark=getComputedStyle(document.documentElement).colorScheme==='dark';
 document.documentElement.dataset.theme=dark?'light':'dark';
 try{sessionStorage.setItem('central-theme',document.documentElement.dataset.theme);}catch{}
 updateThemeLabel();
});
try{const saved=sessionStorage.getItem('central-theme');if(saved==='dark'||saved==='light')shell.dataset.theme=saved;}catch{}
updateThemeLabel();
for(const picker of document.querySelectorAll('.snapshot-picker, .auto-select')){
 picker.querySelector('select').addEventListener('change',()=>picker.requestSubmit());
}
for(const form of document.querySelectorAll('[data-scope-filters]')){
 const options=JSON.parse(form.dataset.scopeFilters);
 const persona=form.elements.namedItem('persona');
 persona.addEventListener('change',()=>{
  const fields=options[persona.value];
  if(!fields)return;
  for(const [name,choices] of Object.entries(fields)){
   const select=form.elements.namedItem(name);
   const previous=select.value;
   select.replaceChildren(...choices.map(([value,label])=>new Option(label,value)));
   if(choices.some(([value])=>String(value)===previous))select.value=previous;
  }
 });
}
function initGrid(grid){
 const rows=Array.from(grid.querySelectorAll(':scope > .table-scroll > table > tbody > tr'));
 const sortSlot=grid.querySelector('[data-mobile-sort-slot]');
 const tbody=grid.querySelector(':scope > .table-scroll > table > tbody');
 const orderVisiblePage=grid.hasAttribute('data-order-visible-page');
 const scroll=grid.querySelector(':scope > .table-scroll');
 const paging=grid.querySelector(':scope > .paging');
 const search=grid.querySelector(':scope > .table-toolbar [data-table-search]');
 const clear=grid.querySelector(':scope > .table-toolbar [data-clear-table-search]');
 const count=grid.querySelector(':scope > .table-toolbar [data-table-count]');
 const prev=paging.querySelector('[data-prev]'),next=paging.querySelector('[data-next]');
 const pageLabel=paging.querySelector('[data-page]'),empty=grid.querySelector(':scope > [data-table-empty]');
 const sizeControl=grid.querySelector(':scope > .table-toolbar [data-page-size]');
 const exportButton=grid.querySelector(':scope > .table-toolbar [data-export-csv]');
 // Keep only search text on this history entry; never retain selected rows,
 // plans, credentials, or state from a different snapshot or inspector.
 const worklists=[...document.querySelectorAll('main [data-paginated]')].filter(el=>!el.closest('dialog,template'));
 const worklistIndex=worklists.indexOf(grid);
 const searchKey=worklistIndex<0?null:JSON.stringify([worklistIndex,[...grid.querySelectorAll(':scope > .table-scroll > table > thead th')].map(el=>el.textContent.trim())]);
 // A refreshed Findings capture can reuse a filename and URL. Only restore
 // a saved search when the exact capture binding still matches, if present.
 const binding=document.querySelector('main [data-snapshot-binding]')?.dataset.snapshotBinding;
 const sameSearchContext=entry=>entry?.url===location.href&&entry.binding===binding;
 if(search&&searchKey!==null){
  const saved=window.history.state?.centralWorklistSearch;
  if(sameSearchContext(saved)&&typeof saved.terms?.[searchKey]==='string')search.value=saved.terms[searchKey];
 }
 function rememberSearch(){
  if(!search||searchKey===null)return;
  try{
   const state=window.history.state||{}, previous=state.centralWorklistSearch;
   const terms=sameSearchContext(previous)?{...previous.terms}:{};
   if(search.value&&search.value.length<=512)terms[searchKey]=search.value;else delete terms[searchKey];
   window.history.replaceState({...state,centralWorklistSearch:{url:location.href,binding,terms}},'');
  }catch{}
 }
 const columnLabels=[...grid.querySelectorAll(':scope > .table-scroll > table > thead th')].map(el=>el.textContent.trim()).filter(Boolean);
 const sectionHeading=grid.closest('section')?.querySelector('h2,h3')?.textContent.trim();
 const regionLabel=[sectionHeading,columnLabels.slice(0,3).join(', ')].filter(Boolean).join(': ')||'Records';
 function syncScrollRegion(){
  const style=getComputedStyle(scroll);
  const canScroll=(axis,overflow)=>['auto','scroll'].includes(overflow)&&axis>1;
  const scrollable=scroll.clientWidth>0&&scroll.clientHeight>0&&(canScroll(scroll.scrollWidth-scroll.clientWidth,style.overflowX)||canScroll(scroll.scrollHeight-scroll.clientHeight,style.overflowY));
  if(scrollable){
   scroll.setAttribute('tabindex','0');scroll.setAttribute('role','region');scroll.setAttribute('aria-label',regionLabel);
  }else{
   scroll.removeAttribute('tabindex');scroll.removeAttribute('role');scroll.removeAttribute('aria-label');
  }
 }
 grid.addEventListener('workspace-grid-resize',syncScrollRegion);
 const headers=Array.from(grid.querySelectorAll(':scope > .table-scroll > table > thead [data-sort-column]'));
 const indexed=rows.map((row,index)=>{
  const cells=Array.from(row.cells,recordText);
  // Standard rows contain only cells. Reuse their captured text for search
  // instead of traversing the row again; preserve unusual rows verbatim.
  const search=(row.childNodes.length===cells.length?cells.join(''):recordText(row)).toLowerCase();
  return {row,index,search,values:cells.map(text=>text.trim())};
 });
 const viewControl=grid.querySelector(':scope > .table-toolbar [data-table-view]');
 if(viewControl){
  const compact=viewControl.querySelector('[data-compact-table]');
  const options=viewControl.querySelector('[data-column-options]');
  const optional=[];
  const defaultHidden=new Set((grid.dataset.defaultHidden||'').split(',').filter(Boolean).map(Number));
  const fixed=new Set(['action','actions','review','evidence','select']);
  function visibility(column,show){
   const heading=headers.find(button=>Number(button.dataset.sortColumn)===column);
   if(heading)heading.closest('th').hidden=!show;
   for(const row of rows)if(row.cells[column])row.cells[column].hidden=!show;
   syncScrollRegion();
  }
  // Match table() eligibility: count all columns, including an unnamed action column.
  if(grid.querySelectorAll(':scope > .table-scroll > table > thead th').length>=4){
   for(const button of headers){
    const column=Number(button.dataset.sortColumn),label=button.textContent.trim();
    if(column===0||fixed.has(label.toLowerCase()))continue;
    const field=document.createElement('label'),check=document.createElement('input');
    check.type='checkbox';check.checked=!defaultHidden.has(column);check.dataset.columnVisibility=String(column);
    field.append(check,document.createTextNode(label));
    options.append(field);optional.push(check);
    if(!check.checked)visibility(column,false);
    check.addEventListener('change',()=>visibility(column,check.checked));
   }
  }
  compact.addEventListener('change',()=>{grid.classList.toggle('compact-table',compact.checked);syncScrollRegion();});
  viewControl.querySelector('[data-reset-table-view]').addEventListener('click',()=>{
   compact.checked=false;grid.classList.remove('compact-table');
   for(const check of optional){
    const column=Number(check.dataset.columnVisibility);
    check.checked=!defaultHidden.has(column);visibility(column,check.checked);
   }
  });
  viewControl.hidden=false;
  viewControl.addEventListener('keydown',event=>{if(event.key==='Escape'&&viewControl.open){event.stopPropagation();event.preventDefault();viewControl.open=false;viewControl.querySelector('summary').focus();}});
  viewControl.addEventListener('focusout',event=>{if(event.relatedTarget&&!viewControl.contains(event.relatedTarget))viewControl.open=false;});
 }
 const collator=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'});
 let page=0,size=30,ordered=indexed,filtered=indexed,sortColumn=-1,direction=1;
 let lastTerms=null,lastVisible=new Set(rows.filter(row=>!row.hidden));
 function update(reset=false,reorder=false){
  if(reset)page=0;
  const terms=(search?.value||'').toLowerCase().trim().split(/\s+/).filter(Boolean);
  const termKey=terms.join(' ');
  if(reorder||termKey!==lastTerms){
   filtered=terms.length?ordered.filter(record=>terms.every(term=>record.search.includes(term))):ordered;
   lastTerms=termKey;
  }
  if(exportButton)exportButton.disabled=filtered.length===0;
  if(clear)clear.hidden=!search.value;
  grid.toggleAttribute('data-filter-empty',filtered.length===0&&rows.length>0);
  const pages=Math.max(1,Math.ceil(filtered.length/size));page=Math.min(page,pages-1);
  const visible=new Set(filtered.slice(page*size,(page+1)*size).map(record=>record.row));
  grid.toggleAttribute('data-long-grid',visible.size>15);
  const initialPaging=grid.hasAttribute('data-initially-paginated');
  if(!initialPaging)scroll.scrollTop=0;
  // Change only rows entering or leaving the displayed page. Preserve DOM
  // nodes (including checkbox selections and inspector templates).
  for(const row of lastVisible)if(!visible.has(row))row.hidden=true;
  for(const row of visible)if(!lastVisible.has(row))row.hidden=false;
  if(orderVisiblePage){
   // The full index still drives filtering and CSV. Only move out-of-order
   // rows on the displayed page; hidden rows retain their controls and state.
   let following=null;
   for(const row of Array.from(visible).reverse()){
    if(following&&!(row.compareDocumentPosition(following)&Node.DOCUMENT_POSITION_FOLLOWING))tbody.insertBefore(row,following);
    following=row;
   }
  }
  lastVisible=visible;
  count.textContent=search&&terms.length?filtered.length.toLocaleString()+' of '+rows.length.toLocaleString()+' records':rows.length.toLocaleString()+(grid.hasAttribute('data-batch-grid')?(rows.length===1?' loaded record':' loaded records'):(rows.length===1?' record':' records'));pageLabel.textContent='Page '+(page+1)+' / '+pages;
  sizeControl.closest('label').hidden=filtered.length<=30;
  if(paging)paging.hidden=pages<=1;
  prev.disabled=page===0;next.disabled=page+1>=pages;empty.hidden=filtered.length!==0;
  if(initialPaging){
   // Apply the real row visibility and remove the first-paint limit before
   // a scroll write or geometry read forces layout of a large worklist.
   grid.removeAttribute('data-initially-paginated');
   scroll.scrollTop=0;
  }
  syncScrollRegion();
 }
 function applySort(){
  if(!orderVisiblePage){
   const fragment=document.createDocumentFragment();
   for(const record of ordered)fragment.append(record.row);
   tbody.append(fragment);
  }
  update(true,true);
 }
 function sortBy(column,requestedDirection){
  if(requestedDirection!==undefined){sortColumn=column;direction=requestedDirection;}
  else if(sortColumn===column)direction=-direction;else{sortColumn=column;direction=1;}
  for(const header of headers)header.closest('th').removeAttribute('aria-sort');
  headers.find(header=>Number(header.dataset.sortColumn)===column)?.closest('th').setAttribute('aria-sort',direction===1?'ascending':'descending');
  ordered=indexed.slice().sort((a,b)=>{
   const left=a.values[column]||'',right=b.values[column]||'';
   if(!left||!right)return left? -1:right?1:a.index-b.index;
   return direction*collator.compare(left,right)||a.index-b.index;
  });
  applySort();
  if(mobileSort)mobileSort.value=column+':'+direction;
 }
 for(const button of headers)button.addEventListener('click',()=>sortBy(Number(button.dataset.sortColumn)));
 let mobileSort=null;
 const sortOnMobile=grid.hasAttribute('data-mobile-sort')?rows.length>1:grid.hasAttribute('data-mobile-records')&&rows.length>8;
 if(sortOnMobile&&headers.length){
  const field=document.createElement('label');
  field.className='mobile-record-sort';
  field.textContent='Sort';
  mobileSort=document.createElement('select');
  mobileSort.setAttribute('aria-label','Sort records');
  mobileSort.append(new Option('Original order',''));
  for(const button of headers){
   const column=button.dataset.sortColumn,label=button.textContent.trim();
   mobileSort.append(new Option(label+' (ascending)',column+':1'),new Option(label+' (descending)',column+':-1'));
  }
  mobileSort.addEventListener('change',()=>{
   if(!mobileSort.value){
    sortColumn=-1;direction=1;ordered=indexed;
    for(const header of headers)header.closest('th').removeAttribute('aria-sort');
    applySort();return;
   }
   const [column,dir]=mobileSort.value.split(':').map(Number);
   sortBy(column,dir);
  });
  const toolbar=grid.querySelector(':scope > .table-toolbar');
  field.append(mobileSort);(sortSlot||toolbar).append(field);
 }
 exportButton?.addEventListener('click',()=>{
  const columns=headers.map(button=>({index:Number(button.dataset.sortColumn),label:button.textContent.trim()}));
  function csvCell(value){
   let text=String(value??'');
   // Spreadsheet programs may execute captured configuration as a formula.
   // Prefix formula-like and leading control characters as literal text.
   if(/^[\s\u0000-\u001f]*[=+\-@]/.test(text)||/^[\t\r\n]/.test(text))text="'"+text;
   return '"'+text.replaceAll('"','""')+'"';
  }
  const records=[columns.map(c=>c.label),...filtered.map(record=>columns.map(c=>record.values[c.index]??''))];
  const content='\uFEFF'+records.map(row=>row.map(csvCell).join(',')).join('\r\n');
  const link=document.createElement('a');
  const objectUrl=URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8'}));
  // Use task and schema labels only, not captured row values, search text or snapshot names.
  const slug=value=>String(value||'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'').slice(0,48).replace(/-+$/,'');
  const route=(/^https?:$/.test(location.protocol)&&slug(location.pathname.split('/').filter(Boolean).pop()))||'worklist';
  const params=new URLSearchParams(location.search);
  const mode=slug(params.get('mode')||params.get('workflow'));
  const schema=slug(columnLabels.slice(0,3).join(' '));
  const scope=grid.hasAttribute('data-batch-grid')?'batch':'filtered';
  const ordinal=worklistIndex>=0&&worklists.length>1?String(worklistIndex+1):'';
  link.href=objectUrl;link.download=['central',route,mode,schema,ordinal,scope].filter(Boolean).join('-')+'.csv';link.click();
  setTimeout(()=>URL.revokeObjectURL(objectUrl),1000);
 });
 sizeControl.addEventListener('change',()=>{size=Number(sizeControl.value);update(true);});
 function clearSearch(){search.value='';rememberSearch();update(true);search.focus();}
 if(search&&clear){
  search.addEventListener('input',()=>{rememberSearch();update(true);});clear.addEventListener('click',clearSearch);
  search.addEventListener('keydown',event=>{if(event.key==='Escape'&&search.value){event.preventDefault();event.stopPropagation();clearSearch();}});
 }
 function turnPage(button,step){
  const hadFocus=document.activeElement===button;
  page+=step;update();
  // The endpoint button is now disabled. Keep keyboard users at this pager;
  // do not move focus to the opposite action, which a held Enter could invoke.
  if(hadFocus&&button.disabled)pageLabel.focus();
 }
 prev.addEventListener('click',()=>turnPage(prev,-1));
 next.addEventListener('click',()=>turnPage(next,1));update();
}
// Preserve the original table DOM for sorting, search, CSV and exact inspectors.
 // Genuine nested/matrix tables retain horizontal scrolling.
let recordGridNumber=0;
for(const grid of document.querySelectorAll('main [data-record-worklist]')){
 const table=grid.querySelector(':scope > .table-scroll > table');
 if(!table||table.querySelector('td table'))continue;
 const columns=[...table.querySelectorAll(':scope > thead > tr > th')];
 const rows=[...table.querySelectorAll(':scope > tbody > tr')];
 if(columns.length<(table.classList.contains('assignment-matrix')?2:3)||rows.some(row=>row.cells.length!==columns.length||[...row.cells].some(cell=>cell.colSpan!==1)))continue;
 const labels=columns.map(cell=>cell.textContent.trim());
 const primary=labels.findIndex(label=>label&&label.toLowerCase()!=='select');
 if(primary<0)continue;
 grid.setAttribute('data-mobile-records','');
 table.setAttribute('role','table');
 const heading=grid.closest('section')?.querySelector('h2,h3')?.textContent.trim();
 table.setAttribute('aria-label',heading||labels.filter(Boolean).slice(0,3).join(', ')||'Records');
 const prefix='workspace-record-'+(++recordGridNumber)+'-';
 columns.forEach((column,index)=>{
  column.id=prefix+index;
  if(!labels[index])column.setAttribute('aria-label','Actions');
 });
 table.tHead?.setAttribute('role','rowgroup');
 for(const body of table.tBodies)body.setAttribute('role','rowgroup');
 for(const row of table.rows){
  row.setAttribute('role','row');
  for(const cell of row.cells){
   cell.setAttribute('role',cell.tagName==='TH'?'columnheader':'cell');
   if(cell.tagName!=='TD')continue;
   const index=cell.cellIndex,label=labels[index];
   cell.setAttribute('headers',columns[index].id);
   if(index===primary)cell.dataset.recordPrimary='';
   else if(index===0&&(!label||label.toLowerCase()==='select'))cell.dataset.recordSelect='';
   else if(!table.classList.contains('assignment-matrix')&&index===labels.length-1&&(!label||/^(action|actions|review|evidence)$/i.test(label)))cell.dataset.recordAction='';
   else if(label){
    cell.dataset.recordLabel=label;
    const caption=document.createElement('span');
    caption.className='record-label';caption.setAttribute('aria-hidden','true');
    // Keep visual labels out of textContent, which drives sorting/search/CSV.
    caption.dataset.label=label;cell.prepend(caption);
   }
  }
 }
}
for(const grid of document.querySelectorAll('[data-paginated]'))initGrid(grid);
function syncStaticMatrixRegions(){
 for(const table of document.querySelectorAll('table.assignment-matrix')){
  const scroll=table.closest('.table-scroll');
  if(!scroll)continue;
  const scrollable=scroll.clientWidth>0&&scroll.clientHeight>0&&scroll.scrollWidth-scroll.clientWidth>1&&['auto','scroll'].includes(getComputedStyle(scroll).overflowX);
  if(scrollable){
   scroll.setAttribute('tabindex','0');scroll.setAttribute('role','region');scroll.setAttribute('aria-label','Profile by device evidence matrix');
  }else{
   scroll.removeAttribute('tabindex');scroll.removeAttribute('role');scroll.removeAttribute('aria-label');
  }
 }
}
const recordMedia=matchMedia('screen and (max-width:820px)');
const findingsWorklist=document.getElementById('optimization-worklist');
function syncRecordHeaderFocus(){
 // Findings can switch to cards when the sidebar changes width without a viewport resize.
 const findingsHead=findingsWorklist?.querySelector('#bulk-review-table thead');
 const findingsCards=findingsHead&&getComputedStyle(findingsHead).position==='absolute';
 for(const button of document.querySelectorAll('main :is([data-mobile-records],[data-mobile-sort]) > .table-scroll > table > thead button')){
  if(findingsHead?.contains(button)?findingsCards:recordMedia.matches)button.tabIndex=-1;
  else button.removeAttribute('tabindex');
 }
 // Do not strand an already-focused table sort button in the clipped header.
 if(findingsCards&&findingsHead.contains(document.activeElement)){
  const visibleSort=findingsWorklist.querySelector('.mobile-record-sort select')||findingsWorklist.querySelector('.assessment-filters select');
  visibleSort?.focus();
 }
}
syncRecordHeaderFocus();
recordMedia.addEventListener('change',syncRecordHeaderFocus);
if(findingsWorklist&&typeof ResizeObserver==='function')new ResizeObserver(syncRecordHeaderFocus).observe(findingsWorklist);
function syncWorklistRegions(){
 for(const grid of document.querySelectorAll('[data-paginated]'))grid.dispatchEvent(new Event('workspace-grid-resize'));
 syncStaticMatrixRegions();
}
syncStaticMatrixRegions();
window.addEventListener('resize',syncWorklistRegions);
// Keep real native select controls (including their keyboard and touch pickers).
// Mirror only values that cannot fit their control, at any viewport width.
const selectValueQuery='main :is(.filter-bar,.scenario-form,.collection-nav,.audit-editor,.connection-fields) label > select, #workspace-inspector-body .filter-bar label > select';
const selectMeasure=document.createElement('canvas').getContext('2d');
const selectWidths=new WeakMap();
const selectResize=typeof ResizeObserver==='function'?new ResizeObserver(entries=>{
 const updates=[];
 for(const entry of entries){
  const wrapper=entry.target,width=wrapper.clientWidth;
  if(selectWidths.get(wrapper)===width)continue;
  selectWidths.set(wrapper,width);
  const select=wrapper.querySelector(':scope > select');
  if(select)updates.push(select);
 }
 // The wrapped label can change the observed wrapper's height. Do not write
 // layout during ResizeObserver delivery (WebKit reports an observer loop).
 if(updates.length)requestAnimationFrame(()=>{
  for(const select of updates)if(select.isConnected)syncSelectValue(select);
 });
}):null;
function syncSelectValue(select){
 const wrapper=select.parentElement;
 if(!wrapper?.classList.contains('select-value-shell'))return;
 const display=wrapper.querySelector('.select-value-display');
 const value=select.selectedOptions[0]?.label||'';
 const style=getComputedStyle(select);
 if(!wrapper.clientWidth||!selectMeasure){
  wrapper.removeAttribute('data-wrapped-value');return;
 }
 selectMeasure.font=style.fontWeight+' '+style.fontSize+' '+style.fontFamily;
 const available=wrapper.clientWidth-parseFloat(style.paddingLeft||0)-Math.max(28,parseFloat(style.paddingRight||0))-4;
 const wrap=selectMeasure.measureText(value).width>Math.max(0,available);
 display.textContent=value;
 display.style.fontFamily=style.fontFamily;
 display.style.fontSize=style.fontSize;
 display.style.fontWeight=style.fontWeight;
 wrapper.toggleAttribute('data-wrapped-value',wrap);
}
function initReadableSelects(){
 for(const select of document.querySelectorAll(selectValueQuery)){
  if(select.multiple||select.size>1)continue;
  const wrapper=document.createElement('span');wrapper.className='select-value-shell';
  const display=document.createElement('span');display.className='select-value-display';display.setAttribute('aria-hidden','true');
  select.before(wrapper);wrapper.append(select,display);
  selectResize?.observe(wrapper);
  select.addEventListener('change',()=>syncSelectValue(select));
  new MutationObserver(()=>syncSelectValue(select)).observe(select,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['selected','label']});
 }
 for(const select of document.querySelectorAll('.select-value-shell > select'))syncSelectValue(select);
}
initReadableSelects();
document.fonts?.ready.then(initReadableSelects);
window.addEventListener('resize',initReadableSelects);
window.addEventListener('pageshow',initReadableSelects);
document.addEventListener('workspace-inspector-loaded',initReadableSelects);
document.addEventListener('workspace-controls-added',initReadableSelects);
document.addEventListener('reset',()=>requestAnimationFrame(initReadableSelects));
document.addEventListener('toggle',event=>{if(event.target instanceof HTMLDetailsElement)initReadableSelects();},true);
document.addEventListener('workspace-inspector-loaded',syncWorklistRegions);
document.addEventListener('toggle',event=>{
 if(event.target instanceof HTMLDetailsElement)for(const grid of event.target.querySelectorAll('[data-paginated]'))grid.dispatchEvent(new Event('workspace-grid-resize'));
},true);
for(const list of document.querySelectorAll('[data-choice-list]')){
 const search=list.querySelector('[data-choice-search]'),selected=list.querySelector('[data-choice-selected]');
 if(!search||!selected)continue;
 const groups=[...list.querySelectorAll('[data-choice-group]')];
 const entries=groups.map(group=>({group,rows:[...group.querySelectorAll('[data-choice-row]')].map(row=>({
  row,check:row.querySelector('input'),text:(group.querySelector('h3').textContent+' '+row.textContent+' '+row.querySelector('input').getAttribute('aria-label')).toLowerCase()
 }))}));
 function update(){
  const terms=search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);let count=0;
  for(const {group,rows} of entries){
   let shown=0;
   for(const {row,check,text} of rows){row.hidden=!(terms.every(term=>text.includes(term))&&(!selected.checked||check.checked));if(!row.hidden)shown++;}
   group.hidden=!shown;count+=shown;
  }
  list.querySelector('[data-choice-empty]').hidden=!!count;
 }
 search.addEventListener('input',update);selected.addEventListener('change',update);
 list.addEventListener('change',update);
 // Selection state can also be changed by the exact-ID fields or a device
 // function reset outside this picker. A form-level listener runs afterwards.
 list.closest('form')?.addEventListener('input',update);
 list.closest('form')?.addEventListener('change',update);
 update();
}
const main=document.getElementById('main-content');
for(const form of document.querySelectorAll('[data-placement-form]')){
 const results=main.querySelector('[data-placement-results]');
 if(!results)continue;
 function selection(){
  const data=new FormData(form);
  const normalize=(name,parse)=>{try{return JSON.stringify(parse(data.get(name)||''));}catch{return String(data.get(name)||'');}};
  return JSON.stringify([data.get('persona'),data.get('module'),data.get('identity'),
   normalize('profiles',value=>JSON.parse(value||'[]').map(row=>JSON.stringify(row)).sort()),
   normalize('scope_ids',value=>value.split(',').map(x=>x.trim()).filter(Boolean).sort())]);
 }
 const original=selection(),notice=document.createElement('p');
 notice.className='placement-feedback';notice.setAttribute('role','status');notice.hidden=true;
 notice.textContent='Selection changed. Review the current selection to show updated evidence.';
 (form.closest('[data-placement-editor]')||form).after(notice);
 function update(){
  const changed=selection()!==original;
  if(results.hidden===changed)return;
  results.hidden=changed;notice.hidden=!changed;initSectionIndex();
 }
 form.addEventListener('input',update);form.addEventListener('change',update);
}
function revealPageAnchor(){
 if(!main.querySelector('[data-page-section-nav], [data-no-section-index]')||!location.hash)return;
 let id;
 try{id=decodeURIComponent(location.hash.slice(1));}catch{return;}
 const target=document.getElementById(id);
 if(!target||!main.contains(target))return;
 let changed=false;
 for(let parent=target;parent&&parent!==main;parent=parent.parentElement){
  if(parent.tagName==='DETAILS'&&!parent.open){parent.open=true;changed=true;}
 }
 if(changed)target.scrollIntoView({block:'start',behavior:'instant'});
}
window.addEventListener('hashchange',revealPageAnchor);
revealPageAnchor();
function initSectionIndex(){
 if(main.querySelector('[data-page-section-nav], [data-no-section-index]'))return;
 const previous=main.querySelector(':scope > .section-index');
 const wasOpen=previous?previous.open:false;
 if(previous)previous.remove();
 const sections=[...main.querySelectorAll(':scope > section, :scope > div > section')].filter(section=>!section.closest('[hidden]')&&section.getClientRects().length);
 const entries=sections.map(section=>({section,heading:[...section.querySelectorAll('h2')].find(h=>h.closest('section')===section)})).filter(item=>item.heading&&item.heading.textContent.trim());
 if(entries.length<3)return;
 const index=document.createElement('details');index.className='section-index';index.open=wasOpen;
 const summary=document.createElement('summary');summary.textContent='Jump to section ('+entries.length+')';
 const links=document.createElement('nav');links.className='section-index-links';links.setAttribute('aria-label','Page sections');
 const jump=(item,button)=>{
  for(const other of links.querySelectorAll('[aria-current]'))other.removeAttribute('aria-current');
  button.setAttribute('aria-current','location');
  item.section.dataset.sectionAnchor='true';
  item.heading.tabIndex=-1;item.heading.focus({preventScroll:true});
  item.section.scrollIntoView({block:'start',behavior:'instant'});
 };
 for(const item of entries){
  const button=document.createElement('button');button.type='button';button.textContent=item.heading.textContent.trim();
  button.addEventListener('click',()=>jump(item,button));links.append(button);
 }
 const top=document.createElement('button');top.type='button';top.textContent='Back to top';top.className='section-top';
 top.addEventListener('click',()=>{for(const other of links.querySelectorAll('[aria-current]'))other.removeAttribute('aria-current');summary.focus({preventScroll:true});window.scrollTo({top:0,behavior:'instant'});});
 links.append(top);index.append(summary,links);
 const intro=main.querySelector(':scope > .page-intro');if(intro)intro.after(index);else main.prepend(index);
}
initSectionIndex();
for(const tabs of document.querySelectorAll('[data-tabs]')){
 const buttons=Array.from(tabs.querySelectorAll('[data-tab]'));
 const panels=Array.from(document.querySelectorAll('[data-panel]')).filter(p=>p.dataset.group===tabs.dataset.tabs);
 function select(name){for(const button of buttons)button.setAttribute('aria-selected',String(button.dataset.tab===name));
  for(const panel of panels)panel.hidden=panel.dataset.panel!==name;initSectionIndex();}
 for(const button of buttons)button.addEventListener('click',()=>select(button.dataset.tab));
 if(buttons.length)select(buttons[0].dataset.tab);
}
})();
"""
