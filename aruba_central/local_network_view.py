"""Local network inventory and navigable, directed LLDP neighborhoods."""
import json

from . import local_snmp, local_ssh
from .local_network import MAX_DEVICES, topology
from .operations_view import EXPORT_SCRIPT, Download, Redirect, hidden
from .workspace_ui import badge, e, icon, intro, metrics, page, table, tr
from .workspace_views import url

TITLE = "Local network"
CSS = """
.net-form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;max-width:880px}
.net-form label,.net-credentials{display:grid;gap:6px;min-width:0}
.net-credentials{gap:12px;grid-template-columns:repeat(2,minmax(0,1fr))}
.net-form :is(textarea,input,select){min-width:0;width:100%}
.net-form textarea{height:100%;min-height:120px;font:14px/1.6 monospace}
.net-form .net-confirm{display:flex;align-items:center;gap:8px;grid-column:1/-1}
.net-form input[type=checkbox]{flex-shrink:0}
.net-controls{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.net-graph{padding:18px;border:1px solid var(--line);border-radius:12px;display:grid;
grid-template-columns:minmax(0,1fr) minmax(0,2fr);align-items:center;gap:28px;
background:radial-gradient(var(--line) 1px,transparent 1px) 0 0/14px 14px,var(--bg);margin:14px 0}
.net-node,.net-link{display:block;position:relative;border:1px solid var(--line);
border-radius:10px;background:var(--surface);padding:12px 14px;min-width:0;overflow-wrap:anywhere}
.net-node{border-color:var(--accent);background:var(--soft)}
.net-graph strong,.net-graph small{display:block}.net-graph .ui-icon{color:var(--accent);margin-bottom:5px}
.net-graph small{font-size:12px;color:var(--text);margin-top:3px}
.net-peers{display:grid;gap:10px;min-width:0;border-left:2px solid var(--control-line);padding-left:22px}
.net-link{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:10px;align-items:center}
.net-link:before,.net-node:after{content:"";position:absolute;top:50%;height:2px;background:var(--control-line)}
.net-link:before{width:24px;left:-24px}.net-node:after{width:30px;right:-30px}
.net-map :is(.net-link,td,li) a{font-weight:650;text-decoration:underline;text-underline-offset:3px}
.net-map summary{cursor:pointer}.net-map progress{width:min(480px,100%);accent-color:var(--accent)}
.net-map .net-controls form{margin:0}.net-map code{overflow-wrap:anywhere}
.net-map .net-tail{margin-top:12px}.net-map details>form{margin-top:14px}
.net-map button{white-space:normal}
@media(max-width:850px){
.net-form,.net-graph{grid-template-columns:minmax(0,1fr)}
.net-graph{gap:0;padding:12px}.net-node:after{display:none}
.net-peers{margin-left:10px;padding:12px 0 0 14px}.net-link:before{left:-16px;width:16px}
}
@media(max-width:540px){.net-credentials,.net-link{grid-template-columns:minmax(0,1fr)}
.net-map .overview-metrics{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.net-map .metric-card{padding:9px}.net-map .metric-card small{display:none}
.net-link{gap:4px;padding:10px}.net-form{gap:12px}.net-map .net-controls{gap:8px}}
"""


def example():
    def device(n, name, model):
        return {"ip": f"192.168.10.{n}", "name": name, "model": model, "chassis_key": f"4:0200000000{n:02d}",
                    "chassis": f"02:00:00:00:00:{n:02d}", "lldp": "Observed", "neighbors": []}

    def link(source, port, target, remote):
        source["neighbors"].append({"name": target["name"], "chassis_key": target["chassis_key"],
                                        "chassis": target["chassis"], "local_port": port, "remote_port": remote})

    core, access, wlc, ap = (device(1, "Campus core", "CX 6300"), device(2, "West wing", "CX 6200"),
                             device(3, "Mobility controller", "Aruba 7205"), device(4, "Lobby AP", "AP"))
    link(core, "1/1/49", access, "1/1/25")
    link(access, "1/1/25", core, "1/1/49")
    link(core, "1/1/12", wlc, "0/0/1")
    link(core, "1/1/16", ap, "eth0")
    wlc.update(lldp="No rows returned")
    from .local_ssh import logs
    core["logs"] = logs(core["ip"], "show events -r", "2026-03-05T13:02:24Z LOG_ERR Interface 1/1/49 link down\n"
                          "2026-03-05T12:53:11Z LOG_ERR Interface 1/1/49 link down")
    access["logs"] = logs(access["ip"], "show events -r", "2026-03-05T12:53:30Z LOG_WARN PoE power budget exceeded")
    devices = [core, access, wlc]
    return {"id": "sample", "devices": devices, "observations": topology(devices)}


def setup(workspace, root, addresses, ssh):
    sample = url(root, "local-network", example="1")
    body = ('<section><div class="section-head"><h2>Read local devices</h2>'
            f'<a href="{sample}">Explore a sample map</a></div>'
            '<div class="net-controls">Connection ' +
            "".join(f'<strong>{label}</strong>' if active else
                    f'<a class="button quiet" href="{url(root, "local-network", method=method)}">{label}</a>'
                    for active, label, method in ((not ssh, "SNMPv3", "snmp"), (ssh, "SSH", "ssh"))) +
            '</div><p class="muted net-tail">Use a read-only account on your management network. '
            'Only listed addresses are contacted. Each run also checks available logs.</p>')
    if not (local_ssh if ssh else local_snmp).available():
        return (body + '<p class="note">Install the optional local packages with the Python interpreter '
                'that launches this app, then restart it.</p><code>python -m pip install -r requirements-local.txt</code></section>')
    if ssh:
        body += ('<p class="note">Verify each IP’s SSH host key independently and add it to '
                 '<code>~/.ssh/known_hosts</code> on this computer first. Use one platform per run.</p>')
        fields = ('<label>Platform<select name="platform"><option value="cx">AOS-CX</option>'
                  '<option value="switch">ArubaOS-Switch</option><option value="wlc">ArubaOS 8 controller</option></select></label>'
                  '<label>SSH username<input name="username" required maxlength="64" autocomplete="off"></label>'
                  '<label>SSH password<input type="password" name="password" required maxlength="256" autocomplete="new-password"></label>')
    else:
        body += '<p class="muted">Use AES-128 privacy. For devices without the syslog MIB, choose SSH to read logs.</p>'
        fields = ('<label>SNMPv3 username<input name="username" maxlength="32" required autocomplete="off"></label>'
                  '<label>Authentication<select name="algorithm"><option value="sha256">SHA-256</option>'
                  '<option value="sha1">SHA-1 (legacy)</option></select></label>'
                  '<label>Auth passphrase<input type="password" name="auth" required minlength="8" maxlength="128" autocomplete="new-password"></label>'
                  '<label>Privacy passphrase<input type="password" name="privacy" required minlength="8" maxlength="128" autocomplete="new-password"></label>')
    return (body + f'<form class="net-form" action="{root}local-network" method="post" autocomplete="off">'
            + hidden(csrf=workspace.csrf, action="ssh" if ssh else "collect")
            + f'<label>Management IPs<textarea name="addresses" rows="5" spellcheck="false" required maxlength="2048" '
              f'placeholder="10.10.0.1&#10;10.10.0.2">{e(addresses)}</textarea>'
              f'<small>Up to {MAX_DEVICES} private IPv4 addresses, separated by lines or commas.</small></label>'
              f'<div class="net-credentials">{fields}</div>'
              '<label class="net-confirm"><input type="checkbox" name="authorized" value="yes" required>'
              'I have permission to read these devices.</label>'
              '<div><button type="submit">Collect inventory and LLDP</button></div></form>'
              '<p class="muted net-tail">Credentials are used in memory for this run. Decline browser password-saving prompts. '
              'A new result replaces the previous local map.</p></section>')


def port(peer):
    return peer["local_port"] or f'LLDP port #{peer["local_number"]}'


def render_report(workspace, root, report, query, sample):
    devices, observations = report["devices"], report["observations"]
    indexes = {device["ip"]: i for i, device in enumerate(devices)}
    def focus(i):
        params = {"example": "1"} if sample else {"capture": report["id"]}
        return url(root, "local-network", **params, focus=i) + "#network-map"

    selected = max(range(len(devices)), key=lambda i: len(devices[i]["neighbors"]))
    if sample or query.get("capture") == report["id"]:
        selected = int(query.get("focus", selected))
        if not 0 <= selected < len(devices):
            raise ValueError("Invalid local device.")
    current = devices[selected]
    links = [peer for peer in observations if peer["source"] == current["ip"]]
    if sample:
        body = f'<p class="note">Sample data · No devices contacted. <a href="{root}local-network">Back to Local network</a></p>'
    else:
        body = (f'<div class="section-head"><span>Collected {e(report["finished"])}</span><div class="net-controls">'
                f'<a data-private-export download="private-local-network.json" class="button" href="{url(root, "local-network", download=report["id"])}">Download private JSON</a>'
                f'<form action="{root}local-network" method="post">'
                + hidden(csrf=workspace.csrf, action="clear", capture=report["id"])
                + '<button type="submit" class="quiet">Clear results</button></form></div></div>')
    body += metrics([("Devices read", f'{sum("error" not in d for d in devices)}/{len(devices)}', "Listed management IPs"),
                     ("LLDP rows", len(observations), "Each direction counted separately"),
                     ("Matched rows", sum(bool(p["target"]) for p in observations), "Unique chassis IDs")])
    task_count = sum(len(d.get("logs", {}).get("tasks", [])) for d in devices)
    checked = sum(d.get("logs", {}).get("status") == "Sampled" for d in devices)
    tasks_url = url(root, "log-tasks", local=report["id"])
    twin_url = url(root, "network-twin", **({"example": "1"} if sample else {"local": report["id"]}))
    body += (f'<div class="section-head"><span>{e(report.get("method", "Example"))} · Logs sampled on {checked}/{len(devices)} devices</span>'
             f'<a href="{twin_url}">Open network twin</a><a class="button" href="{tasks_url}">Review log tasks ({task_count})</a></div>')
    body += ('<section id="network-map"><div class="section-head"><h2>Network map</h2>'
             '<a href="#local-inventory">Choose a device</a></div>'
             '<p class="muted">One hop from the selected device. Follow a linked neighbor to change focus.</p>')
    if links:
        body += (f'<div class="net-graph"><div class="net-node">{icon("scopes")}<strong>{e(current.get("name") or current["ip"])}</strong>'
                 f'<small>{e(current["ip"])}</small><small>{e(current.get("model", ""))}</small></div><div class="net-peers">')
        for peer in links:
            label = e(peer["name"] or peer["chassis"] or "Unknown neighbor")
            if peer["target"]:
                target = indexes[peer["target"]]
                display = f'<a href="{focus(target)}">{label}</a><small>{e(peer["target"])}</small>'
            else:
                status = "Ambiguous chassis ID" if peer["identity"] == "ambiguous" else "No unique device match"
                display = f'<strong>{label}</strong><small>{status}</small>'
            body += (f'<div class="net-link"><span>{e(port(peer))} → {e(peer["remote_port"] or "Unknown port")}</span>'
                     f'<div>{display}</div></div>')
        body += '</div></div>'
    else:
        status = current.get("error") or current["lldp"]
        body += f'<p class="note">{e(current.get("name") or current["ip"])} · {e(status)}</p>'
    incoming = [p for p in observations if p["target"] == current["ip"]]
    if incoming:
        body += (f'<details{"" if links else " open"}><summary>Reported by other devices ({len(incoming)})</summary><ul>')
        for peer in incoming:
            i = indexes[peer["source"]]
            body += (f'<li><a href="{focus(i)}">{e(devices[i].get("name") or peer["source"])}</a>'
                     f' · {e(port(peer))} → {e(peer["remote_port"] or "Unknown port")}</li>')
        body += "</ul></details>"
    body += ('<p class="muted">LLDP may be disabled, filtered or unsupported. Missing rows cannot establish that a device has no connections.</p></section>'
             '<section id="local-inventory"><h2>Device inventory</h2>')
    rows = []
    for i, device in enumerate(devices):
        label = e(device.get("name") or device["ip"])
        status = device.get("error") or device["lldp"]
        seconds = device.get("uptime_seconds")
        uptime = f"{seconds // 86400}d {seconds // 3600 % 24}h {seconds // 60 % 60}m" if seconds is not None else e(device.get("uptime") or "—")
        details = [device.get(k) for k in ("description", "software", "location", "chassis", "warning")]
        rows.append(tr(f'<a href="{focus(i)}">{label}</a>' + (f'<small>{e(device["ip"])}</small>' if device.get("name") else ""),
                       e(device.get("model") or "—"), e(device.get("serial") or "—"), uptime,
                       badge(status, "good" if status == "Observed" else "warn") + f'<small>{len(device["neighbors"])} rows</small>',
                       e(device.get("logs", {}).get("status", "Unavailable")),
                       "<br>".join(e(value) for value in details if value) or "—"))
    body += table(("Device", "Model", "Serial", "Uptime", "LLDP", "Logs", "System details"), rows,
                  mobile_records=True, search=True, export_csv=False)
    if report.get("method") == "SSH" and any("error" in d for d in devices):
        body += '<p class="note">Check TCP 22, trusted host keys, platform selection and read-only command permissions.</p>'
    elif any("error" in d for d in devices):
        body += '<p class="note">For failed reads, check UDP 161 access, the SNMPv3 account, its read view and the selected authentication algorithm.</p>'
    body += '</section>'
    if observations:
        rows = [tr(f'<a href="{focus(indexes[p["source"]])}">{e(p["source"])}</a>', e(port(p)),
                   e(p["name"] or "—"), e(p["remote_port"] or "—"), e(p["chassis"] or "—"),
                   e(p["target"] or "—")) for p in observations]
        body += '<section><h2>All LLDP neighbors</h2>' + table(
            ("Source", "Local port", "Neighbor", "Remote port", "Chassis ID", "Matched IP"), rows,
            search=True, mobile_records=True, export_csv=False) + '</section>'
    return body


def render_network(workspace, query, *, message="", addresses=""):
    root = "/" + workspace.token + "/"
    state = workspace.local_network.state()
    sample = query.get("example") == "1"
    report = example() if sample else state["report"]
    if "download" in query:
        if sample or not report or query["download"] != report["id"]:
            raise ValueError("Unknown local result.")
        return Download(json.dumps(report, indent=2), "private-local-network.json", "application/json; charset=utf-8")
    body = intro(TITLE, "Read inventory, LLDP neighbors and logs directly from switches and wireless controllers.")
    body += '<div class="net-map">'
    if query.get("capture") and (not report or query["capture"] != report["id"]):
        message = "That map is no longer available. Only the latest local collection is kept."
    if message or state["error"]:
        body += f'<p class="note" role="alert">{e(message or state["error"])}</p>'
    if state["running"] and not sample:
        body += (f'<section><h2>Collecting local inventory</h2><p role="status" id="net-status">{state["done"]} of {state["total"]} devices checked</p>'
                 f'<progress id="net-progress" aria-label="Devices checked" value="{state["done"]}" max="{state["total"]}"></progress>'
                 f'<p><a href="{root}local-network">Refresh status</a></p></section>'
                 """<script>
(async function poll(){
 try{
  const response=await fetch('local-network-status',{cache:'no-store'});
  if(!response.ok)throw new Error();
  const state=await response.json();
  if(!state.running){location.reload();return;}
  document.getElementById('net-status').textContent=state.done+' of '+state.total+' devices checked';
  document.getElementById('net-progress').value=state.done;
  setTimeout(poll,1000);
 }catch{document.getElementById('net-status').textContent='Status unavailable. Refresh to retry.';}
})();
</script>""")
    else:
        if report:
            body += render_report(workspace, root, report, query, sample)
        if not sample:
            if report and not addresses:
                addresses = "\n".join(d["ip"] for d in report["devices"])
            form = setup(workspace, root, addresses, query.get("method", "ssh" if report and report.get("method") == "SSH" else "") == "ssh")
            if report and not message and "method" not in query:
                form = '<details><summary>Start another collection</summary>' + form + '</details>'
            body += form
    return page(TITLE, body + "</div>" + EXPORT_SCRIPT, workspace.nav(query.get("snapshot")), CSS)


def post_network(workspace, form):
    try:
        if form.get("action") == "clear" and set(form) == {"action", "capture"}:
            workspace.local_network.clear(form["capture"])
        elif form.get("action") == "ssh":
            if not local_ssh.available():
                raise ValueError("Install the optional SSH package and restart the app.")
            workspace.local_network.start(form)
        elif not local_snmp.available():
            raise ValueError("Install the optional SNMPv3 packages and restart the app.")
        else:
            workspace.local_network.start(form)
    except ValueError as exc:
        return render_network(workspace, {"method": form.get("action")}, message=str(exc), addresses=form.get("addresses", ""))
    return Redirect("/" + workspace.token + "/local-network")
