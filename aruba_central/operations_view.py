"""Five snapshot-bound operational workflows in the private workspace."""
import json
from collections import Counter
from dataclasses import dataclass

from .operations_review import (
    CSV_BYTES, SITE_CHECKS, SWITCH_FUNCTIONS, capture_time, replacement_review,
    reconcile_inventory, reconciliation_csv, site_readiness, unique_scopes,
)
from .workspace_catalog import OPERATION_TOOLS as TOOLS
from .workspace_ui import (badge, choice_list, e, icon, inspect, intro,
                           module_label, page, persona_label, pretty, table, tr)
from .workspace_views import load, select, url

RESULTS = {"match": ("Count-confirmed match", "good"), "different": ("Differences observed", "warn"),
           "unresolved": ("Evidence needed", "warn")}
RECONCILIATION = {
    "match": "Matched captured record", "different": "Fields differ",
    "asset_only": "Only in asset CSV", "captured_only": "Only in snapshot",
    "duplicate_serial": "Duplicate serial", "asset_serial_unknown": "Asset serial unavailable",
    "captured_serial_unknown": "Captured serial unavailable", "unresolved": "Captured fields unavailable",
}
PAGE_SIZE = 50

OPERATIONS_CSS = """
.operations-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:12px}
a.operation-card{display:grid;grid-template-columns:32px minmax(0,1fr) 16px;gap:12px;align-items:start;
  background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:16px;color:var(--text)}
a.operation-card:hover{background:var(--soft);border-color:var(--accent);text-decoration:none}
.operation-card strong,.operation-card small{display:block}.operation-card small{margin-top:3px}
.operation-icon{display:grid;place-items:center;width:32px;height:32px;border-radius:8px;background:var(--soft);color:var(--accent)}
.operation-card>.ui-icon{align-self:center;color:var(--accent);width:14px}
.operation-steps{display:grid;gap:8px;padding-inline-start:22px;margin:0}
.operation-actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:12px}
.operation-stack{display:grid;align-items:stretch;gap:12px}
.operation-stack label textarea{width:100%;font-size:13px}
.operation-stack label:has(input[type=file]){max-width:100%}.operation-stack input[type=file]{width:100%}
.operation-stack .choice-list{margin:0}.operation-fields{display:grid;gap:12px;max-width:780px}
.operation-stack .choice-row:is(:hover,:has(input:checked)) small{color:var(--text)}
.operation-pages{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px;align-items:center}
.operation-evidence{display:grid;gap:7px}.operation-evidence details{margin:0}
.operation-draft{white-space:pre-wrap;overflow-wrap:anywhere;font-family:inherit}
.operation-banner{margin-bottom:14px}
.operation-toolbar{margin-bottom:12px}.operation-toolbar .button{min-height:36px}
@media(max-width:540px){.operation-actions>.button,.operation-actions>button{min-height:40px}}
"""


@dataclass
class Download:
    body: str
    filename: str
    content_type: str = "text/plain; charset=utf-8"


@dataclass
class Redirect:
    location: str


def hidden(**values):
    return "".join(f'<input type="hidden" name="{e(key)}" value="{e(value)}">' for key, value in values.items())


# A native navigation to an attachment can lose its download in WebKit.
# Keep the server's preview and scope checks, and save only the expected attachment.
EXPORT_SCRIPT = """
<script>
(() => {
  const exports = new Map([
    ['export', 'private-inventory-reconciliation.csv'],
    ['download-private', 'private-change-ticket.txt'],
    ['download-redacted', 'redacted-change-ticket.txt']
  ]);
  document.addEventListener('click', event => {
    const link = event.target.closest('a[data-private-export][download]');
    if (!link || event.defaultPrevented || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
    event.preventDefault();
    saveAttachment(link, link.download, link.href, {}, 'Download unavailable. Reopen the current results.');
  });
  document.addEventListener('submit', event => {
    const form = event.target, button = event.submitter;
    if (!['asset-inventory', 'change-ticket'].includes(form.id) ||
        button?.name !== 'action' || !exports.has(button.value)) return;
    event.preventDefault();
    const filename = exports.get(button.value);
    const data = new URLSearchParams(new FormData(form));
    data.set('action', button.value);
    const retry = form.id === 'change-ticket'
      ? 'Download unavailable. Preview the current ticket again.'
      : 'Download unavailable. Reconcile the current inventory again.';
    saveAttachment(button, filename, form.getAttribute('action'), {method: 'POST', body: data}, retry);
  });
  async function saveAttachment(button, filename, target, settings, retry) {
    if (button.hasAttribute('aria-busy')) return;
    button.setAttribute('aria-busy', 'true');
    let status = button.nextElementSibling;
    if (!status?.hasAttribute('data-export-status')) {
      status = document.createElement('span');
      status.setAttribute('role', 'status');
      status.setAttribute('data-export-status', '');
      button.after(status);
    }
    status.textContent = 'Preparing download…';
    try {
      const response = await fetch(target, {
        ...settings, mode: 'same-origin', redirect: 'error', cache: 'no-store'
      });
      if (!response.ok || response.headers.get('Content-Disposition') !== 'attachment; filename="' + filename + '"') {
        throw new Error('Export unavailable');
      }
      const link = document.createElement('a');
      link.href = URL.createObjectURL(await response.blob());
      link.download = filename;
      link.hidden = true;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 10000);
      status.textContent = '';
    } catch {
      status.textContent = retry;
    } finally {
      button.removeAttribute('aria-busy');
    }
  }
})();
</script>"""


def view_page(body, workspace, name, mode):
    title = TOOLS[mode][0] if mode else "Operations"
    if mode in ("reconcile", "ticket"):
        body += EXPORT_SCRIPT
    return page("Operations", body, workspace.nav(name), OPERATIONS_CSS, context_title=title)


def load_operation(workspace, query):
    mode = query.get("mode", "")
    if mode and mode not in TOOLS:
        raise ValueError("Unknown operations tool.")
    title = TOOLS[mode][0] if mode else "Operations"
    loaded, empty = load(workspace, query, title, "operations", presets=False)
    return mode, loaded, empty


def render_operation(workspace, query):
    mode, loaded, empty = load_operation(workspace, query)
    if empty:
        return empty
    root, name, bundle, picker = loaded
    if not mode:
        cards = "".join(
            f'<a class="operation-card" href="{url(root, "operations", snapshot=name, mode=key)}">'
            f'<span class="operation-icon">{icon(glyph)}</span><span><strong>{e(title)}</strong>'
            f'<small>{e(description)}</small></span>{icon("chevron")}</a>'
            for key, (title, glyph, description, _) in TOOLS.items())
        return view_page(intro("Operations", "Prepare changes and review the evidence from saved snapshots.", picker)
                         + f'<nav class="operations-cards" aria-label="Operations tools">{cards}</nav>',
                         workspace, name, mode)
    if mode == "replace":
        return replacement_page(workspace, loaded, query)
    if mode == "inbox":
        return inbox_page(workspace, loaded, query)
    if mode == "reconcile":
        return reconciliation_page(workspace, loaded, {})
    if mode == "rollout":
        return rollout_page(workspace, loaded, {key: query[key] for key in ("persona",) if key in query})
    return ticket_page(workspace, loaded, {"q": query.get("q", "")})


def operation_intro(mode, picker):
    title, _, subtitle, _ = TOOLS[mode]
    return intro(title, subtitle, picker)


def notice(message):
    return f'<p class="note operation-banner" role="alert">{e(message)}</p>'


def outcome(state, *, gaps=False):
    label, tone = RESULTS[state]
    return badge(label, tone) + ('<small>Evidence gaps also present</small>' if gaps and state == "different" else "")


def snapshot_options(workspace, name):
    from .config_app import audit_files
    return [(path.name, path.name.removeprefix("config-audit-").removesuffix(".json"))
            for path in audit_files(workspace.directory) if path.name != name]


def device_key(persona, scope):
    return json.dumps((persona, scope), ensure_ascii=False, separators=(",", ":"))


def evidence_changes(check):
    if not check["changes"]:
        return "<p>No profile differences in the compared reads.</p>" if not check["gaps"] else "<p>Capture evidence is incomplete.</p>"
    shown = 20
    rows = []
    for change in check["changes"][:shown]:
        identity = change["identity"] or "Collection evidence"
        fields = [".".join(map(str, value["path"])) or "Profile body" for value in change.get("fields", [])[:8]]
        rows.append(f'<li><strong>{e(identity)}</strong> · {e(pretty(change["status"]))}'
                    + (f'<br><small>{e(", ".join(fields))}</small>' if fields else "") + "</li>")
    extra = len(check["changes"]) - len(rows)
    return "<ul>" + "".join(rows) + "</ul>" + (f"<p>{extra} additional observations. Open the source evidence for the full capture.</p>" if extra > 0 else "")


def replacement_page(workspace, loaded, query):
    from .config_app import read_audit
    from .central_tool import refresh_configuration_review
    root, name, bundle, picker = loaded
    mode = "replace"
    choices = unique_scopes(bundle, "device", functions=SWITCH_FUNCTIONS)
    devices = {device_key(persona, sid): (persona, sid, record) for (persona, sid), record in choices.items()}
    source_key = query.get("source", "")
    selected = devices.get(source_key)
    body = operation_intro(mode, picker)
    if not devices:
        return view_page(body + '<section class="empty">No unambiguous supported switch scopes were captured.</section>', workspace, name, mode)
    if source_key and selected is None:
        body += notice("The selected switch is unavailable in this snapshot. Choose another captured switch.")
    body += (f'<section class="filter-section"><form class="filter-bar" method="get" action="{root}operations">'
             + hidden(mode=mode, snapshot=name)
             + select("source", [("", "Choose a captured switch")] + sorted(
                 ((key, f'{record.get("name") or sid} · {persona_label(persona)} · {sid}') for key, (persona, sid, record) in devices.items()),
                 key=lambda pair: pair[1].casefold()), source_key, "Switch to replace")
             + '<button type="submit">Build checklist</button></form></section>')
    if selected is None:
        return view_page(body, workspace, name, mode)
    persona, source, _ = selected
    candidate, target = query.get("candidate", ""), query.get("target", "")
    snapshots = snapshot_options(workspace, name)
    candidates = {}
    after = None
    confirmed = query.get("confirmed") == "yes"
    before_time = capture_time(bundle.get("captured_at"))
    if candidate:
        try:
            if candidate not in dict(snapshots) or not confirmed:
                raise ValueError("Select another snapshot and confirm the same workspace tenant.")
            after = read_audit(workspace.directory, candidate)
            from .configuration_history import snapshot_identity_checks
            snapshot_identity_checks(bundle, after)
            after_time = capture_time(after.get("captured_at"))
            if not before_time or not after_time or after_time <= before_time:
                raise ValueError("Choose a later snapshot with a recorded capture time.")
            candidates = {sid: s for (_, sid), s in unique_scopes(after, "device", functions={persona}).items()}
            if not candidates:
                raise ValueError("No replacement candidates for this switch function were captured.")
            if target:
                after = refresh_configuration_review(after)
        except ValueError as exc:
            body += notice(str(exc))
            after = None
    try:
        report = replacement_review(bundle, after if target else None, persona, source, target if after is not None else "")
    except ValueError as exc:
        body += notice(str(exc))
        report = replacement_review(bundle, None, persona, source, "")
    reference = report["reference"].get("name") or source
    body += (f'<section><h2>Cutover checklist for {e(reference)}</h2><ol class="operation-steps">'
             '<li>Confirm the replacement serial, hardware model, firmware, site and group.</li>'
             '<li>Map old physical ports to replacement ports. Check uplinks, LAG membership and access or trunk VLANs.</li>'
             '<li>Review the saved profiles below alongside inherited settings, management reachability and your approved rollback.</li>'
             '<li>After cutover, collect a fresh snapshot and verify access, forwarding and the captured settings below.</li>'
             '</ol></section>')
    verification = ""
    if snapshots:
        verification = (f'<section><h2>Verify a replacement</h2><form class="filter-bar" method="get" action="{root}operations">'
                 + hidden(mode=mode, snapshot=name, source=source_key)
                 + select("candidate", [("", "Choose a later snapshot")] + snapshots, candidate, "Verification snapshot")
                 + f'<label><span><input type="checkbox" name="confirmed" value="yes" required{" checked" if confirmed else ""}> Same workspace tenant</span></label>'
                 '<button type="submit">Load replacement switches</button></form>')
        if candidates:
            verification += (f'<form class="filter-bar operation-actions" method="get" action="{root}operations">'
                     + hidden(mode=mode, snapshot=name, source=source_key, candidate=candidate, confirmed="yes")
                     + select("target", [("", "Choose a replacement")] +
                              [(sid, f'{record.get("name") or sid} · {sid}') for sid, record in candidates.items()],
                              target, "Replacement switch")
                     + '<button type="submit">Verify captured settings</button></form>')
        verification += "</section>"
    else:
        verification = '<p class="note">Collect a later snapshot to verify the replacement.</p>'
    rows = []
    comparing = report["candidate"] is not None
    if comparing:
        body += verification
        scopes_before, scopes_after = report["source_memberships"], report["candidate_memberships"]
        body += (f'<section><h2>Captured replacement checks</h2><p>{e(reference)} → '
                 f'{e(report["candidate"].get("name") or target)}</p>')
        if report["mixed"]:
            body += notice("A snapshot includes resumed evidence. Use fresh captures to verify the cutover.")
        membership = []
        for kind in ("site", "group"):
            left, right = scopes_before.get(kind), scopes_after.get(kind)
            verdict = "Evidence needed" if left is None or right is None else "Same captured scope" if left == right else "Scope changed"
            membership.append(f'{pretty(kind)}: {verdict}')
        body += f'<p class="muted">{e(" · ".join(membership))}</p>'
    else:
        body += '<section><h2>Saved profiles to review</h2>'
    for row in report["rows"]:
        module = row["module"]
        names = row["saved"]
        saved = (f'{len(names)} observed' if names or row["saved_counted"] else "Evidence needed")
        saved += "" if row["saved_counted"] or not names else " · incomplete count"
        old_link = url(root, "report", snapshot=name, persona=persona, scope=source, module=module, view="all")
        new_link = url(root, "report", snapshot=candidate, persona=persona, scope=target, module=module, view="all")
        content = (f'<h3>Saved profiles</h3><p>{e(", ".join(names[:30]) or "No positive profile observations")}</p>'
                   + (f'<p>{len(names) - 30} additional observed profiles.</p>' if len(names) > 30 else ""))
        actions = ""
        if module in bundle["results"][persona]["modules"]:
            actions += f'<a href="{old_link}">Open source capture</a>'
        cells = [e(module_label(module)), e(saved)]
        if comparing:
            for side, label in (("local", "Saved settings"), ("effective", "Effective settings")):
                check = row["checks"][side]
                cells.append(outcome(check["state"], gaps=check["gaps"]))
                content += f'<h3>{label}</h3>' + evidence_changes(check)
            if module in after["results"][persona]["modules"]:
                actions += f'<a href="{new_link}">Open replacement capture</a>'
        rows.append(tr(*cells, inspect(module_label(module), content + f'<div class="workspace-actions">{actions}</div>', "Review")))
    headers = ("Configuration", "Saved on source", *(("Saved check", "Effective check") if comparing else ()), "Review")
    body += table(headers, rows, search=True, mobile_records=True, export_csv=False) + "</section>"
    if not comparing:
        body += verification
    return view_page(body, workspace, name, mode)


def operation_binding(workspace, name, bundle, supplied=""):
    from .review_dispositions import snapshot_binding
    binding = snapshot_binding(workspace, name, bundle)
    if supplied and supplied != binding:
        raise ValueError("The snapshot changed. Reopen this tool and review the current capture.")
    return binding


def reconciliation_page(workspace, loaded, form):
    root, name, bundle, picker = loaded
    mode = "reconcile"
    body = operation_intro(mode, picker)
    submitted = form.get("action")
    # Undo browser form serialization before enforcing the editor byte limit.
    value = form.get("asset_csv", "").replace("\r\n", "\n")
    binding = operation_binding(workspace, name, bundle, form.get("binding", ""))
    records = None
    if submitted:
        try:
            records = reconcile_inventory(bundle, value)
        except ValueError as exc:
            body += notice(str(exc))
    filter_state = form.get("result", "")
    if filter_state not in ("", *RECONCILIATION):
        raise ValueError("Unknown reconciliation result filter.")
    if records is not None:
        operation_binding(workspace, name, bundle, binding)
        filtered = [row for row in records if not filter_state or row["state"] == filter_state]
        if submitted == "export":
            return Download(reconciliation_csv(filtered, RECONCILIATION), "private-inventory-reconciliation.csv",
                            "text/csv; charset=utf-8")
        offset = int(submitted[5:]) if submitted.startswith("page:") else 0
        if offset < 0 or offset % PAGE_SIZE or (offset and offset >= len(filtered)):
            offset = 0
        counts = Counter(row["state"] for row in records)
        body += (f'<section id="reconciliation-results"><h2>Inventory reconciliation</h2>'
                 f'<p><strong>{len(records)}</strong> reconciliation records · <strong>{counts["match"]}</strong> matched · '
                 f'<strong>{len(records) - counts["match"]}</strong> to review</p>'
                 '<p class="muted">Only in snapshot or CSV describes the two inputs. An incomplete capture can omit devices.</p>')
        rows = []
        for record in filtered[offset:offset + PAGE_SIZE]:
            asset, captured = record["asset"], record["captured"]
            detail = ", ".join(f"{pretty(key)} {status}" for key, status in record["fields"])
            if "duplicates" in record:
                left, right = record["duplicates"]
                detail = f"{left} in CSV · {right} in snapshot"
            def device_text(row):
                return "<br>".join(e(row[k]) for k in ("name", "site", "model") if row.get(k)) or "—"
            rows.append(tr(e(asset.get("serial") or captured.get("serial") or "Unavailable"),
                           badge(RECONCILIATION[record["state"]], "good" if record["state"] == "match" else "warn"),
                           device_text(asset), device_text(captured), e(detail or "—"),
                           e(f'CSV line {asset["row"]}' if asset.get("row") else "")))
        results = select("result", [("", "All results")] + list(RECONCILIATION.items()), filter_state, "Result")
        results = results.replace('<select ', '<select form="asset-inventory" ', 1)
        body += (f'<div class="filter-bar operation-toolbar">{results}'
                 '<button type="submit" class="quiet" form="asset-inventory" name="action" value="compare">Filter results</button>'
                 '<button type="submit" class="quiet" form="asset-inventory" name="action" value="export">Export filtered CSV</button></div>')
        body += table(("Serial", "Result", "Asset CSV", "Captured Central", "Review", "Source"), rows, mobile_records=True)
        if filtered:
            body += f'<div class="operation-pages"><span>Showing {offset + 1}–{offset + len(rows)} of {len(filtered)}</span>'
            for label, place in (("Previous", offset - PAGE_SIZE), ("Next", offset + PAGE_SIZE)):
                if 0 <= place < len(filtered):
                    body += f'<button type="submit" class="quiet" form="asset-inventory" name="action" value="page:{place}">{label}</button>'
            body += "</div>"
        body += "</section>"
    form_html = (f'<form id="asset-inventory" method="post" class="operation-stack" action="{root}operations">'
                 + hidden(csrf=workspace.csrf, mode=mode, snapshot=name, binding=binding)
                 + '<label>Open a CSV file<input id="operation-csv-file" type="file" accept=".csv,text/csv"></label>'
                 + '<p id="operation-csv-status" class="muted" role="status" hidden></p>'
                 + '<label>Or paste the CSV<textarea id="operation-asset-csv" name="asset_csv" rows="7" required '
                 + f'maxlength="{CSV_BYTES}" spellcheck="false" placeholder="serial,name,site,model">{e(value)}</textarea></label>'
                 + '<div><button type="submit" name="action" value="compare">Reconcile inventory</button></div></form>')
    body += '<section><h2>Asset CSV</h2><p class="muted">Required column: serial. Optional columns: name, site, model. Use UTF-8, up to 128 KiB and 5,000 rows.</p>'
    body += (f'<details><summary>Edit the source CSV</summary>{form_html}</details>' if records is not None else form_html)
    body += '</section>'
    body += f"""<script>
(()=>{{
const picker=document.getElementById('operation-csv-file');
const input=document.getElementById('operation-asset-csv');
const status=document.getElementById('operation-csv-status');
input.addEventListener('input',()=>{{picker.value='';status.hidden=true;}});
picker.addEventListener('change',async()=>{{
 const file=picker.files[0];if(!file)return;
 input.value='';
 status.hidden=false;status.textContent='Reading CSV…';
 try{{
   if(file.size>{CSV_BYTES})throw new Error();
   const value=new TextDecoder('utf-8',{{fatal:true}}).decode(await file.arrayBuffer());
   if(picker.files[0]!==file)return;
   if(value.includes('\\0'))throw new Error();
   input.value=value;status.textContent='CSV loaded. Select Reconcile inventory to compare.';
 }}catch{{
   if(picker.files[0]===file)status.textContent='Could not read the file. Choose a UTF-8 CSV of 128 KiB or less.';
 }}
}});
}})();
</script>"""
    return view_page(body, workspace, name, mode)


def rollout_page(workspace, loaded, form):
    root, name, bundle, picker = loaded
    mode = "rollout"
    body = operation_intro(mode, picker)
    site_scopes = unique_scopes(bundle, "site")
    counts = Counter(persona for persona, _ in site_scopes)
    functions = sorted(persona for persona, count in counts.items() if count > 1)
    if not functions:
        return view_page(body + '<section class="empty">At least two unambiguous site scopes for one device function are needed.</section>', workspace, name, mode)
    persona = form.get("persona", functions[0])
    if persona not in functions:
        raise ValueError("Choose a device function with at least two captured sites.")
    body += (f'<section class="filter-section"><form class="filter-bar" method="get" action="{root}operations">'
             + hidden(mode=mode, snapshot=name)
             + select("persona", [(p, persona_label(p)) for p in functions], persona, "Device function")
             + '<button type="submit">Show sites</button></form></section>')
    sites = sorted(((sid, f'{scope.get("name") or sid} · {sid}') for (function, sid), scope in site_scopes.items()
                    if function == persona), key=lambda option: option[1].casefold())
    reference = form.get("reference", "")
    targets = form.get("targets", [])
    checks = form.get("checks", "wireless" if "AP" in persona else "switching")
    binding = operation_binding(workspace, name, bundle, form.get("binding", ""))
    report = None
    if form.get("action") == "assess":
        try:
            report = site_readiness(bundle, persona, reference, targets, checks)
            operation_binding(workspace, name, bundle, binding)
        except ValueError as exc:
            body += notice(str(exc))
    if report:
        rows = []
        summary = Counter(row["state"] for row in report["rows"])
        body += (f'<section><h2>Rollout readiness</h2><p>Reference site: <strong>{e(dict(sites)[reference])}</strong> · '
                 f'{e(SITE_CHECKS[checks][0])}</p><p><strong>{summary["match"]}</strong> matching · '
                 f'<strong>{summary["different"]}</strong> with differences · <strong>{summary["unresolved"]}</strong> need evidence</p>'
                 '<p class="muted">This checks captured site settings. Deployment, device overrides, and operational health need separate validation.</p>')
        if report["unresolved_membership"]:
            body += f'<p class="note">{report["unresolved_membership"]} device scope observations have unresolved site membership for this function.</p>'
        for row in report["rows"]:
            details = []
            for module, check in row["modules"].items():
                links = []
                if module in bundle["results"][persona]["modules"]:
                    for label, scope in (("Reference site", reference), ("Target site", row["site"])):
                        href = url(root, "report", snapshot=name, persona=persona, module=module, scope=scope, view="all")
                        links.append(f'<a href="{href}">{label} evidence</a>')
                details.append(f'<h3>{e(module_label(module))}</h3>{outcome(check["state"], gaps=check["gaps"])}'
                               + evidence_changes(check) + '<div class="workspace-actions">' + "".join(links) + "</div>")
            rows.append(tr(e(row["name"]), outcome(row["state"], gaps=row["gaps"]),
                           str(row["devices"]), inspect(row["name"], "".join(details), "Review checks")))
        body += table(("Target site", "Result", "Observed members", "Review"), rows,
                      search=True, mobile_records=True, export_csv=False) + "</section>"
    setup = (f'<form method="post" class="operation-stack" action="{root}operations">'
             + hidden(csrf=workspace.csrf, mode=mode, snapshot=name, binding=binding, persona=persona, action="assess")
             + '<div class="filter-bar">' + select("reference", [("", "Choose a reference site")] + sites, reference, "Reference site")
             + select("checks", [(key, label) for key, (label, _) in SITE_CHECKS.items()], checks, "Requirements") + "</div>"
             + '<p class="muted">Select up to 50 distinct target sites. Select a different site for the reference.</p>'
             + choice_list([("Target sites", [(sid, label, label, "", sid in targets) for sid, label in sites])],
                           label="Target sites", placeholder="Find a site", attribute="data-operation-target", field="targets")
             + '<div><button type="submit">Assess rollout readiness</button></div></form>')
    body += f'<section><h2>Choose sites to compare</h2>{setup}</section>'
    return view_page(body, workspace, name, mode)


def inbox_context(workspace, loaded, query):
    _, name, bundle, _ = loaded
    previous = query.get("previous", "")
    if query.get("confirmed") != "yes" or previous not in dict(snapshot_options(workspace, name)):
        raise ValueError("Choose an earlier snapshot and confirm the same workspace tenant.")
    report, binding = workspace.drift_snapshot(name, bundle, previous)
    before, after, _ = report["capture_interval"]
    before, after = capture_time(before), capture_time(after)
    if before and after and before >= after:
        raise ValueError("The reference snapshot must have been captured before the current snapshot.")
    return report, binding


def inbox_page(workspace, loaded, query):
    from .history_view import OBSERVED_DRIFT, drift_control
    from .operations_inbox import change_window, inbox_items
    from .review_dispositions import STATES, read_database_dispositions
    root, name, _, picker = loaded
    mode = "inbox"
    body = operation_intro(mode, picker)
    snapshots = snapshot_options(workspace, name)
    if not snapshots:
        return view_page(body + '<section class="empty">Collect a second snapshot to review drift.</section>', workspace, name, mode)
    previous = query.get("previous", "")
    confirmed = query.get("confirmed") == "yes"
    start, end = query.get("start", ""), query.get("end", "")
    view = query.get("view", "needs-review")
    filters = {"needs-review": "Needs review", "all": "All changes", **STATES}
    if view not in filters:
        raise ValueError("Unknown drift inbox filter.")
    body += (f'<section class="filter-section"><form class="filter-bar" method="get" action="{root}operations">'
             + hidden(mode=mode, snapshot=name)
             + select("previous", [("", "Choose an earlier snapshot")] + snapshots, previous, "Previous snapshot")
             + f'<label><span><input type="checkbox" name="confirmed" value="yes" required{" checked" if confirmed else ""}> Same workspace tenant</span></label>'
             + select("view", list(filters.items()), view, "Review status")
             + '<button type="submit">Review changes</button>'
             + f'<details class="secondary-review-filters"{" open" if start or end else ""}><summary>Change window (UTC)</summary>'
             + '<div class="filter-bar">'
             + f'<label>Window starts (UTC)<input type="datetime-local" name="start" value="{e(start)}"></label>'
             + f'<label>Window ends (UTC)<input type="datetime-local" name="end" value="{e(end)}"></label>'
             + '</div></details></form></section>')
    if not previous:
        return view_page(body, workspace, name, mode)
    try:
        report, binding = inbox_context(workspace, loaded, query)
        relation = change_window(report["capture_interval"], start, end)
    except ValueError as exc:
        return view_page(body + notice(str(exc)), workspace, name, mode)
    all_items = list(inbox_items(report, binding))
    dispositions = read_database_dispositions(workspace.directory, (item["key"] for item in all_items))
    item = next((item for item in all_items if item["key"] == query.get("review")), None)
    if query.get("review") and item is None:
        body += notice("That review item is unavailable for the current snapshot pair.")
    common = dict(snapshot=name, previous=previous, confirmed="yes", binding=binding)
    inbox = dict(snapshot=name, mode=mode, previous=previous, confirmed="yes", view=view, start=start, end=end)
    if item:
        disposition = dispositions[item["key"]]
        body += (f'<section id="drift-inbox-review"><h2>Review {e(item["label"])}</h2>'
                 f'<p>{e(module_label(item["module"]))} · {e(pretty(item["status"]))}</p>'
                 + drift_control(root, common, item["kind"], item["index"], "Inspect comparison evidence")
                 + f'<form class="filter-bar operation-actions" action="{root}operations" method="post">'
                 + hidden(csrf=workspace.csrf, action="save-review", binding=binding, review=item["key"], **inbox)
                 + select("state", list(STATES.items()), disposition["state"], "Decision")
                 + f'<label>Review note<input type="text" name="note" maxlength="500" value="{e(disposition["note"])}"></label>'
                 + '<button type="submit">Save review decision</button></form></section>')
    def included(state):
        return view == "all" or state == view or (view == "needs-review" and state in {"open", "investigate"})
    filtered = [item for item in all_items if included(dispositions[item["key"]]["state"])]
    offset = int(query.get("offset", "0"))
    if offset < 0 or offset % PAGE_SIZE or (offset and offset >= len(filtered)):
        offset = 0
    evidence_gaps = sum(count for state, count in report["counts"].items() if state not in OBSERVED_DRIFT)
    drift_link = url(root, "drift", snapshot=name, previous=previous, confirmed="yes")
    body += (f'<section id="inbox-results"><div class="section-head"><h2>Change queue</h2>'
             f'<a href="{drift_link}">Open full snapshot comparison</a></div>'
             f'<p><strong>{len(filtered)}</strong> of <strong>{len(all_items)}</strong> change groups and observations · '
             f'<strong>{evidence_gaps}</strong> evidence gaps in the comparison</p>')
    if relation:
        body += f'<p class="note">{e(relation)}</p>'
    if report["capture_interval"][2]:
        body += '<p class="note">Resumed capture evidence can reflect earlier reads.</p>'
    if query.get("saved") == "yes":
        body += '<p role="status">Review decision saved.</p>'
    rows = []
    for item in filtered[offset:offset + PAGE_SIZE]:
        identity = e(item["label"])
        if item["gaps"]:
            identity += '<small>Includes evidence gaps</small>'
        link = url(root, "operations", **inbox, offset=offset, review=item["key"])
        state = dispositions[item["key"]]["state"]
        rows.append(tr(identity, e(module_label(item["module"])), e(pretty(item["status"])),
                       str(item["observations"]), str(item["devices"]) if item["devices"] is not None else "—",
                       badge(STATES[state], "good" if state in ("reviewed", "intentional") else "neutral"),
                       f'<a class="context-task-link" href="{link}#drift-inbox-review">Review</a>'))
    if rows:
        body += table(("Change", "Module", "Observation", "Reads", "Effective devices", "Review status", "Review"),
                      rows, mobile_records=True)
    else:
        body += '<p class="empty">No changes in this view.</p>'
    if filtered:
        body += f'<nav class="operation-pages" aria-label="Change queue pages"><span>Showing {offset + 1}–{offset + len(rows)} of {len(filtered)}</span>'
        for label, place in (("Previous", offset - PAGE_SIZE), ("Next", offset + PAGE_SIZE)):
            if 0 <= place < len(filtered):
                body += f'<a class="button" href="{url(root, "operations", **inbox, offset=place)}#inbox-results">{label}</a>'
        body += "</nav>"
    return view_page(body + "</section>", workspace, name, mode)


def save_inbox_review(workspace, loaded, form):
    from urllib.parse import urlencode
    from .operations_inbox import change_window, inbox_items
    from .review_dispositions import STATES, save_disposition
    root, name, _, _ = loaded
    report, binding = inbox_context(workspace, loaded, form)
    if (form["binding"] != binding or form["view"] not in ("all", "needs-review", *STATES)
            or not any(item["key"] == form["review"] for item in inbox_items(report, binding))):
        raise ValueError("The selected drift review item changed.")
    change_window(report["capture_interval"], form.get("start", ""), form.get("end", ""))
    save_disposition(workspace.directory, form["review"], form["state"], form["note"])
    retained = {key: form[key] for key in ("previous", "confirmed", "view", "start", "end") if form.get(key)}
    return Redirect(root + "operations?" + urlencode(dict(mode="inbox", snapshot=name, saved="yes", **retained)) + "#inbox-results")


def ticket_page(workspace, loaded, form):
    from .operations_ticket import CATEGORIES, TICKET_FIELDS, ticket_drafts, ticket_search
    from .review_dispositions import digest
    root, name, bundle, picker = loaded
    mode = "ticket"
    body = operation_intro(mode, picker)
    binding = operation_binding(workspace, name, bundle, form.get("binding", ""))
    submitted = form.get("action")
    selected = form.get("findings", [])
    keyword = form.get("q", "")
    matches, chosen = ticket_search(workspace, bundle, binding, selected, keyword)
    fields = {key: form.get(key, default).strip() for key, (_, default, _) in TICKET_FIELDS.items()}
    preview = ""
    if submitted in ("choose", "search"):
        if ((submitted == "choose" and not selected) or len(selected) > 30
                or len(set(selected)) != len(selected) or set(selected) != chosen.keys()):
            body += notice("Some selected findings are unavailable. Choose findings from the current snapshot.")
    elif submitted:
        try:
            if not 1 <= len(selected) <= 30 or len(set(selected)) != len(selected) or set(selected) != chosen.keys():
                raise ValueError("Choose between one and 30 distinct current findings.")
            if any(not fields[key] or len(fields[key]) > limit or any(
                ord(c) < 32 and c not in "\r\n\t" for c in fields[key]) for key, (_, _, limit) in TICKET_FIELDS.items()):
                raise ValueError("Complete the draft fields within the displayed limits.")
            draft, sharing = ticket_drafts(workspace, bundle, list(chosen.values()), fields, name)
            preview = digest([binding, sorted(selected), draft, sharing])
            operation_binding(workspace, name, bundle, binding)
            if submitted.startswith("download-"):
                if form.get("preview") != preview:
                    body += notice("The draft changed. Preview the updated version before downloading.")
                elif submitted == "download-redacted":
                    return Download(sharing, "redacted-change-ticket.txt")
                else:
                    return Download(draft, "private-change-ticket.txt")
            body += ('<section><h2>Redacted sharing preview</h2><p class="muted">Uses finding categories, aggregate counts and standard checklist text. Review before sharing.</p>'
                     f'<pre class="operation-draft" tabindex="0" role="region" aria-label="Redacted ticket text">{e(sharing)}</pre><div class="operation-actions">'
                     '<button type="submit" class="primary" form="change-ticket" name="action" value="download-redacted">Download redacted draft</button>'
                     '</div></section><section><details><summary>Private ticket preview</summary>'
                     f'<pre class="operation-draft" tabindex="0" role="region" aria-label="Private ticket text">{e(draft)}</pre><div class="operation-actions">'
                     '<button type="submit" form="change-ticket" name="action" value="download-private">Download private draft</button></div></details></section>')
        except ValueError as exc:
            body += notice(str(exc))
    body += '<section><h2>Choose findings</h2>'
    search = hidden(q=keyword)
    if len(matches) > 500 or keyword:
        search = ('<div class="filter-bar operation-toolbar">'
                  f'<label>Search all assessment findings<input type="search" name="q" value="{e(keyword)}" maxlength="160" placeholder="Profile, category, or device function"></label>'
                  '<button type="submit" name="action" value="search" formnovalidate>Find findings</button></div>')
    if len(matches) > 500:
        body += '<p class="note">Search to narrow the results. The picker shows up to 500 findings.</p>'
    if not matches and not chosen and not keyword:
        body += '<p class="empty">No matching assessment findings.</p></section>'
        return view_page(body, workspace, name, mode)
    if not matches:
        search += '<p class="muted" role="status">No matching assessment findings. Any existing selections are shown below.</p>'
    available = {**chosen, **dict(matches[:500])}
    choices = [(key, f'{row["profile"]} · {module_label(row["module"])} · {persona_label(row["persona"])} · {CATEGORIES[row["category"]]}',
                row["profile"], f'{module_label(row["module"])} · {persona_label(row["persona"])} · {CATEGORIES[row["category"]]}',
                key in selected) for key, row in available.items()]
    body += (f'<form id="change-ticket" class="operation-stack" method="post" action="{root}operations">'
             + hidden(csrf=workspace.csrf, snapshot=name, mode=mode, binding=binding, preview=preview)
             + search
             + choice_list([("Captured findings", choices)], label="Findings for the ticket", placeholder="Filter shown findings",
                           attribute="data-ticket-finding", field="findings")
             + f'<label>Ticket title<input type="text" name="title" value="{e(fields["title"])}" maxlength="{TICKET_FIELDS["title"][2]}" required></label>')
    changed_checks = any(fields[key] != TICKET_FIELDS[key][1] for key in ("rollout", "rollback", "validation"))
    body += f'<details class="context-help"{" open" if changed_checks else ""}><summary>Edit rollout, rollback and validation</summary><div class="operation-fields">'
    for key in ("rollout", "rollback", "validation"):
        label, _, limit = TICKET_FIELDS[key]
        body += f'<label>{e(label)}<textarea name="{key}" maxlength="{limit}" rows="3" required>{e(fields[key])}</textarea></label>'
    body += '</div></details><div><button type="submit" name="action" value="preview">Preview change ticket</button></div></form></section>'
    return view_page(body, workspace, name, mode)


def post_operation(workspace, form):
    query = {key: form[key] for key in ("snapshot", "mode")}
    mode, loaded, empty = load_operation(workspace, query)
    if empty:
        return empty
    action = form.get("action", "")
    common = {"snapshot", "mode", "action", "binding"}
    optional = set()
    if mode == "reconcile":
        required = {"asset_csv"}
        optional = {"result"}
        valid = action in {"compare", "export"} or action.startswith("page:") and action[5:].isascii() and action[5:].isdigit()
        process = reconciliation_page
    elif mode == "rollout":
        required = {"persona", "reference", "checks"}
        optional = {"targets"}
        valid = action == "assess"
        process = rollout_page
    elif mode == "inbox":
        required = {"previous", "confirmed", "view", "start", "end", "review", "state", "note"}
        valid = action == "save-review"
        process = save_inbox_review
    elif mode == "ticket":
        from .operations_ticket import TICKET_FIELDS
        required = set() if action == "choose" else {"q", "preview", *TICKET_FIELDS}
        optional = {"findings"}
        valid = action in {"choose", "search", "preview", "download-private", "download-redacted"}
        process = ticket_page
    else:
        raise ValueError("Unknown operations action.")
    required |= common
    if not valid or not required <= form.keys() <= required | optional or not form["binding"]:
        raise ValueError("Invalid operations form.")
    return process(workspace, loaded, form)
