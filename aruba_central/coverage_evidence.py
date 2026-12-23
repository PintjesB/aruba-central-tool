"""Load large coverage response bodies only when a captured record is selected."""
from .workspace_ui import e, page, intro, raw, property_table
from .workspace_views import url

KINDS = {"health": ("Configuration health summary", "coverage-health"),
         "health-pages": ("Original health summary responses", "coverage-health"),
         "hierarchy": ("Captured hierarchy response", "coverage-hierarchy"),
         "assignment": ("Captured assignment response", "coverage-hierarchy")}


def evidence_link(root, snapshot, binding, kind, index, label):
    return f'<a href="{url(root, "coverage", snapshot=snapshot, evidence_kind=kind, evidence_index=index, binding=binding)}">{e(label)}</a>'


def health_records(bundle):
    """Keep all observed rows for exact serials; never select a duplicate arbitrarily."""
    from collections import defaultdict
    from .central_tool import health_serial
    health=bundle.get("configuration_health") or {}
    summary=defaultdict(list)
    inventory=defaultdict(list)
    for row in health.get("devices",[]):
        serial=health_serial(row)
        if serial:summary[serial].append(row)
    for record in bundle.get("inventory",[]):
        if not isinstance(record,dict):continue
        row=record.get("inventory")
        serial=health_serial(row)
        if serial:inventory[serial].append(row)
    issues=health.get("active_issues",{})
    rows=[]
    for serial in sorted(set(summary)|set(inventory)|set(issues)):
        summaries=summary.get(serial,[])
        inventories=inventory.get(serial,[])
        issue=issues.get(serial,{})
        raw=issue.get("raw")
        explicit=isinstance(raw,dict) and any(k in raw for k in ("serial","serialNumber"))
        identity=health_serial(raw)
        issue_state=("not_collected" if not issue else issue.get("status","not_collected"))
        if issue_state=="response_received":
            issue_state=("identity_conflict" if explicit and identity!=serial else
                         "identity_observed" if identity==serial else
                         "request_scope_only" if isinstance(raw,dict) else "schema_unqualified")
        rows.append({"serial":serial,"summaries":summaries,
                     "summary_state":"ambiguous" if len(summaries)>1 else "observed" if summaries else "not_collected",
                     "inventory_state":"ambiguous" if len(inventories)>1 else "observed" if inventories else "not_collected",
                     "inventory_label":inventories[0].get("deviceName") if len(inventories)==1 else None,
                     "active_issue_response":issue,"issue_identity_state":issue_state})
    return rows

def evidence_record(bundle, kind, index):
    if kind not in KINDS or type(index) is not int or index < 0:
        raise ValueError("Invalid coverage evidence selector")
    health = bundle.get("configuration_health") or {}
    if kind == "health-pages":
        records = [health.get("summary_pages", [])] if health else []
    elif kind == "health":
        records=health_records(bundle) if health else []
    elif kind == "hierarchy":
        records = (bundle.get("scope_hierarchy_evidence") or {}).get("records", [])
    else:
        records = (bundle.get("keyed_assignment_details") or {}).get("records", [])
    if index >= len(records):
        raise ValueError("Unknown coverage evidence record")
    return records[index]


def evidence_view(workspace, query, root, name, bundle, picker, binding):
    kind = query.get("evidence_kind")
    if query.get("binding") != binding or kind not in KINDS:
        raise ValueError("Coverage evidence or snapshot changed; reopen the coverage page")
    try:
        index = int(query.get("evidence_index", ""))
    except (TypeError, ValueError):
        raise ValueError("Invalid coverage evidence selector") from None
    record = evidence_record(bundle, kind, index)
    title, anchor = KINDS[kind]
    body = intro(title, "Exact captured evidence. This does not establish complete API coverage.", picker,
                 lead="See exactly what Central returned for this read.")
    body += f'<p><a href="{url(root, "coverage", snapshot=name)}#{anchor}">Back to coverage section</a></p>'
    body += '<section><h2>Complete captured response</h2>' + raw(record, title) + '</section>'
    return page("Module coverage", body, workspace.nav(name))
