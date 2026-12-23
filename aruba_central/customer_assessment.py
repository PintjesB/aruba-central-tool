"""Printable aggregate assessment, separate from raw engineering evidence."""
from .workspace_ui import e, page
from .workspace_views import load, url


def report_view(workspace, query, *, standalone=False):
    loaded, empty = load(workspace, query, "Configuration assessment", "assessment")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    report = workspace.assessment_snapshot(bundle)
    coverage = report["coverage"]
    expected, parsed, confirmed = (coverage.get(key, 0) for key in ("expected", "parsed", "count_confirmed"))
    actions, engineering, assignments = (report[k] for k in ("actions", "engineering", "assignments"))
    from .customer_qualification_report import customer_qualification
    qualification = customer_qualification(bundle)
    total = qualification["totals"]
    qualified = total[2] + total[3]
    named_expected = total[1]
    opportunities = [
        ("Matching local overrides", actions.get("remove_override", 0), "Confirm nearest inherited definitions and dependencies."),
        ("Repeated local profiles", actions.get("promote_local", 0), "Review a common scope or reusable Library profile."),
        ("Matching Library profiles", actions.get("reuse_library", 0), "Review assignments and effective configuration."),
        ("Duplicate Library definitions", engineering["duplicate_groups"], "Retain a canonical name based on observed usage."),
        ("Repeated port settings", engineering["repeated_port_groups"], "Review shared settings while retaining port identities."),
        ("Profiles with returned field differences", report["variants"]["returned_difference_groups"], "Review actual returned differences; verify intended exceptions and function applicability."),
    ]
    gaps = [
        ("Reference observations requiring investigation", engineering["references_requiring_investigation"], "Review exact unresolved dependencies; conditional NAC observations are counted separately.", "Prerequisite"),
        ("Unresolved variant conflict groups", report["variants"]["unresolved_conflict_groups"], "Review collection versus keyed differences; consistent count omissions and zero-count-only membership gaps are excluded here, but raw safety checks remain.", "Prerequisite"),
        ("Contextual reference observations", engineering["contextual_reference_observations"], "Contextual evidence or applicability review; not a verified binding or a defect.", "Review"),
        ("Evidence-only variant groups", report["variants"]["evidence_only_groups"], "Omitted/null fields, consistent count omissions or zero-count membership gaps; no differing non-null returned values established.", "Review"),
        ("Assignments with unresolved scope", assignments["unknown_scopes"], "Validate scope membership and intended recipients.", "Prerequisite"),
        ("Contradictory policy bodies", report["policy_rules"]["individual_conflict_groups"], "Resolve conflicting observations before rule interpretation.", "Prerequisite"),
        ("Unsupported policy rule evidence", report["policy_rules"]["groups_with_unsupported_rules"], "Qualify rule schema and predicate interpretation.", "Prerequisite"),
        ("Unparsed structured scope views", expected - parsed, "Resolve failed or unqualified reads.", "Coverage"),
        ("Parsed views without count confirmation", parsed - confirmed, "Validate collection completeness.", "Coverage"),
        ("Ambiguous structured views", coverage.get("ambiguous_views", 0), "Subset of unparsed views; resolve duplicate scope or collection identities.", "Coverage"),
        ("Individual-only name mismatches", report["identity_collisions"].get("individual_only_groups", 0), "Review individual responses without inferring aliases.", "Review"),
        ("Similar exact profile identity groups", report["identity_collisions"]["groups"], "Preserve distinct names; investigate name collisions.", "Review"),
        ("Conditional NAC enforcement observations", engineering["conditional_nac_observations"], "Review potential consumers; actual authorization and applicability remain unverified.", "Review"),
    ]
    body = '<article class="customer-report">'
    body += '<div class="report-actions">'
    if not standalone:
        body += f'<a href="{url(root,"assessment",snapshot=name)}">Return to engineering assessment</a> <a href="{url(root,"customer-assessment-xlsx",snapshot=name)}">Export Excel</a>'
    body += '<button type="button" id="print-assessment">Print / save PDF</button></div>'
    body += '<header class="customer-masthead"><h1>Network configuration assessment</h1><p>What this snapshot shows about the configuration, what could be simplified and what still needs checking.</p><small>Capture: '+e(report.get("captured_at") or "Capture timestamp unavailable")+'</small></header>'
    body += '<section class="customer-section"><h2>Executive overview</h2><div class="report-kpis">'
    for label,value,note,tone in (
        ("Devices, by function",f'{report["device_function_pairs"]:,}',"Captured inventory","neutral"),
        ("Consolidation groups",f'{report["consolidation"]["groups"]:,}',"Review candidates, not approved changes","opportunity"),
        ("Reads with a confirmed total",percent(qualified,named_expected),f'{qualified:,} of {named_expected:,} expected, including Library',"confirmed"),
        ("Reads without a confirmed total",f'{named_expected-qualified:,}',"Evidence incomplete; not a defect count","gap")):
        body += f'<div class="report-kpi {tone}"><span>{e(label)}</span><strong>{e(value)}</strong><small>{e(note)}</small></div>'
    body += '</div><div class="report-notice"><strong>Review only, not a deployment approval</strong><p>Configuration evidence supports investigation, not verified savings, compliance or safe removals. Resolve relevant prerequisites before proposing changes.</p></div></section>'
    body += '<section class="customer-section"><h2>How complete the snapshot is</h2><div class="report-coverage-grid"><div><h3>Every expected read</h3><p class="report-muted">All supported profile types across the captured scopes, including Library.</p>'
    segments = [("Settings read, total confirmed",total[2],"confirmed"),("Empty, total confirmed",total[3],"confirmed-empty"),
                ("Settings read, total not confirmed",total[4],"partial"),("Empty, not confirmed",total[5],"gap"),
                ("Partly read",total[6],"partial"),("Not usable or not collected",total[7],"other")]
    body += '<div class="report-stack" role="img" aria-label="'+e("; ".join(f"{label}: {n}" for label,n,_ in segments))+'">'
    for label,n,tone in segments:
        if n and named_expected:
            body += f'<span class="{tone}" style="flex:{n}"></span>'
    body += '</div><div class="report-legend">'
    for label,n,tone in segments:
        body += f'<div><span class="report-swatch {tone}"></span><span>{e(label)}</span><strong>{n:,}</strong><small>{percent(n,named_expected)}</small></div>'
    body += '</div><p class="report-muted">Reads outside the expected set: '+f'{total[8]:,}'+'. These are not counted above.</p></div><div><h3>Site, group and device reads</h3><p class="report-muted">Scopes only. Library is not included.</p>'
    body += coverage_bar("Read",parsed,expected,"opportunity")+coverage_bar("Total confirmed",confirmed,expected,"confirmed")
    body += '<p class="report-muted">'+e(qualification["limitation"])+' Detailed module rows are included in Excel.</p></div></div></section>'
    body += '<section class="customer-section"><h2>Optimization opportunities</h2><p class="report-muted">Ranked by observed group count, not expected savings or change priority.</p><div class="report-opportunities">'
    largest=max((n for _,n,_ in opportunities),default=0)
    for label,n,action in sorted(opportunities,key=lambda row:-row[1]):
        if n:
            body += '<div class="report-opportunity">'+coverage_bar(label,n,largest,"opportunity",ratio=False)+'<p>'+e(action)+'</p></div>'
    body += '</div>' + zero_observations([label for label,n,_ in opportunities if not n]) + '</section>'
    body += '<section class="customer-section"><h2>Evidence gaps and validation</h2><p class="report-muted">Prerequisites must be resolved when relevant to the selected change. Categories are review purposes, not assessed risk severities.</p>'
    for category in ("Prerequisite","Coverage","Review"):
        body += '<h3>'+e(category)+'</h3><div class="report-findings">'
        category_rows = sorted((g for g in gaps if g[3]==category),key=lambda row:-row[1])
        for label,n,action,kind in category_rows:
            if n:
                tone="gap" if category=="Prerequisite" else "partial"
                body += f'<div class="report-finding {tone}"><strong class="report-finding-count">{n:,}</strong><div><strong>{e(label)}</strong><p>{e(action)}</p></div></div>'
        body += '</div>' + zero_observations([label for label,n,_,_ in category_rows if not n])
    body += '<p class="report-muted">Zero counts describe recorded observations, not verified absence.</p></section><section class="customer-section report-execution"><h2>Recommended execution approach</h2><div class="report-steps">'
    for number,(label,note) in enumerate((
        ("Qualify evidence","Resolve evidence gaps relevant to each proposed change."),
        ("Review dependencies","Confirm intended recipients, inherited configuration and dependencies."),
        ("Approve the preview","Approve the desired configuration and validate individual change previews."),
        ("Verify the result","Perform separately authorized changes and verify a fresh capture.")),1):
        body += f'<div><span>{number}</span><strong>{e(label)}</strong><p>{e(note)}</p></div>'
    body += '</div><p class="report-muted">Counts can overlap and must not be summed as unique defects or safe removals. This report contains aggregate observations only, not device names, profile bodies, addresses or credentials.</p>'
    if (report.get("checkpoint") or {}).get("mixed_capture_times"):
        body += '<div class="report-notice"><strong>Evidence limitation</strong><p>This capture reuses observations from different collection times. It is not valid for remediation verification.</p></div>'
    body += '</section></article><script>document.getElementById("print-assessment").addEventListener("click",()=>window.print());</script>'
    if standalone:
        return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Network configuration assessment</title><style>'+REPORT_CSS+PRINT_CSS+'</style></head><body class="standalone-report"><main>'+body+'</main></body></html>'
    return page("Configuration assessment", body, workspace.nav(name), extra_css=REPORT_CSS+PRINT_CSS)


def zero_observations(labels):
    if not labels:
        return ""
    return '<p class="report-zero-summary"><strong>0 recorded for each:</strong> ' + "; ".join(e(label) for label in labels) + '.</p>'


def percent(value,total):
    return f"{100*value/total:.1f}%" if total else "Not available"


def coverage_bar(label,n,total,tone,*,ratio=True):
    width=100*n/total if total else 0
    text=f"{n:,} / {total:,} ({percent(n,total)})" if ratio else f"{n:,}"
    return (f'<div class="report-bar-row"><div><strong>{e(label)}</strong><span>{e(text)}</span></div>'
            f'<div class="report-bar" aria-hidden="true"><span class="{tone}" style="width:{min(100,max(0,width)):.4f}%"></span></div></div>')


REPORT_CSS = """
.standalone-report { margin:0; background:#fff; color:#1c2430; font:14px/1.5 "Segoe UI Variable Text","Segoe UI",Inter,system-ui,sans-serif; }
.standalone-report main { max-width:1100px; margin:auto; padding:28px 24px 40px; }
.customer-report { --r-ink:var(--text,#1c2430); --r-muted:var(--muted,#566171); --r-border:var(--line,#d9dee5); --r-soft:var(--bg,#f1f3f6);
  --r-accent:var(--accent,#8a2768); --r-good:var(--green,#1c6b40); --r-warn:var(--warn,#855310); --r-warn-bg:var(--warn-bg,#fcf0d8);
  --r-label:var(--font-label,Bahnschrift,"DIN Alternate","Segoe UI Variable Display","Segoe UI",Inter,system-ui,sans-serif); color:var(--r-ink); line-height:1.5; min-width:0; max-width:1100px; }
.customer-report * { box-sizing:border-box; }
.customer-report p a { color:var(--r-accent); }
.customer-report .report-actions { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:20px; align-items:center; }
.customer-report .report-actions a,.customer-report .report-actions button { display:inline-flex; align-items:center; min-height:36px; padding:7px 13px; border:1px solid var(--r-border); border-radius:5px; background:transparent; color:var(--r-ink); text-decoration:none; font:inherit; font-size:12px; font-weight:600; cursor:pointer; }
.customer-report .report-actions :is(a,button):hover { border-color:var(--r-accent); color:var(--r-accent); }
.customer-report .customer-masthead { display:block; border-left:8px solid var(--r-accent); padding:2px 0 2px 18px; margin-bottom:24px; }
.customer-report .customer-masthead h1 { font:600 clamp(24px,3vw,34px)/1.15 var(--r-label); color:var(--r-ink); margin:0; }
.customer-report .customer-masthead p { margin:8px 0 6px; max-width:68ch; color:var(--r-muted); }
.customer-report .customer-masthead small { color:var(--r-muted); font-size:12px; font-weight:600; }
.customer-report .customer-section { background:none; border:0; border-top:1px solid var(--r-border); border-radius:0; padding:20px 0 24px; margin:0; color:var(--r-ink); }
.customer-report h2 { font:600 20px/1.25 var(--r-label); color:var(--r-ink); margin:0 0 12px; }
.customer-report h3 { font-size:14px; color:var(--r-ink); margin:16px 0 8px; }
.customer-report .report-muted { font-size:13px; color:var(--r-muted); margin:8px 0; max-width:80ch; }
.customer-report .report-zero-summary { font-size:13px; color:var(--r-muted); line-height:1.55; margin:10px 0; overflow-wrap:anywhere; }
.customer-report .report-kpis { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:24px; }
.customer-report .report-kpi { display:flex; flex-direction:column; gap:3px; min-width:0; }
.customer-report .report-kpi strong { order:-1; font:600 clamp(24px,2.6vw,34px)/1.1 var(--r-label); font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
.customer-report .report-kpi span { font-size:13px; font-weight:600; overflow-wrap:anywhere; min-width:0; }
.customer-report .report-kpi small { font-size:12px; color:var(--r-muted); overflow-wrap:anywhere; min-width:0; }
.customer-report .report-kpi.opportunity strong { color:var(--r-accent); }
.customer-report .report-kpi.confirmed strong { color:var(--r-good); }
.customer-report .report-kpi.gap strong { color:var(--r-warn); }
.customer-report .report-notice { margin-top:18px; padding:10px 14px; background:var(--r-warn-bg); border-left:3px solid var(--r-warn); color:var(--r-ink); }
.customer-report .report-notice p,.customer-report .report-opportunity p,.customer-report .report-finding p,.customer-report .report-steps p { margin:3px 0 0; font-size:13px; }
.customer-report .report-coverage-grid { display:grid; grid-template-columns:1.25fr 1fr; gap:36px; }
.customer-report .report-coverage-grid h3 { margin-top:0; }
.customer-report .report-stack,.customer-report .report-bar { display:flex; overflow:hidden; background:var(--r-border); border-radius:3px; height:8px; margin:8px 0; }
.customer-report .report-stack { height:18px; margin:12px 0; }
.customer-report .report-bar span { display:block; }
.customer-report .report-stack .confirmed,.customer-report .report-swatch.confirmed,.customer-report .report-bar .confirmed { background:#2c8253; }
.customer-report .report-stack .confirmed-empty,.customer-report .report-swatch.confirmed-empty { background:#7fbd97; }
.customer-report .report-stack .gap,.customer-report .report-swatch.gap { background:#c27d25; }
.customer-report .report-stack .partial,.customer-report .report-swatch.partial { background:#e6bc76; }
.customer-report .report-stack .other,.customer-report .report-swatch.other { background:#8798aa; }
.customer-report .report-bar .opportunity { background:var(--r-accent); }
.customer-report .report-legend { display:grid; gap:6px; font-size:13px; }
.customer-report .report-legend>div { display:grid; grid-template-columns:12px minmax(0,1fr) auto 60px; align-items:center; gap:8px; }
.customer-report .report-legend small { text-align:right; color:var(--r-muted); }
.customer-report .report-swatch { width:10px; height:10px; border-radius:2px; }
.customer-report .report-bar-row>div:first-child { display:flex; justify-content:space-between; gap:10px; align-items:baseline; font-size:13px; }
.customer-report .report-bar-row span { font-variant-numeric:tabular-nums; }
.customer-report .report-opportunities,.customer-report .report-findings { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px 36px; }
.customer-report .report-opportunity,.customer-report .report-finding { min-width:0; }
.customer-report .report-finding { display:flex; align-items:baseline; gap:12px; }
.customer-report .report-finding-count { font:600 22px/1.2 var(--r-label); font-variant-numeric:tabular-nums; min-width:52px; text-align:right; }
.customer-report .report-finding.gap .report-finding-count { color:var(--r-warn); }
.customer-report .report-finding p,.customer-report .report-opportunity p,.customer-report .report-steps p { color:var(--r-muted); }
.customer-report .report-steps { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:24px; }
.customer-report .report-steps span { display:block; color:var(--r-accent); font:600 20px/1.3 var(--r-label); }
@media(max-width:850px) { .customer-report .report-kpis,.customer-report .report-steps { grid-template-columns:repeat(2,minmax(0,1fr)); gap:18px; } .customer-report .report-coverage-grid { grid-template-columns:1fr; } }
@media(max-width:520px) { .standalone-report main { padding:16px 14px 28px; } .customer-report .report-opportunities,.customer-report .report-findings { grid-template-columns:1fr; } .customer-report .report-finding-count { min-width:40px; } }
@media print {
 .customer-report { print-color-adjust:exact; -webkit-print-color-adjust:exact; font-size:10pt; }
 .standalone-report,.standalone-report main { background:white!important; margin:0!important; padding:0!important; }
 .customer-report .customer-masthead,.customer-report .report-kpi,.customer-report .report-opportunity,.customer-report .report-finding,.customer-report .report-notice,.customer-report .report-steps>div { break-inside:avoid; }
 .customer-report .report-execution { break-inside:avoid; }
 .customer-report h3 { break-after:avoid; }
 .customer-report .report-zero-summary { break-inside:avoid; margin:6px 0; }
 .customer-report .report-kpis,.customer-report .report-steps { grid-template-columns:repeat(2,minmax(0,1fr)); }
 .customer-report .report-coverage-grid { grid-template-columns:1fr 1fr; }
 .customer-report .report-opportunities,.customer-report .report-findings { grid-template-columns:repeat(2,minmax(0,1fr)); }
 .customer-report .report-actions { display:none!important; }
}
"""


PRINT_CSS = """
@media print {
 :root, :root[data-theme=dark], :root:not([data-theme=light]) { color-scheme: light !important; --bg: white !important; --surface: white !important; --text: #172334 !important; --muted: #455364 !important; --line: #c9cfd8 !important; --accent: #8a2768 !important; --green: #1c6b40 !important; --warn: #855310 !important; --warn-bg: #fcf0d8 !important; --bg: white !important; }
 body.app-shell { display: block !important; background: white !important; color: #172334 !important; }
 .sidebar,.topbar,.skip-link,.report-actions,dialog { display:none !important; }
 .mobile-nav .app-body::before { display:none !important; }
 .app-body { width:100% !important; }
 .overview-metrics { grid-template-columns: repeat(2,minmax(0,1fr)) !important; }
 #main-content { padding: 0 !important; max-width: none !important; }
 .metric-card { break-inside: avoid; box-shadow:none; }
 section { box-shadow:none !important; break-inside:auto; }
 h1,h2 { break-after:avoid; }
 tr { break-inside:avoid; }
 .table-scroll { overflow:visible !important; }
 table { width:100%; table-layout:fixed; }
 th,td { overflow-wrap:anywhere; }
 section { padding:12px !important; }
 .metric-card { padding:12px !important; }
 @page { margin: 14mm; }
}
"""
