"""Private log worklist. Central decisions bind to one snapshot, local decisions expire."""

import json
from urllib.parse import urlencode

from .central_tool import health_serial
from .config_app import audit_files
from .log_review import PRIORITIES, RULES, health_tasks
from .operations_view import EXPORT_SCRIPT, Download, Redirect, hidden
from .review_dispositions import (
    digest,
    read_database_dispositions,
    save_disposition,
    snapshot_binding,
)
from .workspace_ui import badge, e, intro, metrics, page, snapshot_picker, table, tr
from .workspace_views import url

TITLE = "Log tasks"
STATES = {"open": "Open", "investigate": "In progress", "deferred": "Deferred", "reviewed": "Done"}
CSS = """
.log-actions,.log-filter{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.log-filter{align-items:flex-end;margin-bottom:16px}
.log-filter label,.log-edit,.log-edit label{display:grid;gap:6px;min-width:0}
.log-edit{margin:12px 0;gap:12px}
.log-edit input,.log-edit select,.log-filter input{width:100%;min-width:0}
.log-list td{overflow-wrap:anywhere;white-space:normal;vertical-align:top}
.log-list details{min-width:min(140px,100%)}.log-list summary{cursor:pointer}
.log-list small{display:block;margin:4px 0;overflow-wrap:anywhere}
.log-list td small,.log-edit label{color:var(--text)}
.log-list td a{text-decoration:underline;text-underline-offset:3px}
.log-list .log-action{max-width:48ch;min-width:180px}
.log-list .log-action strong{display:block;margin-bottom:6px}
.log-list .log-actions{margin:12px 0}
@media(max-width:760px){
#tasks .data-grid[data-mobile-records] td{grid-column:1/-1}
.log-list .log-action{min-width:0}
.log-edit button{text-align:center}
}
@media(max-width:600px){
.log-list .overview-metrics{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.log-list .metric-card{padding:9px}.log-list .metric-card small{display:none}
.log-filter label:first-of-type{width:100%}
.log-filter label:last-of-type{flex:1}
}
"""


def collect_tasks(workspace, local, name):
    names = {}
    if local:
        if local == "sample":
            from .local_network_view import example

            report, notes = example(), {}
        else:
            report, notes = workspace.local_network.log_state(local)
        coverage, tasks = [], []
        for device in report["devices"]:
            names[device["ip"]] = device.get("name")
            logs = device.get("logs", {})
            status = logs.get("status", "Unavailable")
            if status == "Unavailable" and device.get("error"):
                status += " · " + device["error"]
            coverage.append((device["ip"], status, logs.get("checked", 0)))
            tasks.extend(logs.get("tasks", []))
        title = "Sample data" if local == "sample" else f"{report['method']} · {report['finished']}"
        binding = local
    else:
        bundle = workspace.reviewed_snapshot(name)
        binding = snapshot_binding(workspace, name, bundle)
        events = bundle.get("network_events") or {}
        title = (
            f"Central · {events.get('start')} to {events.get('end')}"
            if events
            else "Refresh from Overview to capture Central events. Only saved deployment evidence is available."
        )
        coverage = [
            (
                f"Site {s['site']}",
                s["status"] + (f" · {s['skipped']} skipped" if s["skipped"] else ""),
                s["checked"],
            )
            for s in events.get("sites", [])
        ]
        for field, label in (
            ("unscoped", "devices without unique site and serial"),
            ("omitted_sites", "sites over limit"),
        ):
            if events.get(field):
                coverage.append((f"{events[field]} {label}", "Unavailable", 0))
        if not coverage:
            coverage.append(("Central events", "Unavailable", 0))
        persona = events.get("persona")
        for record in bundle.get("inventory", []):
            if not isinstance(record, dict) or (persona and record.get("identity", {}).get("persona") != persona):
                continue
            device = record.get("inventory")
            serial = health_serial(device)
            if serial:
                names[serial] = None if serial in names else device.get("deviceName")
        health = health_tasks(bundle)
        if persona:
            title += f" · {persona}"
            health = [task for task in health if task["device"] in names]
        tasks = [*events.get("tasks", []), *health]
    ordered = sorted(tasks, key=lambda t: (t["priority"], -t["count"], t["device"]))
    keyed = {digest(["log-task", binding, task]): task for task in ordered}
    if not local:
        notes = read_database_dispositions(workspace.directory, keyed)
    rows = []
    for key, task in keyed.items():
        saved = notes.get(key, {})
        _, label, action = RULES[task["category"]]
        label_name = names.get(task["device"])
        rows.append(
            dict(
                task,
                name=label_name if isinstance(label_name, str) else "",
                key=key,
                title=label,
                action=action,
                state=saved.get("state", "open"),
                note=saved.get("note", ""),
            )
        )
    return title, coverage, rows


def options(items, selected):
    return "".join(
        f'<option value="{e(key)}"{" selected" if key == selected else ""}>{e(label)}</option>'
        for key, label in items.items()
    )


def render_expired_tasks(workspace, query):
    """Render recovery only: neither the expired report nor its replacement."""
    root = "/" + workspace.token + "/"
    snapshot = query.get("return_snapshot", "")
    if not any(path.name == snapshot for path in audit_files(workspace.directory)):
        snapshot = ""
    map_url = url(root, "local-network", snapshot=snapshot) if snapshot else root + "local-network"
    body = intro(TITLE) + (
        '<section><p class="note" role="alert">These local log tasks are no longer available. '
        'Only the latest local collection is kept.</p>'
        f'<p><a href="{map_url}">Open Local network</a></p>'
    )
    if snapshot:
        body += f'<p><a href="{url(root, "log-tasks", snapshot=snapshot)}">Return to Central snapshot</a></p>'
    return page(TITLE, body + "</section>", workspace.nav(snapshot, local_context=True), CSS)


def render_tasks(workspace, query):
    root = "/" + workspace.token + "/"
    files = audit_files(workspace.directory)
    report = workspace.local_network.state()["report"]
    local = query.get("local", "")
    if not local and not files and report:
        local = report["id"]
    name = "" if local else query.get("snapshot", files[0].name if files else "")
    source = {"local": local} if local else {"snapshot": name}
    # The Central return selection is navigation only, not the log evidence source.
    return_snapshot = query.get("return_snapshot", "") if local else ""
    return_context = {"return_snapshot": return_snapshot} if return_snapshot else {}
    central_context = {"snapshot": return_snapshot} if return_snapshot else {}
    navigation = {**source, **return_context}
    map_context = ({"example": "1"} if local == "sample" else {"capture": local}) if local else {}
    picker = snapshot_picker(root, "log-tasks", files, name) if name else ""
    body = intro(TITLE, "Review errors and warnings, check the evidence and track follow-up.", action=picker)
    body += '<div class="log-list"><div class="log-actions">'
    if local and files:
        central_url = url(root, "log-tasks", **central_context) if central_context else root + "log-tasks"
        body += f'<a class="button quiet" href="{central_url}">Central snapshot</a>'
    if report and local != report["id"]:
        body += (
            f'<a class="button quiet" href="{url(root, "log-tasks", local=report["id"], **return_context)}">Latest local logs</a>'
        )
    back = url(root, "local-network", **map_context, **central_context) if local else root + "local-network"
    body += (
        f'<a class="button quiet" href="{back}">{"View network map" if local else "Read local devices"}</a></div>'
    )
    if not name and not local:
        body += (
            f'<section><h2>No collection yet</h2><p>Collect a snapshot from <a href="{root}">Overview</a> '
            f'or read local devices. <a href="{root}log-tasks?local=sample">Explore sample tasks</a></p></section>'
        )
        return page(TITLE, body + "</div>", workspace.nav(), CSS)
    title, coverage, rows = collect_tasks(workspace, local, name)
    if "download" in query:
        return Download(
            json.dumps({"source": source, "collection": title, "coverage": coverage, "tasks": rows}, indent=2),
            "private-log-tasks.json",
            "application/json; charset=utf-8",
        )
    gaps = sum(status not in ("Sampled", "Observed") for _, status, _ in coverage)
    active = [r for r in rows if r["state"] != "reviewed"]
    body += f'<p class="muted">{e(title)}</p>'
    body += metrics(
        [
            ("Unfinished", len(active), "Includes deferred tasks"),
            ("Critical", sum(t["priority"] == 0 for t in active), "Unfinished critical tasks"),
            ("Events read", sum(n for _, _, n in coverage), "Excludes deployment health"),
        ]
    )
    hint = (
        "Verify command access or use SSH if the syslog MIB is unavailable."
        if local
        else "Check site assignments and event read permissions. Review skipped events and site limits in Central."
    )
    caption = "1 gap" if gaps == 1 else f"{gaps} gaps"
    body += (
        f"<section><details{' open' if gaps and not rows else ''}><summary>Log coverage · {caption}</summary>"
        "<p>Only captured records are checked. Missing logs and empty samples cannot establish device health.</p>"
        + (f'<p class="note">{hint}</p>' if gaps else "")
        + table(
            ("Source", "Log access", "Events read"),
            [tr(e(s), e(status), e(n)) for s, status, n in coverage],
            mobile_records=True,
            search=len(coverage) > 10,
            export_csv=False,
        )
        + "</details></section>"
    )
    state, search = query.get("state", ""), query.get("q", "")[:100]
    visible = [
        r
        for r in rows
        if (not state or r["state"] == state)
        and search.casefold()
        in " ".join(str(r[k]) for k in ("device", "name", "title", "port", "code", "source", "note")).casefold()
    ]
    start = min(max(0, int(query.get("offset", "0"))), max(0, (len(visible) - 1) // 50 * 50))
    message = (
        "Read-only example."
        if local == "sample"
        else "Notes expire with this local result."
        if local
        else "Progress is saved privately for this snapshot."
    )
    body += (
        f'<section id="tasks"><div class="section-head"><h2>Tasks ({len(visible)})</h2>'
        f'<a data-private-export download="private-log-tasks.json" href="{url(root, "log-tasks", **source, download="1")}">Download all tasks as JSON</a></div>'
        f"<p>{message} Confirm recovery with a fresh read. Marking a task done makes no device changes.</p>"
        f'<form class="log-filter" action="{root}log-tasks" method="get">{hidden(**navigation)}'
        f'<label>Search tasks<input type="search" name="q" maxlength="100" placeholder="Device, issue or port" value="{e(search)}"></label>'
        f'<label>Status<select name="state">{options({"": "All statuses", **STATES}, state)}</select></label>'
        "<button>Filter</button></form>"
    )
    items = []
    for task in visible[start : start + 50]:
        key, priority = task["key"], task["priority"]
        context = f"Port {e(task['port'])}" if task["port"] else ""
        code = f" · {e(task['code'])}" if task["code"] else ""
        count = task["count"]
        evidence = (
            f"<details><summary>{e(count)} {'record' if count == 1 else 'records'}</summary>"
            + "".join(f"<small>{e(ref)}</small>" for ref in task["references"])
            + "</details>"
        )
        edit = badge(STATES[task["state"]], "good" if task["state"] == "reviewed" else "neutral")
        if local != "sample":
            edit += (
                f'<details><summary>Edit task</summary><form method="post" class="log-edit" action="{root}log-tasks">'
                + hidden(csrf=workspace.csrf, **navigation, key=key, offset=start, q=search, previous=state)
                + f'<label>Status<select name="state">{options(STATES, task["state"])}</select></label>'
                f'<label>Work note<input name="note" maxlength="500" value="{e(task["note"])}"></label>'
                "<button>Save task</button></form></details>"
            )
        device = e(task["device"])
        if local:
            idx = next(i for i, (ip, _, _) in enumerate(coverage) if ip == task["device"])
            device = f'<a href="{url(root, "local-network", **map_context, **central_context, focus=idx)}#network-map">{device}</a>'
        items.append(
            tr(
                badge(PRIORITIES[priority], "warn" if priority < 2 else "neutral")
                + f"<small>{e(task['name'])}</small><small>{device}</small><small>{context}</small>",
                f'<div class="log-action"><strong>{e(task["title"])}</strong>{e(task["action"])}</div>',
                f"{e(task['source'])}{code}{evidence}",
                edit + f"<small>{e(task['note'])}</small>",
            )
        )
    if items:
        body += table(("Priority and device", "Next steps", "Evidence", "Progress"), items, mobile_records=True)
    else:
        body += "<p>No matching tasks. Check filters and log coverage.</p>"
    for offset, label in ((start - 50, "Previous 50"), (start + 50, "Next 50")):
        if 0 <= offset < len(visible):
            body += f'<a class="button quiet" href="{url(root, "log-tasks", **navigation, state=state, q=search, offset=offset)}#tasks">{label}</a>'
    return page(TITLE, body + "</section></div>" + EXPORT_SCRIPT, workspace.nav(name), CSS)


def post_task(workspace, form):
    local, name = form.get("local", ""), form.get("snapshot", "")
    form = dict(form)
    return_snapshot = form.pop("return_snapshot", "") if local else ""
    if (
        local == "sample"
        or not (local or name)
        or set(form) != {"local" if local else "snapshot", "key", "state", "note", "offset", "q", "previous"}
        or form["state"] not in STATES
        or form["previous"] not in ("", *STATES)
        or len(form["note"]) > 500
        or any(ord(c) < 32 for c in form["note"])
        or len(form["q"]) > 100
        or not form["offset"].isascii()
        or not form["offset"].isdigit()
    ):
        raise ValueError("Invalid log task update.")
    _, _, rows = collect_tasks(workspace, local, name)
    key = form["key"]
    if not any(row["key"] == key for row in rows):
        raise ValueError("Reopen log tasks. This collection has changed.")
    if local:
        workspace.local_network.update_note(local, key, form["state"], form["note"])
    else:
        save_disposition(workspace.directory, key, form["state"], form["note"])
    source = {"local": local} if local else {"snapshot": name}
    navigation = dict(source, return_snapshot=return_snapshot) if return_snapshot else source
    params = urlencode(dict(navigation, state=form["previous"], q=form["q"], offset=form["offset"]))
    return Redirect("/" + workspace.token + "/log-tasks?" + params + "#tasks")
