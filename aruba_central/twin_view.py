"""Token-scoped, offline network views and explicit one-client troubleshooting."""

import json
from importlib.util import find_spec
from urllib.parse import urlencode

from . import network_twin as twin
from . import twin_history as history
from .central_tool import Central, regional_base
from .config_app import audit_files
from .network_telemetry import COUNTERS
from .operations_view import EXPORT_SCRIPT, Download, Redirect, hidden
from .twin_analysis import rollback, sample_model, trace, wireless
from .twin_maps import export_map, layout
from .twin_reports import render, settings, site_scores
from .workspace_ui import e, intro, metrics, page, table, tr
from .workspace_views import url

TITLE = "Network twin"
ROUTE = "network-twin"
TABS = {
    "map": "Map",
    "incident": "Incidents",
    "health": "Health",
    "wifi": "Wireless",
    "history": "History",
    "change": "Changes",
    "client": "Client trace",
}
MONITORING_TABS = frozenset(("map", "health", "wifi", "incident"))
CSS = """
.tw-sources{margin:8px 0 14px}.tw-sources summary{font-weight:600;color:var(--accent)}
.tw-sources form{margin:0;max-width:100%}.tw-sources .tw-controls{align-items:center}
.tw-controls,.tw-tabs{display:flex;align-items:end;gap:10px;flex-wrap:wrap;margin:12px 0}
.tw-controls label{display:grid;gap:6px;max-width:100%;min-width:0}
.tw-controls :is(input,select){max-width:100%;width:100%;min-width:0}
.tw-controls .tw-check{display:flex;align-items:center}.tw-check input{width:auto}
.tw-tabs{border-bottom:1px solid var(--line);gap:4px}
.tw-tabs a{padding:10px 12px;border-bottom:3px solid transparent;color:var(--text);font-weight:600}
.tw-tabs a[aria-current]{background:var(--soft);border-color:var(--accent);border-radius:8px 8px 0 0}
.tw-canvas{overflow:auto;max-height:510px;border-radius:12px;border:1px solid var(--line);background:#f3f7f8}
.tw-canvas svg{display:block;max-width:none;margin:auto}
.tw-wrap{overflow-wrap:anywhere}.tw-wrap summary{cursor:pointer}
.tw-wrap td{white-space:normal;overflow-wrap:anywhere}.tw-wrap td small{color:var(--text)}
.tw-controls button,.tw-wrap .button{white-space:normal}
.tw-wrap .tw-score{display:inline-block;font-variant-numeric:tabular-nums}
.tw-wrap meter{vertical-align:middle;accent-color:var(--accent);width:84px;max-width:100%}
.tw-wrap section>p{max-width:88ch}
.tw-wrap a:not(.button){text-decoration:underline;text-underline-offset:3px}
.tw-wrap .tw-tabs a{text-decoration:none}
@media(max-width:670px){.tw-controls label{flex:1 1 144px}.tw-controls select{width:100%}
.tw-tabs a{padding:6px}
.tw-wrap .metric-card{padding:9px}.tw-wrap .metric-card small{display:none}
.tw-wrap .overview-metrics{gap:6px}.tw-wrap .section-head{flex-wrap:wrap}.tw-wrap .overview-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""


def choices(label, field, pairs, value=""):
    return (
        f'<label>{e(label)}<select name="{field}">'
        + "".join(f'<option value="{e(k)}"{" selected" if k == value else ""}>{e(v)}</option>' for k, v in pairs)
        + "</select></label>"
    )


def grid(title, headers, rows, empty="No matching observations."):
    rows = list(rows)
    return (
        "<section><h2>"
        + e(title)
        + "</h2>"
        + (
            table(
                headers,
                [tr(*(e(v if v is not None and v != "" else "—") for v in row)) for row in rows[:500]],
                mobile_records=True,
                search=len(rows) > 8,
                export_csv=False,
                sticky_action=False,
            )
            + (f"<p>Showing 500 of {len(rows)} rows.</p>" if len(rows) > 500 else "")
            if rows
            else '<p class="muted">' + e(empty) + "</p>"
        )
        + "</section>"
    )


def resolve(workspace, query):
    files = audit_files(workspace.directory)
    samples = history.files(workspace.directory)
    report = workspace.local_network.state()["report"]
    if query.get("example") == "1":
        return {"example": "1"}, sample_model(), None
    if query.get("sample"):
        return {"sample": query["sample"]}, history.load(workspace.directory, query["sample"]), None
    source = {}
    name = query.get("snapshot", "")
    local = query.get("local", "")
    if not name and not local:
        if samples:
            return {"sample": samples[0]}, history.load(workspace.directory, samples[0]), None
        if report:
            local = report["id"]
        elif files:
            name = files[0].name
        else:
            return source, None, None
    if local:
        if not report or report["id"] != local:
            raise ValueError("Local capture expired")
        source["local"] = local
    if name:
        source["snapshot"] = name
    bundle = workspace.reviewed_snapshot(name) if name else None
    return source, twin.build(bundle, report if local else None), bundle


def mapping(root, source, model, q):
    nodes = model["nodes"]
    mode = q.get("mode", "physical")
    vid = q.get("vlan", "")
    if vid and (not vid.isascii() or not vid.isdigit() or not 1 <= int(vid) <= 4094 or str(int(vid)) != vid):
        raise ValueError("Invalid VLAN")
    search = q.get("q", "")[:120]
    site = q.get("site", "")
    start, end, down = (q.get(k, "") for k in ("start", "end", "down"))
    selected = [("", "Choose a device")] + [(k, n["name"] + " · " + k) for k, n in nodes.items()]
    filters = {"mode": mode, "site": site, "vlan": vid, "q": search, "start": start, "end": end, "down": down}
    view = layout(model, mode=mode, search=search, site=site, vid=vid, focus=start)
    if q.get("export") in ("svg", "drawio"):
        fmt = q["export"]
        return Download(
            export_map(view, fmt),
            "private-topology." + fmt,
            "image/svg+xml" if fmt == "svg" else "application/xml",
        )
    body = (
        '<section data-no-section-index><div class="section-head"><h2>Topology</h2><div class="tw-controls">'
        + "".join(
            f'<a data-private-export download="private-topology.{k}" href="{url(root, ROUTE, **source, **filters, export=k)}">{label}</a>'
            for k, label in (("svg", "SVG"), ("drawio", "draw.io"))
        )
        + '</div></div><form class="tw-controls" method="get">'
        + hidden(**source)
        + choices("Layer", "mode", [("physical", "Physical links"), ("logical", "Logical VLANs")], mode)
        + choices(
            "Site",
            "site",
            [("", "All sites")] + [(v, v) for v in sorted({n["site"] for n in nodes.values()})],
            site,
        )
        + f'<label>Find device<input name="q" value="{e(search)}" maxlength="120" type="search"></label>'
        f'<label>VLAN<input name="vlan" value="{e(vid)}" maxlength="4" inputmode="numeric" placeholder="Optional"></label>'
        + hidden(start=start, end=end, down=down)
        + "<button>Update map</button></form>"
    )
    if view[0]:
        body += (
            '<div class="tw-controls"><button id="tw-out" class="quiet" aria-label="Zoom out">Zoom out</button>'
            '<button id="tw-fit" class="quiet">Fit map</button><button id="tw-in" class="quiet" aria-label="Zoom in">Zoom in</button>'
            f"<span>{len(view[0])} nodes · {len(view[1])} connections</span></div>"
            '<div class="tw-canvas" tabindex="0" role="region" aria-label="Scrollable topology">'
            + export_map(view)
            + """</div>
<script>(()=>{const box=document.querySelector('.tw-canvas'),s=box.querySelector('svg');
const w=s.viewBox.baseVal.width,h=s.viewBox.baseVal.height;
let z=1;function set(v){z=Math.max(.15,Math.min(3,v));s.style.width=w*z+'px';s.style.height=h*z+'px'}
document.getElementById('tw-fit').onclick=()=>set(Math.min(box.clientWidth/w,500/h));
document.getElementById('tw-out').onclick=()=>set(z/1.3);
document.getElementById('tw-in').onclick=()=>set(z*1.3);
set(Math.max(.68,Math.min(1,box.clientWidth/w)))})();</script>"""
        )
    else:
        body += "<p>No matching devices.</p>"
    if view[3]:
        body += f'<p class="note">{view[3]} omitted map entries. Narrow the search before exporting.</p>'
    body += (
        '<p class="muted">'
        + (
            "Logical groups show common observed VLAN numbers by site. They cannot establish a shared broadcast domain."
            if mode == "logical"
            else f"Link labels show ports and sampled load when available. Gray means unknown. {model['unmatched']} local observations lack a unique endpoint."
        )
        + "</p></section>"
    )
    body += (
        "<section data-no-section-index><h2>Trace a path or simulate an outage</h2><p>Choose an anchor that should stay reachable. Simulation uses the full physical graph. A VLAN trace requires reported membership on both ends of each link.</p>"
        '<form class="tw-controls" method="get">'
        + hidden(**source, mode=mode, site=site, q=search)
        + choices("Anchor", "start", selected, start)
        + choices("Destination", "end", selected, end)
        + choices("Remove device", "down", selected, down)
        + f'<label>Trace VLAN<input name="vlan" maxlength="4" value="{e(vid)}" inputmode="numeric"></label><button>Analyze</button></form>'
    )
    if start in nodes and end in nodes:
        route = twin.path(model, start, end, vid)
        body += (
            '<p class="note">'
            + (
                " → ".join(e(nodes[k]["name"]) for k in route)
                or "No continuous path established by the available evidence."
            )
            + "</p>"
        )
    if start in nodes and down in nodes:
        if start == down:
            body += "<p>Choose a different anchor.</p>"
        elif not twin.path(model, start, down):
            body += "<p>That device has no observed path to the anchor.</p>"
        else:
            lost = twin.impact(model, start, down)
            ap_count = sum(nodes[k]["role"] == "AP" for k in lost)
            body += f'<p class="note">Loss of observed reachability for {len(lost)} other devices, including {ap_count} {"AP" if ap_count == 1 else "APs"}.</p>'
            body += (
                "<ul>" + "".join(f"<li>{e(nodes[k]['name'])} · {e(nodes[k]['role'])}</li>" for k in lost) + "</ul>"
            )
    body += "<small>LLDP cannot verify traffic flow, failover or spanning tree state.</small></section>"
    if vid:
        ports = {k: set() for k in nodes}
        for link in model["links"]:
            for side in ("a", "b"):
                ports[link[side]].add(link["p" + side])
        body += grid(
            "VLAN " + vid,
            ("Device", "Port", "Monitoring evidence", "Effective profile"),
            (
                (
                    n["name"],
                    port,
                    twin.vlan_state(n, vid, port),
                    "Observed" if vid in n.get("configured_vlans", []) else "Unverified",
                )
                for n in nodes.values()
                for port in sorted(ports[n["id"]]) or [""]
            ),
        )
    body += grid(
        "Resilience",
        ("Device", "Finding", "Evidence"),
        ((nodes[k]["name"], v, d) for k, v, d in twin.resilience(model)),
    )
    body += grid(
        "Physical links",
        ("Device", "Port", "Peer", "Peer port", "Evidence", "Load %", "Health", "STP"),
        (
            (
                nodes[l["a"]]["name"],
                l["pa"],
                nodes[l["b"]]["name"],
                l["pb"],
                " · ".join(l["sources"]),
                l["load"],
                l.get("health"),
                l.get("stp"),
            )
            for l in model["links"]
        ),
    )
    return body


def health(model):
    nodes = model["nodes"]
    body = grid("Site scores", ("Site", "Devices", "Scored", "Health"), site_scores(model))
    if model.get("coverage"):
        body += grid("Central read coverage", ("Source", "Outcome"), model["coverage"].items())
    body += grid(
        "Device health",
        ("Device", "Site", "Identity", "Source", "Score", "Flags", "Log coverage"),
        (
            (
                n["name"],
                n["site"],
                k,
                n["source"],
                n["score"],
                " · ".join(n["flags"]),
                " · ".join(f"{key} {v}" for key, v in n["logs"].items()),
            )
            for k, n in nodes.items()
        ),
    )
    body += grid(
        "Resources and lifecycle",
        ("Device", "Measure", "Value", "Source", "Release"),
        (
            (n["name"], k.replace("_", " "), v, n.get("metric_sources", {}).get(k), n.get("software"))
            for n in nodes.values()
            for k, v in n["values"].items()
        ),
        "No resource samples. Collect SNMPv3 data or supply timestamped measurements through the monitor.",
    )
    if model.get("local_at"):
        body += grid(
            "Local read coverage",
            ("Device", "LLDP", "Interfaces"),
            ((n["name"], n.get("lldp_status"), n.get("interface_status")) for n in nodes.values() if n.get("ip")),
        )
    body += grid(
        "Interface counters",
        ("Device", "Port", "Mbps", "Load %", "In errors", "Out errors", "In discards", "Out discards", "CRC"),
        (
            (n["name"], p["name"], p.get("speed_mbps"), p.get("load_pct"), *(p.get(k) for k in COUNTERS))
            for n in nodes.values()
            for p in n["interfaces"]
        ),
    )
    return body


def radio(model):
    nodes = model["nodes"]
    aps, variants = wireless(model)
    fields = ("rssi_dbm", "channel_pct", "roams", "failed_roams", "roam_failure_pct", "auth_failures")
    body = grid(
        "Access points",
        ("AP", "Signal dBm", "Channel %", "Roams", "Failures", "Failure %", "Auth failures"),
        ((n["name"], *(n["values"].get(k) for k in fields)) for n in nodes.values() if n["role"] == "AP"),
    )
    body += '<p class="muted">Signal is a reported sample at one location. Missing radio readings leave coverage unknown.</p>'
    body += grid(
        "Radio measurements",
        ("AP", "Radio", "Band", "Channel", "Load %", "Quality %", "Noise floor", "Read"),
        (
            (
                n["name"],
                r["number"],
                r.get("band"),
                r.get("channel"),
                r["usage"],
                r["quality"],
                r["noise"],
                n["radio_status"],
            )
            for n in nodes.values()
            for r in n.get("radios", [])
        ),
    )
    body += grid("Observed AP connections", ("AP", "Switch", "Switch port", "AP port"), aps)
    body += grid("SSID consistency", ("Site", "SSID", "Effective variants", "Devices"), variants)
    body += grid(
        "Controller headroom",
        ("Controller", "Standby ready", "AP count", "Capacity", "Load %"),
        (
            (
                n["name"],
                *(n["values"].get(k) for k in ("standby_ready", "ap_count", "ap_capacity", "controller_pct")),
            )
            for n in nodes.values()
            if n["role"] == "Controller"
        ),
    )
    return body


def incidents_view(model, root, source):
    nodes = model["nodes"]
    rows = twin.incidents(model)
    body = "<p>Nearby device errors within five minutes suggest a shared cause. Verify timestamps and topology before making changes.</p>"
    if source.get("snapshot"):
        body += (
            f'<a class="button" href="{url(root, "log-tasks", snapshot=source["snapshot"])}">Central tasks</a> '
        )
    if source.get("local"):
        body += f'<a class="button" href="{url(root, "log-tasks", local=source["local"])}">Local tasks</a>'
    return body + grid(
        "Investigation order",
        ("Priority", "Start here", "Issue", "Occurrences", "Related evidence", "Next step"),
        (
            (
                ("Critical", "High", "Review")[r["priority"]],
                nodes[r["id"]]["name"],
                r["title"],
                r["event"]["count"],
                " · ".join(
                    filter(None, [r["time"]] + [nodes[k]["name"] + " / " + v["category"] for k, v in r["related"]])
                ),
                r["action"],
            )
            for r in rows
        ),
        "No qualifying incidents in this evidence. Check Health for missing logs and resource flags.",
    )


def changes(workspace, root, source, bundle, q):
    name = source.get("snapshot")
    if not name:
        return "<section>Choose a Central snapshot for configuration changes and rollback preparation.</section>"
    prior = q.get("previous", "")
    body = (
        '<section><h2>Prepare a recovery review</h2><div class="tw-controls">'
        + "".join(
            f'<a href="{url(root, path, snapshot=name)}">{label}</a>'
            for path, label in (
                ("standards", "Golden templates"),
                ("impact", "Dependency impact"),
                ("drift", "Configuration drift"),
                ("remediation", "Verify changes"),
            )
        )
        + '</div><form class="tw-controls" method="get">'
        + hidden(**source, tab="change")
        + choices(
            "Baseline",
            "previous",
            [("", "Choose an earlier capture")]
            + [(f.name, f.name) for f in audit_files(workspace.directory) if f.name != name],
            prior,
        )
        + '<label class="tw-check"><input type="checkbox" name="confirmed" value="yes" required> Same tenant confirmed</label><button>Compare</button></form></section>'
    )
    if not prior or q.get("confirmed") != "yes":
        return body
    try:
        plan = rollback(workspace.reviewed_snapshot(prior), bundle, confirmed=True)
    except ValueError:
        return (
            body
            + '<p class="note">Select two ordered captures with matching workspace evidence and no mixed capture times.</p>'
        )
    if q.get("export") == "rollback":
        return Download(json.dumps(plan, indent=2), "private-rollback-review.json", "application/json")
    body += (
        f'<a data-private-export download="private-rollback-review.json" class="button" href="{url(root, ROUTE, **source, previous=prior, confirmed="yes", tab="change", export="rollback")}">Download private recovery plan</a>'
        "<p>These differences occurred between captures. Exact change times and incident causation remain unknown.</p>"
    )

    def short(value):
        return json.dumps(value, ensure_ascii=False)[:500] if value is not None else "—"

    first, last = twin.capture_time(plan["baseline"]), twin.capture_time(plan["current"])
    alerts = twin.incidents(twin.build(bundle))
    if alerts:

        def interval(row):
            when = twin.capture_time(row["time"])
            if not when:
                return "No event time"
            if when <= first:
                return "Event predates the change interval"
            if when > last:
                return "Differences already observed by this event"
            return "Event overlaps the change interval"

        body += grid(
            "Event timing",
            ("Device", "Issue", "Latest referenced event", "Compared with changes"),
            ((r["id"], r["title"], r["time"], interval(r)) for r in alerts),
        )
    return body + grid(
        "Changed profiles",
        ("Scope", "Module", "Profile", "View", "Baseline", "Current", "Review"),
        (
            (
                r["scope_name"],
                r["module"],
                r["identity"],
                r["view"],
                short(r["before"]),
                short(r["after"]),
                r["next_step"],
            )
            for r in plan["changes"]
        ),
        "No confirmed profile changes. Check the drift view for coverage gaps.",
    )


def trends(workspace, root, source, model, q):
    entries = [] if "example" in source else list(history.timeline(workspace.directory))
    body = "<section><h2>Saved measurements</h2><p>Save samples before replacing local results, or run the network monitor to collect on a schedule. The last 30 saved readings appear here.</p>"
    if not ("sample" in source or "example" in source):
        body += (
            f'<form method="post" class="tw-controls" action="{root}{ROUTE}">'
            + hidden(**source, csrf=workspace.csrf, action="save", binding=twin.digest(model))
            + "<button>Save private sample</button></form>"
        )
    prior = q.get("prior", "")
    current = twin.capture_time(model.get("captured"))
    if not prior and current and "example" not in source:
        earlier = [
            (twin.capture_time(v["captured"]), name)
            for name, v in entries
            if v and twin.capture_time(v["captured"]) and twin.capture_time(v["captured"]) < current
        ]
        if earlier:
            prior = max(earlier)[1]
    if entries and "example" not in source:
        body += (
            '<form class="tw-controls" method="get">'
            + hidden(**source, tab="history")
            + choices(
                "Earlier sample",
                "prior",
                [("", "Select a baseline")] + [(k, v["captured"]) for k, v in entries if v],
                prior,
            )
            + "<button>Verify recovery</button></form>"
        )
    body += "</section>"
    if prior and "example" not in source:
        try:
            old = history.load(workspace.directory, prior)
            checks, delta = twin.compare(old, model)
            body += grid(
                "Remediation evidence",
                ("Device", "Issue", "Later observation"),
                checks,
                "No comparable earlier issues with stable device identity.",
            )
            body += "<p>Absence from a bounded log sample is insufficient to close an incident automatically.</p>"
            body += grid("Counter changes", ("Device", "Port", "Counter", "Delta"), delta)
        except (ValueError, OSError):
            body += '<p class="note">Choose an earlier readable sample.</p>'
    return body + grid(
        "Health trend",
        ("Captured", "Devices", "Scored", "Health", "Issues", "Links"),
        (
            (v["captured"], v["devices"], v["scored"], v["score"], v["issues"], v["links"])
            if v
            else ("Unreadable", None, None, None, None, None)
            for k, v in entries
        ),
    )


def client_form(workspace, root, source):
    if not source.get("snapshot"):
        return "<section>Choose a Central snapshot to trace a single client.</section>"
    return (
        f"<section><h2>Trace one client</h2><p>Use a read-only Central API account. This requests current attachment details and up to 24 hours of client-scoped events when the monitoring site is verified.</p>"
        f'<form class="tw-controls" method="post" action="{root}{ROUTE}" autocomplete="off">'
        + hidden(csrf=workspace.csrf, action="trace", snapshot=source["snapshot"])
        + '<label>Client MAC<input name="mac" maxlength="17" required></label>'
        '<label>Central client ID<input name="client" maxlength="1024" required></label>'
        '<label>Client secret<input name="secret" type="password" maxlength="4096" autocomplete="new-password" required></label>'
        "<button>Read client history</button></form></section>"
    )


def screen(workspace, q, *, extra=""):
    root = "/" + workspace.token + "/"
    source, model, bundle = resolve(workspace, q)
    name = source.get("snapshot")
    tab = q.get("tab", "map")
    body = intro(TITLE, "Explore observed links, investigate incidents and test the impact of a device outage.")
    body += '<div class="tw-wrap">'
    samples = history.files(workspace.directory)
    current = workspace.local_network.state()["report"]
    audits = audit_files(workspace.directory)
    if model is not None:
        source_label = (
            "Fictional example"
            if "example" in source
            else "Saved sample"
            if "sample" in source
            else "Central + local"
            if len(source) > 1
            else "Central snapshot"
            if name
            else "Local capture"
        )
        body += f'<details class="tw-sources"><summary>{source_label} · Choose data source</summary>'
    body += '<div class="tw-controls">'
    if audits:
        body += (
            '<form method="get" class="tw-controls">'
            + choices("Central snapshot", "snapshot", [(f.name, f.name) for f in audits], name)
            + (
                f'<label class="tw-check"><input type="checkbox" name="local" value="{e(current["id"])}" {"checked" if source.get("local") else ""}> Include latest local read</label>'
                if current
                else ""
            )
            + "<button>Open snapshot</button></form>"
        )
    if current:
        body += f'<a class="button quiet" href="{url(root, ROUTE, local=current["id"])}">Local only</a>'
    if samples:
        body += (
            '<form method="get" class="tw-controls">'
            + choices(
                "Saved sample",
                "sample",
                [
                    (f, f"{f[15:19]}-{f[19:21]}-{f[21:23]} {f[24:26]}:{f[26:28]}:{f[28:30]} UTC")
                    for f in samples[:200]
                ],
                source.get("sample"),
            )
            + "<button>Open sample</button></form>"
        )
    body += (
        f'<a href="{root}local-network">Read devices</a> <a href="{root}{ROUTE}?example=1">Try example</a></div>'
    )
    if model is None:
        return page(
            TITLE,
            body
            + "<section><h2>Start with a capture</h2><p>Read local devices or collect Central data from Overview. The example uses fictional equipment.</p></section></div>",
            workspace.nav(),
            CSS,
        )
    body += "</details>"
    if q.get("export") in ("xlsx", "pdf"):
        fmt = q["export"]
        data = render(model, fmt, settings(workspace.directory))
        return Download(
            data,
            "private-network-health." + fmt,
            "application/pdf"
            if fmt == "pdf"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    stats = twin.summary(model)
    body += metrics(
        [
            ("Devices", stats["devices"], "Identified and unresolved"),
            ("Links", stats["links"], "Observed port pairs"),
            ("Issues", stats["issues"], "Log groups and flags"),
            ("Health", stats["score"] if stats["score"] is not None else "—", f"{stats['scored']} scored devices"),
        ]
    )
    body += (
        '<div class="tw-controls"><span class="muted">'
        + e(
            " · ".join(
                f"{key} {model[k]}"
                for key, k in (("Central", "central_at"), ("Local", "local_at"), ("External", "external_at"))
                if model.get(k)
            )
        )
        + "</span>"
    )
    for fmt in ("xlsx", "pdf"):
        if fmt == "pdf" and not find_spec("reportlab"):
            body += "<small>Install requirements-monitor.txt for PDF</small>"
        else:
            body += f'<a data-private-export download="private-network-health.{fmt}" href="{url(root, ROUTE, **source, export=fmt)}">Download {fmt.upper()}</a>'
    can_follow = "sample" in source and tab in MONITORING_TABS
    # Following is opt-in. An explicitly named sample remains pinned.
    following = can_follow and q.get("follow") == "1" and not q.get("sample")
    if can_follow:
        if following:
            body += f'<a href="{url(root, ROUTE, **source, tab=tab)}">Pause updates</a><script>window.setTimeout(()=>location.reload(),60000)</script>'
        else:
            body += f'<a href="{url(root, ROUTE, tab=tab, follow="1")}">Follow latest · 60s</a>'
    def view_url(target):
        # Only monitoring navigation can move on to a newer sample. Other
        # views and every evidence/export link use the resolved exact sample.
        navigation = {"follow": "1"} if following and target in MONITORING_TABS else source
        return url(root, ROUTE, **navigation, tab=target)

    body += (
        '</div><nav class="tw-tabs" aria-label="Network views">'
        + "".join(
            f'<a href="{view_url(k)}"'
            + (' aria-current="page"' if k == tab else "")
            + f">{label}</a>"
            for k, label in TABS.items()
        )
        + "</nav>"
    )
    if tab == "map":
        section = mapping(root, source, model, q)
    elif tab == "incident":
        section = incidents_view(model, root, source)
    elif tab == "health":
        section = health(model)
    elif tab == "wifi":
        section = radio(model)
    elif tab == "history":
        section = trends(workspace, root, source, model, q)
    elif tab == "change":
        section = changes(workspace, root, source, bundle, q)
    elif tab == "client":
        section = extra + client_form(workspace, root, source)
    else:
        raise ValueError("Invalid tab")
    if isinstance(section, Download):
        return section
    body += (
        section
        + "<details><summary>How to read these results</summary><p>Scores start at 100 for devices with evidence. Each critical, high or review log group subtracts 35, 20 or 5 points. Each telemetry flag subtracts 10. Scores stop at zero. Site and overall values average scored devices only. Missing checks never establish health. Central and local timestamps can differ.</p></details></div>"
    )
    return page(TITLE, body + EXPORT_SCRIPT, workspace.nav(name), CSS)


def post(workspace, form):
    root = "/" + workspace.token + "/"
    if form.get("action") == "save" and {"action", "binding"} < set(form) <= {
        "action",
        "binding",
        "local",
        "snapshot",
    }:
        source, model, _ = resolve(workspace, form)
        if not model or twin.digest(model) != form["binding"] or not set(source) <= {"snapshot", "local"}:
            raise ValueError("Stale capture")
        name = history.save(workspace.directory, model)
        return Redirect(root + ROUTE + "?" + urlencode({"sample": name, "tab": "history"}))
    if form.get("action") != "trace" or set(form) != {"action", "snapshot", "client", "secret", "mac"}:
        raise ValueError("Invalid request")
    snapshot = form["snapshot"]
    bundle = workspace.reviewed_snapshot(snapshot)
    if not form["client"].strip() or not form["secret"]:
        raise ValueError("Missing credentials")
    client = Central(regional_base(bundle["region"]), None, form["client"], form["secret"])
    try:
        status, fields, event_status, records = trace(client, bundle, form["mac"])
        extra = grid("Connection · " + str(status), ("Property", "Reported value"), fields.items())
        extra += grid(
            "Client-scoped events · " + str(event_status), ("Time", "Stage", "Event", "Severity"), records
        )
        extra += "<p>Request scope alone cannot confirm the client identity on individual events. No authorization outcome inferred.</p>"
    except (ValueError, TypeError, KeyError, OSError, RuntimeError):
        extra = '<p class="note">Unable to verify client history. Check the MAC address, workspace and read permissions.</p>'
    finally:
        client.client_id = client.client_secret = client.token = None
    return screen(workspace, {"snapshot": snapshot, "tab": "client"}, extra=extra)
