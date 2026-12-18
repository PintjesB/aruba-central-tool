"""Local network inventory and navigable, directed LLDP neighborhoods."""
import json
from urllib.parse import urlencode

from . import local_snmp, local_ssh
from .audit_workspace import SOURCE_CSS, audit_sources
from .local_network import MAX_DEVICES, topology
from .operations_view import EXPORT_SCRIPT, Download, Redirect, hidden
from .workspace_ui import badge, e, icon, intro, metrics, page, table, tr
from .workspace_views import url

TITLE = "Local network"
PLATFORMS = {"cx": "AOS-CX", "switch": "ArubaOS-Switch", "wlc": "ArubaOS 8 controller"}
CHECK_NOTES = {
    "Denied": "Check the read-only account’s permission for this command.",
    "Unsupported": "Confirm the platform and command support for this software version.",
    "Rejected": "Confirm the selected platform and CLI syntax for this version.",
    "Partial": "The response was incomplete. Review capture limits and session continuity.",
    "No output": "Only the prompt or command echo was returned. Verify the read view.",
    "Not recognized": "The reply did not match a known format. Check this software version.",
    "Not run": "Resolve the earlier connection or session issue before retrying.",
    "Unknown": "The collection failed. No command outcome could be verified.",
    "No rows returned": "The device reported zero LLDP rows. This does not rule out links.",
}
CSS = SOURCE_CSS + """
#main-content:has(.net-map){max-width:1440px}
.net-map .net-start{display:grid;grid-template-columns:minmax(0,1.9fr) minmax(238px,1fr);
  column-gap:clamp(16px,2.4vw,36px);align-items:start}
.net-start>.section-head,.net-start>.net-controls,.net-start>.net-tail{grid-column:1/-1}
.net-start>.net-controls{justify-self:start;gap:4px;padding:4px;border-radius:10px;background:var(--bg)}
.net-start>.net-controls strong,.net-start>.net-controls .button{display:inline-flex;align-items:center;
  padding:7px 14px;font-size:13px;border:1px solid transparent;border-radius:7px;min-height:36px}
.net-start>.net-controls strong{color:var(--accent);border-color:var(--line);background:var(--surface)}
.net-start>.net-controls .button{background:none;color:var(--text)}
.net-start>.net-controls .button:hover{border-color:var(--control-line)}
.net-start>.net-controls a:not(.button){padding:6px 10px;font-size:13px}
.net-start .net-scope{grid-column:2;grid-row:4;padding:18px;border:1px solid var(--line);border-radius:11px;
  background:var(--bg);overflow-wrap:anywhere;line-height:1.55;font-size:13px}
.net-scope .net-preview{margin:0}
.net-scope .net-preview :is(strong,code){display:block}
.net-scope .net-preview code{font-size:12px;padding:3px 0}
.net-scope .net-preview strong{margin-bottom:10px}
.net-scope p:last-child{margin-bottom:0}
.net-scope .net-trust{border-top:1px solid var(--line);margin-top:14px;padding-top:14px}
.net-scope .net-trust strong{display:block;color:var(--accent);margin-bottom:4px}
.net-map .net-form{grid-column:1;grid-row:4;display:grid;gap:16px;align-items:start}
.net-form .net-tail{margin:0}
.net-credentials label:first-child:has([name=platform]){grid-column:1/-1}
.net-form .net-credentials label,.net-form>label{font-size:12px;color:var(--text)}
.net-form .net-credentials :is(input,select){min-height:40px}
.net-start .net-install{grid-column:1;grid-row:4;min-width:0;overflow-wrap:anywhere}
.net-map .net-start .net-form textarea{height:auto;min-height:92px}
.net-map .net-audit details>p{padding-inline:14px}
.net-map .net-audit details>p.note{margin:10px 12px}
.net-map .net-audit .net-checks{padding:14px}
.net-map .net-checks .net-ok{border-color:var(--green)}
.net-map .net-audit .net-checks code{font-size:13px}
.net-map .net-audit>p strong{color:var(--text)}
.net-map .net-result-head{display:flex;align-items:center;justify-content:space-between;gap:10px 20px;
 flex-wrap:wrap;margin-bottom:16px}
.net-result-head small{display:block;font-variant-numeric:tabular-nums}
.net-result-head .net-controls{gap:10px}
.net-map .net-result-head .net-controls .button{white-space:normal}
.net-map .net-control-title{font-size:15px;line-height:1.5}
.net-map .net-review-links{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;
  margin-bottom:16px;font-size:13px}
.net-review-links>span{margin-right:auto;overflow-wrap:anywhere}
.net-review-links .button{white-space:normal}
.net-map .net-start .net-controls{max-width:100%}
@media(max-width:1030px){
  .net-map .net-start{display:block}
  .net-start .net-scope{padding:14px;margin-bottom:16px}
  .net-scope .net-preview code{display:inline-block;margin:0 12px 0 0}
  .net-scope .net-preview p{margin-bottom:8px}
  .net-scope .net-trust{margin-top:10px;padding-top:10px}
}
@media(max-width:540px){
  .net-start .net-controls :is(strong,.button){min-height:40px}
  .net-map .net-result-head .net-controls{align-items:stretch}
  .net-map .net-review-links{gap:8px 14px}
  .net-review-links>span{width:100%}
  .net-map .net-audit .net-checks{padding:12px}
}
.net-form label,.net-credentials{display:grid;gap:6px;min-width:0}
.net-credentials{gap:12px;grid-template-columns:repeat(2,minmax(0,1fr))}
.net-form :is(textarea,input,select){min-width:0;width:100%}
.net-form textarea{font:14px/1.6 var(--font-mono);font-variant-numeric:slashed-zero}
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
.net-map .net-audit{overflow-wrap:anywhere}
.net-map .net-audit details{border:1px solid var(--line);border-radius:10px;margin-top:10px}
.net-map .net-audit summary{padding:12px;background:var(--bg);border-radius:10px}
.net-map .net-audit summary .tag{margin-left:8px;white-space:normal}
.net-map .net-audit summary:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
.net-map .net-checks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;
list-style:none;padding:12px;margin:0}
.net-checks li{min-width:0;border-left:3px solid var(--line);padding-left:12px}
.net-checks li.net-gap{border-color:var(--warn)}
.net-checks code,.net-checks small{display:block;color:var(--text);margin-top:5px}
.net-preview{margin:12px 0}.net-preview code{white-space:normal}
.net-map .net-audit a,.net-map .net-start a:not(.button){text-decoration:underline;text-underline-offset:3px}
.net-map .net-start{scroll-margin-top:96px}
@media(max-width:680px){.net-map .net-checks{grid-template-columns:minmax(0,1fr)}}
@media(max-width:850px){
.net-graph{grid-template-columns:minmax(0,1fr)}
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
    wlc.update(lldp="No rows returned", role="Controller", software="8.11.0.0",
               checks=[{"command": cmd, "state": state} for cmd, state in zip(
                   local_ssh.COMMANDS["wlc"], ("Read", "Denied", "No rows returned", "Unsupported"))])
    from .local_ssh import logs
    core["logs"] = logs(core["ip"], "show events -r", "2026-03-05T13:02:24Z LOG_ERR Interface 1/1/49 link down\n"
                          "2026-03-05T12:53:11Z LOG_ERR Interface 1/1/49 link down")
    access["logs"] = logs(access["ip"], "show events -r", "2026-03-05T12:53:30Z LOG_WARN PoE power budget exceeded")
    devices = [core, access, wlc]
    return {"id": "sample", "devices": devices, "observations": topology(devices)}


def _local_location(root, snapshot):
    return root + "local-network" + ("?" + urlencode({"snapshot": snapshot}) if snapshot else "")


def setup(workspace, root, addresses, ssh, platform="cx", *, snapshot=None):
    context = {"snapshot": snapshot} if snapshot else {}
    sample = url(root, "local-network", example="1", **context)
    platform = platform if platform in PLATFORMS else "cx"
    body = ('<section class="net-start" id="local-start"><div class="section-head"><h2>Read local devices</h2>'
            f'<a href="{sample}">Explore a sample map</a></div>'
            '<div class="net-controls" role="group" aria-label="Connection method">' +
            "".join(f'<strong>{label}</strong>' if active else
                    f'<a class="button quiet" href="{url(root, "local-network", method=method, **context)}#local-start">{label}</a>'
                    for active, label, method in ((not ssh, "SNMPv3", "snmp"), (ssh, "SSH", "ssh"))) +
            (f'<a href="{url(root, "local-network", method="ssh", platform="wlc", **context)}#local-start">Audit a controller</a>'
             if not ssh else "") +
            '</div><p class="muted net-tail">Use a read-only account on your management network. '
            'Only listed addresses are contacted. Each run also checks available logs.</p>'
            '<div class="net-scope">')
    if ssh:
        body += ('<div class="net-preview" aria-live="polite">' +
                 "".join(f'<div data-net-platform="{key}"{"" if key == platform else " hidden"}>'
                         f'<strong>{label} · Read-only checks</strong><p>'
                         + " ".join(f'<code>{e(cmd)}</code>' for cmd in local_ssh.COMMANDS[key]) + '</p>'
                         + ('<p>Checks identity, LLDP neighbors and a log sample. AP counts, client sessions '
                            'and configuration compliance are not measured.</p>' if key == "wlc" else "")
                         + '</div>' for key, label in PLATFORMS.items()) + '</div>')
        body += ('<p class="net-trust"><strong>Before connecting</strong>Verify each IP’s SSH host key '
                 'independently and add it to <code>~/.ssh/known_hosts</code> on this computer first. '
                 'Use one platform per run.</p>')
    else:
        body += ('<h3>SNMPv3 privacy</h3><p>Use AES-128 privacy. For devices without the syslog MIB, '
                 'choose SSH to read logs.</p>')
    body += '</div>'
    if not (local_ssh if ssh else local_snmp).available():
        return (body + '<div class="net-install"><h3>Local packages required</h3>'
                '<p class="note">Install the optional local packages with the Python interpreter '
                'that launches this app, then restart it.</p><code>python -m pip install -r requirements-local.txt</code>'
                '</div></section>')
    if ssh:
        fields = ('<label>Platform<select name="platform">'
                  + "".join(f'<option value="{key}"{" selected" if key == platform else ""}>{label}</option>'
                            for key, label in PLATFORMS.items()) + '</select></label>'
                  '<label>SSH username<input name="username" required maxlength="64" autocomplete="off"></label>'
                  '<label>SSH password<input type="password" name="password" required maxlength="256" autocomplete="new-password"></label>')
    else:
        fields = ('<label>SNMPv3 username<input name="username" maxlength="32" required autocomplete="off"></label>'
                  '<label>Authentication<select name="algorithm"><option value="sha256">SHA-256</option>'
                  '<option value="sha1">SHA-1 (legacy)</option></select></label>'
                  '<label>Auth passphrase<input type="password" name="auth" required minlength="8" maxlength="128" autocomplete="new-password"></label>'
                  '<label>Privacy passphrase<input type="password" name="privacy" required minlength="8" maxlength="128" autocomplete="new-password"></label>')
    return (body + f'<form class="net-form" action="{root}local-network" method="post" autocomplete="off">'
            + hidden(csrf=workspace.csrf, action="ssh" if ssh else "collect", **context)
            + f'<label>Management IPs<textarea name="addresses" rows="3" spellcheck="false" required maxlength="2048" '
              f'placeholder="10.10.0.1&#10;10.10.0.2">{e(addresses)}</textarea>'
              f'<small>Up to {MAX_DEVICES} private IPv4 addresses, separated by lines or commas.</small></label>'
              f'<div class="net-credentials">{fields}</div>'
              '<label class="net-confirm"><input type="checkbox" name="authorized" value="yes" required>'
              'I have permission to read these devices.</label>'
              '<div><button type="submit">Collect inventory and LLDP</button></div>'
              '<p class="muted net-tail">Credentials are used in memory for this run. Decline browser password-saving prompts. '
              'A new result replaces the previous local map.</p></form>'
              + ("""<script>
(() => {
  const choice = document.querySelector('.net-form select[name=platform]');
  function preview() {
    const source = document.querySelector('.audit-sources [data-controller]');
    if (source && !choice.closest('details')) {
      if (choice.value === 'wlc') source.setAttribute('aria-current', 'location');
      else source.removeAttribute('aria-current');
    }
    document.querySelectorAll('[data-net-platform]').forEach(box => {
      box.hidden = box.dataset.netPlatform !== choice.value;
    });
  }
  choice.addEventListener('change', preview);
  window.addEventListener('pageshow', preview);
  preview();
})();
</script>""" if ssh else "") + '</section>')


def port(peer):
    return peer["local_port"] or f'LLDP port #{peer["local_number"]}'


def ssh_evidence(devices, focus, platform):
    """Keep gaps actionable without inserting peer-supplied output into the UI."""
    groups = []
    for i, device in enumerate(devices):
        checks = device.get("checks")
        if not checks:
            continue
        missing = sum(c["state"] not in ("Read", "No rows returned") for c in checks)
        groups.append((missing, i, device, checks))
    if not groups:
        return ""
    groups.sort(key=lambda t: -t[0])
    gaps = sum(bool(t[0]) for t in groups)
    title = "Controller audit" if platform == "wlc" else "SSH audit"
    body = (f'<section class="net-audit" id="ssh-evidence"><div class="section-head"><h2>{title}</h2>'
            f'<a href="#network-map">Jump to map</a></div>'
            f'<p><strong>{gaps}/{len(groups)} devices with gaps.</strong> Read means recognized output, '
            'not a health check. A missing reply does not mean there are no issues.</p>')
    for order, (missing, i, device, checks) in enumerate(groups):
        summary = badge(f"{missing} of {len(checks)} checks incomplete" if missing
                        else f"{len(checks)} replies recognized", "warn" if missing else "good")
        label = " · ".join(filter(None, (device.get("name"), device["ip"], device.get("role"))))
        body += (f'<details{" open" if not order and missing else ""}>'
                 f'<summary><strong>{e(label)}</strong>{summary}</summary>')
        if reason := device.get("error") or device.get("warning"):
            body += f'<p class="note">{e(reason)}</p>'
        body += '<ul class="net-checks">'
        for check in checks:
            state = check["state"]
            gap = state not in ("Read", "No rows returned")
            hint = CHECK_NOTES.get(state, "")
            body += (f'<li class="{"net-gap" if gap else "net-ok"}">'
                     f'{badge(state, "warn" if gap else "good" if state == "Read" else "neutral")}'
                     f'<code>{e(check["command"])}</code>' + (f'<small>{e(hint)}</small>' if hint else "") + '</li>')
        body += f'</ul><p><a href="{focus(i)}">Show {e(device["ip"])} on map</a></p></details>'
    return body + "</section>"


def render_report(workspace, root, report, query, sample):
    devices, observations = report["devices"], report["observations"]
    indexes = {device["ip"]: i for i, device in enumerate(devices)}
    context = {"snapshot": query["snapshot"]} if query.get("snapshot") else {}
    def focus(i):
        params = {"example": "1"} if sample else {"capture": report["id"]}
        return url(root, "local-network", **params, focus=i, **context) + "#network-map"

    selected = max(range(len(devices)), key=lambda i: len(devices[i]["neighbors"]))
    if sample or query.get("capture") == report["id"]:
        selected = int(query.get("focus", selected))
        if not 0 <= selected < len(devices):
            raise ValueError("Invalid local device.")
    current = devices[selected]
    links = [peer for peer in observations if peer["source"] == current["ip"]]
    if sample:
        back = url(root, "local-network", **context) if context else root + "local-network"
        body = f'<p class="note">Sample data · No devices contacted. <a href="{back}">Back to Local network</a></p>'
    else:
        heading = "Previous local result" if "method" in query or "platform" in query else "Local collection"
        body = (f'<div class="net-result-head"><div><strong class="net-control-title">{heading}</strong>'
                f'<small>Collected {e(report["finished"])}</small></div><div class="net-controls">'
                f'<a data-private-export download="private-local-network.json" class="button" href="{url(root, "local-network", download=report["id"])}">Download private JSON</a>'
                f'<form action="{root}local-network" method="post">'
                + hidden(csrf=workspace.csrf, action="clear", capture=report["id"], **context)
                + '<button type="submit" class="quiet">Clear results</button></form></div></div>')
    inventory = metrics([("Identified", f'{sum("error" not in d for d in devices)}/{len(devices)}', "Listed management IPs"),
                     ("LLDP rows", len(observations), "Each direction counted separately"),
                     ("Matched rows", sum(bool(p["target"]) for p in observations), "Unique chassis IDs")])
    task_count = sum(len(d.get("logs", {}).get("tasks", [])) for d in devices)
    checked = sum(d.get("logs", {}).get("status") == "Sampled" for d in devices)
    return_context = {"return_snapshot": context["snapshot"]} if context else {}
    tasks_url = url(root, "log-tasks", local=report["id"], **return_context)
    twin_url = url(root, "network-twin", **({"example": "1"} if sample else {"local": report["id"]}))
    body += (f'<div class="net-review-links"><span>{e(report.get("method", "Example"))} · Logs sampled on {checked}/{len(devices)} devices</span>'
             f'<a href="{twin_url}">Open network twin</a><a class="button primary" href="{tasks_url}">Review log tasks ({task_count})</a></div>')
    body += ssh_evidence(devices, focus, report.get("platform")) + inventory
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
    snapshot = query.get("snapshot")
    capture = query.get("capture")
    expired = not sample and capture and (not report or capture != report["id"])
    previous = (report or {}) if not expired else {}
    ssh = query.get("method", "ssh" if previous.get("method") == "SSH" else "") == "ssh"
    platform = query.get("platform", previous.get("platform", "cx"))
    controller = ssh and platform == "wlc" and not sample and not expired and not state["running"]
    body = intro(TITLE)
    body += audit_sources(root, snapshot, active="local" if controller else "", local_page=True)
    body += '<div class="net-map">'
    if expired:
        recovery = "Open latest local collection" if report else "Return to local network"
        body += ('<section><p class="note" role="alert">That map is no longer available. '
                 'Only the latest local collection is kept.</p>'
                 f'<p><a href="{e(_local_location(root, snapshot))}">{recovery}</a></p></section></div>')
        return page(TITLE, body, workspace.nav(snapshot, local_context=True), CSS)
    if message or (state["error"] and not sample):
        body += f'<p class="note" role="alert">{e(message or state["error"])}'
        if report and not sample:
            body += ' Showing the previous collection, not a new result.'
        body += '</p>'
    if state["running"] and not sample:
        body += (f'<section><h2>Collecting local inventory</h2><p role="status" id="net-status">{state["done"]} of {state["total"]} devices checked</p>'
                 f'<progress id="net-progress" aria-label="Devices checked" value="{state["done"]}" max="{state["total"]}"></progress>'
                 f'<p><a href="{e(_local_location(root, query.get("snapshot")))}">Refresh status</a></p></section>'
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
        # Explicit source changes start clean. Only the same-result retry
        # may prefill addresses; never point a controller read at old switches.
        if not sample:
            retry = bool(report and not message and "method" not in query and "platform" not in query)
            if retry and not addresses:
                addresses = "\n".join(d["ip"] for d in report["devices"])
            form = setup(workspace, root, addresses, ssh, platform, snapshot=query.get("snapshot"))
            if not retry:
                body += form
        if report:
            body += render_report(workspace, root, report, query, sample)
            if not sample and retry:
                body += '<details><summary>Start another collection</summary>' + form + '</details>'
    return page(TITLE, body + "</div>" + EXPORT_SCRIPT, workspace.nav(query.get("snapshot"), local_context=True), CSS)


def post_network(workspace, form):
    # This capture is return-navigation context only, never a device input.
    form = dict(form)
    snapshot = form.pop("snapshot", "")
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
        return render_network(workspace, {"method": form.get("action"), "platform": form.get("platform"),
                                          "snapshot": snapshot},
                              message=str(exc), addresses=form.get("addresses", ""))
    return Redirect(_local_location("/" + workspace.token + "/", snapshot))
