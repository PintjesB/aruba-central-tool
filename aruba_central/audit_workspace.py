"""Source selection and review of the existing, cached audit summary.

This view has no network or file access. Saved counts are not recomputed from
reinterpreted evidence, and no new capture is started by following a link.
"""
from datetime import datetime
from urllib.parse import urlencode

from .workspace_ui import (dashboard_tasks, e, icon, intro, metrics, snapshot_picker,
                           tool_launcher)


def audit_sources(root, snapshot=None, *, active="central", local_page=False):
    """Native links let operators choose another source without posting any form."""
    context = {"snapshot": snapshot} if snapshot else {}
    home = (root + ("?" + urlencode(context) if context else "")) if local_page else ""
    controller = root + "local-network?" + urlencode({"method": "ssh", "platform": "wlc", **context})
    options = [
        ("central", "cloud", "Collect snapshot" if snapshot else "Aruba Central", "Aruba Central · Read-only" if snapshot else "Collect a read-only snapshot", home + "#snapshot-collection"),
        ("local", "wireless", "Local controller", "ArubaOS 8 via SSH", controller + "#local-start"),
        ("saved", "database", "Saved snapshots", "Review offline", home + "#saved-snapshots"),
    ]
    links = []
    for key, glyph, label, caption, href in options:
        current = ' aria-current="location"' if key == active else ""
        marker = ' data-controller' if key == "local" else ""
        links.append(f'<a href="{e(href)}" aria-label="{label}"{current}{marker}>'
                     f'{icon(glyph)}<span><strong>{label}</strong><small>{caption}</small></span></a>')
    return '<nav class="audit-sources" aria-label="Audit source">' + "".join(links) + '</nav>'


# A small diagram of a sample network, fully local and intentionally unlabelled:
# it is illustrative, never a topology or status claim about the active site.
SAMPLE = """
<svg class="sample-network" viewBox="0 0 360 112" fill="none" stroke-linecap="round"
     stroke-linejoin="round" stroke-width="1.7" aria-hidden="true">
  <g stroke="#62d9c2"><path d="M66 56h54l17-17h39m0 0h44l18 17h56"/>
    <path d="M120 56l18 18h33l18 18h51" stroke-dasharray="4 5"/>
    <circle cx="120" cy="56" r="3" fill="#8df9da"/><circle cx="237" cy="56" r="3" fill="#8df9da"/>
  </g>
  <g stroke="#84e0cf" fill="#143d49">
    <rect x="34" y="41" width="38" height="30" rx="8"/>
    <rect x="151" y="22" width="58" height="34" rx="9"/>
    <rect x="290" y="41" width="36" height="30" rx="8"/>
    <circle cx="242" cy="92" r="9" stroke="#fdc779"/>
  </g>
  <g stroke="#ddfbf6"><path d="M44 53q9-9 18 0m-15 4q6-6 12 0m-9 4q3-3 6 0"/>
    <path d="M159 32h42m-40 12v4m6-4v4m6-4v4m6-4v4m14-2h6"/>
    <path d="M298 49h20v10h-20zm5 15h10m-5-5v5"/>
  </g>
</svg>"""


def start_screen(root, connection):
    return (intro("Start an audit") + audit_sources(root)
            + '<div class="audit-start" data-no-section-index>'
              '<section class="first-collection" id="snapshot-collection" tabindex="-1">'
              '<h2>Connect to Central</h2><p class="muted">Read configuration without changing it.</p>'
            + connection
            + f'<a class="other-local" href="{root}local-network">{icon("scopes")}'
              'Read local switches and controllers without Central</a></section>'
              '<div class="audit-guide"><section class="sample-launch">'
            + SAMPLE + '<h2>Explore a sample network</h2>'
              '<p>Follow a link, inspect a controller or review a log task. No credentials or devices needed.</p>'
              f'<a href="{root}local-network?example=1">Open sample map {icon("arrow")}</a></section>'
              '<section id="saved-snapshots" tabindex="-1"><h2>Saved snapshots</h2>'
              '<p class="muted">No snapshots yet. Open the workspace containing your '
              '<code>config-audit-*.json</code> files, or collect a snapshot here. '
              'Keep each customer in a separate workspace.</p></section></div></div>')


def capture_summary(bundle, total, tenant, name):
    captured = bundle.get("captured_at")
    try:
        date = datetime.fromisoformat(captured)
    except (TypeError, ValueError):
        when = "Capture date unavailable"
    else:
        label = f"{date:%d %b %Y, %H:%M} {date.tzname() or ''}".rstrip()
        when = f'Captured <time datetime="{e(captured)}">{e(label)}</time>'
    label = f'<strong>{e(tenant)}</strong> · ' if tenant else ""
    return (f'<p class="snapshot-summary muted">{label}{when} · '
            f'{total} saved {"snapshot" if total == 1 else "snapshots"}'
            f'<span class="capture-name">{e(name)}</span></p>')


def coverage_card(root, name, bundle):
    qualified, total = bundle["qualified_count"], bundle["coverage_count"]
    gap = total - qualified
    counts = f"{qualified} of {total} module reads fully qualified"
    if not total:
        counts = "No module reads recorded"
        note = "Coverage is unknown for this snapshot."
    elif gap:
        note = f'{gap} {"read is" if gap == 1 else "reads are"} incomplete or unavailable.'
    else:
        note = "Only recorded reads are included. Full configuration coverage is not verified."
    meter = (f'<div class="coverage-meter" aria-hidden="true">'
             f'<span style="width:{100 * qualified / total:.2f}%"></span></div>') if total else ""
    link = (f'<a href="{e(root + "coverage?" + urlencode({"snapshot": name}))}">'
            f'Inspect coverage {icon("arrow")}</a>') if bundle["findings_available"] else ""
    return ('<section class="coverage-focus"><h2>Data coverage</h2>'
            f'<p class="coverage-label">{counts}</p>{meter}'
            f'<p class="coverage-note">{note}</p>{link}</section>')


def consolidation_card(root, name, counts):
    categories = (("remove_override", "Matching Global profiles", "Review lower-scope copies"),
                  ("promote_local", "Repeated local profiles", "Consolidate repeated definitions"),
                  ("reuse_library", "Matching Library profiles", "Reuse an existing definition"))
    total = sum(counts.get(key, 0) for key, _, _ in categories)
    advisor = root + "advisor?" + urlencode({"snapshot": name})
    rows = []
    for key, label, description in categories:
        count = counts.get(key, 0)
        rows.append(f'<a class="opportunity-row" href="{e(advisor + "&finding=" + key)}">'
                    f'<div><strong>{label}</strong><small>{description}</small></div>'
                    f'<div class="opportunity-meter"><span style="width:{100 * count / max(1, total):.2f}%"></span></div>'
                    f'<b>{count}</b>{icon("chevron")}</a>')
    return ('<section class="overview-focus"><div class="focus-lead">'
            '<h2>Consolidation</h2>'
            f'<p class="focus-stat"><strong>{total}</strong> {"opportunity" if total == 1 else "opportunities"} to review</p>'
            f'<a href="{e(advisor)}">Review opportunities {icon("arrow")}</a></div>'
            '<div class="overview-breakdown">' + "".join(rows) + '</div></section>')


def review_screen(root, files, name, bundle, tenant, state, connection):
    picker = snapshot_picker(root, "", files, name)
    available = bundle["findings_available"]
    if available:
        report = root + "assessment?" + urlencode({"snapshot": name, "mode": "customer-report"})
        finding = root + "assessment?" + urlencode({"snapshot": name})
        picker += ('<div class="audit-actions">'
                   f'<a class="button" href="{e(report)}">{icon("report")} Open private report</a>'
                   f'<a class="button primary" href="{e(finding)}">Review findings {icon("arrow")}</a></div>')
    body = intro("Snapshot review", action=picker) + capture_summary(bundle, len(files), tenant, name)
    body += audit_sources(root, name, active="saved")
    body += ('<div class="audit-collection" data-no-section-index>'
             f'<details class="connection-details"{" open" if state != "idle" else ""}>'
             f'<summary id="snapshot-collection">Collect a new snapshot</summary>{connection}</details></div>')
    body += '<div class="overview-layout audit-review">' + coverage_card(root, name, bundle)
    if available:
        body += consolidation_card(root, name, bundle["counts"])
    else:
        body += ('<section><h2>Detailed review unavailable</h2>'
                 '<p>This snapshot lacks the local or effective configuration needed to assess findings. '
                 'Choose another saved snapshot or collect a new one.</p>'
                 '<a class="button" href="#snapshot-collection">Start a fresh collection</a></section>')
    body += '</div>'
    cards = [
        ("Devices", bundle["device_count"], "Captured inventory", "scopes", {"kind": "device"}),
        ("Configuration scopes", bundle["scope_count"], "Browse membership evidence", "scopes", {"mode": "membership"}),
        ("Library profiles", bundle["library_count"], "Observed definitions", "library", {}),
    ]
    inventory = []
    for label, count, note, route, params in cards:
        item = (label, count, note)
        if available:
            item += (root + route + "?" + urlencode({"snapshot": name, **params}),)
        inventory.append(item)
    if available:
        body += dashboard_tasks(root, name)
    body += metrics(inventory)
    if available:
        body += tool_launcher(root, name)
    return body


SOURCE_CSS = """
.audit-sources{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-bottom:16px}
.audit-sources a{min-width:0;display:flex;align-items:center;gap:12px;padding:13px 16px;
  color:var(--text);background:var(--surface);border:1px solid var(--line);border-radius:11px;
  transition:border-color .15s}
.audit-sources a:hover,.audit-sources [aria-current]{background:var(--soft);border-color:var(--accent);text-decoration:none}
.audit-sources a[aria-current] strong,.audit-sources .ui-icon{color:var(--accent)}
.audit-sources strong,.audit-sources small{display:block}
.audit-sources small{color:var(--text);font-size:12px}
.audit-sources .ui-icon{width:24px;height:24px}
@media(max-width:980px){
  .audit-sources a{padding:10px;gap:8px;font-size:13px}
  .audit-sources small{display:none}
}
@media(max-width:560px){
  .audit-sources{gap:6px;margin-bottom:12px}
  .audit-sources a{flex-direction:column;text-align:center;justify-content:center;gap:4px;
    font-size:12px;line-height:1.2;padding:8px 4px;overflow-wrap:anywhere}
  .audit-sources .ui-icon{width:18px;height:18px}
}
"""

HOME_CSS = SOURCE_CSS + """
#main-content:has(.audit-start){max-width:1280px}
#main-content:has(.audit-review){max-width:1500px}
.audit-start{display:grid;grid-template-columns:minmax(0,1.8fr) minmax(270px,1fr);gap:20px;align-items:start}
.audit-start .first-collection{max-width:none;padding:clamp(20px,2vw,32px)}
.audit-start .connection-setup{max-width:none}
.audit-start h2{margin-bottom:6px}
.audit-start .first-collection>p{margin-bottom:18px}
.audit-start .other-local{display:flex;align-items:center;gap:9px;padding-top:16px;
  margin-top:12px;border-top:1px solid var(--line);font-size:13px;font-weight:600}
.audit-guide{min-width:0}
.audit-guide p:last-child{margin:0}
.audit-guide .sample-launch{background:#102b38;color:#f5fbff;border-color:#1d4656;overflow:hidden}
.sample-launch p{color:#c6d9e3;font-size:13px;max-width:45ch}
.sample-launch a{color:#8df9da;display:inline-flex;align-items:center;gap:6px;font-weight:650;min-height:32px}
.sample-launch a:focus-visible{outline-color:#8df9da}
.sample-network{display:block;width:100%;height:auto;max-height:138px;margin-bottom:14px;
  background:radial-gradient(#42616c 0.75px,transparent 1px) 0 0/14px 14px}
#snapshot-collection,#saved-snapshots{scroll-margin-top:94px;overflow-wrap:anywhere}
.audit-collection .connection-details{overflow-wrap:anywhere}
.audit-start :is(#snapshot-collection,#saved-snapshots):focus-visible{outline:2px solid var(--accent)}
.audit-actions{display:flex;flex-wrap:wrap;gap:8px}
.snapshot-summary strong{color:var(--text)}
.capture-name{display:inline-block;font-size:12px;max-width:100%;margin-left:10px;overflow-wrap:anywhere}
@media(max-width:820px){.capture-name{display:block;margin-left:0}}
.audit-collection{margin-bottom:16px}
.audit-collection .connection-details{padding:12px 16px;border:1px solid var(--line);border-radius:10px;
  background:var(--surface)}
.audit-collection .connection-details:not([open]){margin:0}
.audit-collection .connection-details>summary{font-size:13px}
.audit-collection .connection-details[open]{padding:var(--space-panel)}
.audit-review.overview-layout{grid-template-columns:minmax(235px,1fr) minmax(0,2fr)}
.audit-review .coverage-focus,.audit-review .overview-focus{padding:var(--space-panel)}
.audit-review .coverage-meter{background:var(--line)}
.audit-review .coverage-note{font-size:13px}
.audit-review .focus-lead a{display:inline-flex;gap:6px;align-items:center;font-size:13px;font-weight:650}
@media(max-width:1140px){
  .audit-review.overview-layout{grid-template-columns:minmax(0,1fr)}
}
@media(max-width:1000px){
  .audit-start{grid-template-columns:minmax(0,1fr);gap:0}
  .audit-guide{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;align-items:start}
}
@media(max-width:600px){
  .audit-guide{grid-template-columns:minmax(0,1fr);gap:0}
  .audit-start .first-collection{padding:16px}
  .audit-start .first-collection>p{margin-bottom:10px}
  .audit-actions{width:100%;display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
  .audit-actions .button{white-space:normal;text-align:center;padding:8px;min-height:42px}
  .audit-actions .ui-icon{display:none}
  #main-content:has(.audit-start) .page-intro{margin-bottom:12px}
}
"""
