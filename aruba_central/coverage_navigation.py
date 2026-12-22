"""Compact navigation for the diagnostic coverage page."""
from collections import Counter
from .workspace_ui import e, icon
from .workspace_views import url


def coverage_navigation(bundle, transport, additional):
    groups = [
        ("Review gaps", [("coverage-qualification", "Expected collection qualification"), ("coverage-contracts", "Named module contracts"), ("coverage-module-references", "Named module reference evidence"), ("coverage-unavailable", "Known unavailable evidence"), ("coverage-gaps", "Collection gaps"),
                          ("coverage-health", "Deployment health"),
                          ("coverage-keyed", "Individual profile evidence")]),
        ("Configuration sources", [("coverage-structured", "Scoped configuration"),
                                   ("coverage-library", "Library collections"),
                                   ("coverage-visibility", "Library visibility"),
                                   ("coverage-assignments", "Assignments"),
                                   ("coverage-nac", "NAC configuration")]),
        ("API diagnostics", [("coverage-operations", "Documented GET operations"),
                             ("coverage-release-review", "API release review")]),
    ]
    if additional:
        groups[1][1].append(("coverage-supplemental", "Supplemental scopes"))
    if bundle.get("nac_portal_assets"):
        groups[1][1].append(("coverage-assets", "Portal assets"))
    if bundle.get("scope_hierarchy_evidence") or bundle.get("keyed_assignment_details"):
        groups[1][1].append(("coverage-hierarchy", "Hierarchy and direct assignments"))
    if (bundle.get("profile_type_discovery") or {}).get("documented_catalog"):
        groups[2][1].append(("coverage-catalog", "Vendor catalog"))
    if isinstance(transport, dict):
        groups[2][1].append(("coverage-performance", "Request performance"))
    return '<nav class="coverage-nav" aria-label="Coverage sections">' + "".join(
        '<div><strong>' + e(label) + '</strong>' + "".join(
            f'<a href="#{e(target)}">{e(title)} {icon("chevron")}</a>' for target, title in links)
        + '</div>' for label, links in groups) + '</nav>'


def gap_summary(root, snapshot, gaps, selected):
    counts = Counter()
    for row in gaps:
        counts[row["reason"]] += row["observations"]
    def item(reason, label, count):
        href = url(root, "coverage", snapshot=snapshot, **({"gap_reason": reason} if reason else {})) + "#coverage-gaps"
        current = ' aria-current="true"' if reason == selected else ""
        return f'<a class="gap-filter"{current} href="{href}"><strong>{count}</strong><span>{e(label)}</span></a>'
    label=selected or "All reasons"
    total=counts[selected] if selected else sum(counts.values())
    return ('<details class="gap-reason-filter"><summary>Gap reason: '+e(label)+' · '+str(total)+' observations</summary>'
            + '<div class="gap-filter-grid">' + item("", "All gap observations", sum(counts.values())) + "".join(
        item(reason, reason, count) for reason, count in sorted(counts.items(), key=lambda x: (-x[1], x[0]))) + '</div></details>')


COVERAGE_CSS = """
.coverage-warning{margin:0 0 8px;font-size:13px}
.coverage-inline-summary{font-size:13px;line-height:1.55;margin:0 0 12px}
.coverage-inline-summary strong{font-variant-numeric:tabular-nums}
.gap-reason-filter{margin:0 0 10px}
.gap-reason-filter > summary{font-weight:600;overflow-wrap:anywhere}
.gap-reason-filter .gap-filter{flex-direction:row;align-items:baseline;gap:8px;padding:6px 9px}
.gap-reason-filter .gap-filter strong{font-size:14px}
.gap-reason-filter .gap-filter-grid{margin:8px 0}

.coverage-nav { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:12px; margin:0 0 18px; }
.coverage-nav > div { border:1px solid var(--line); border-radius:var(--radius); padding:12px; background:var(--surface); }
.coverage-nav strong { display:block; margin-bottom:8px; }
.coverage-nav a { display:flex; justify-content:space-between; align-items:center; padding:4px 0; gap:5px; }
.coverage-nav a .ui-icon { width:14px; height:14px; }
.gap-filter-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:8px; margin:12px 0; }
.gap-filter { border:1px solid var(--line); border-radius:var(--radius); padding:9px 12px; display:flex; gap:5px; flex-direction:column; color:var(--text); text-decoration:none; min-width:0; }
.gap-filter strong { font-size:21px; font-variant-numeric:tabular-nums; }
.gap-filter span { font-size:12px; overflow-wrap:anywhere; }
.gap-filter[aria-current=true],.gap-filter:hover { border-color:var(--accent); background:var(--soft); text-decoration:none; }
.coverage-group { margin:12px 0; border:1px solid var(--line); border-radius:var(--radius); background:var(--surface); padding:12px 16px; }
.coverage-group > summary { cursor:pointer; font-weight:650; color:var(--text); }
.coverage-group[open] > summary { margin-bottom:14px; }
.coverage-group > section:last-child { margin-bottom:0; }
[id^=coverage-] { scroll-margin-top:80px; }
"""


def coverage_batch(root, snapshot, query, section, records, search_text, *, page_size=100):
    """Search the complete selected table, then render only one bounded batch."""
    active = query.get("coverage_table") == section
    keyword = query.get("coverage_q", "") if active else ""
    if len(keyword) > 200:
        raise ValueError("Invalid coverage search")
    try:
        offset = int(query.get("coverage_offset", "0")) if active else 0
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid coverage offset") from exc
    if offset < 0:
        raise ValueError("Invalid coverage offset")
    terms = keyword.casefold().split()
    filtered = [row for row in records if all(term in search_text(row).casefold() for term in terms)] if terms else records
    total = len(filtered)
    # Overview shows compact previews. Opening a table restores its full batch.
    limit = page_size if active else min(page_size, 15)
    batch = filtered[offset:offset + limit]
    params = {"snapshot": snapshot, "coverage_table": section}
    if query.get("gap_reason"):
        params["gap_reason"] = query["gap_reason"]
    anchor = "#coverage-" + section
    hidden = "".join(f'<input type="hidden" name="{e(key)}" value="{e(value)}">' for key, value in params.items())
    controls = (f'<form class="filter-bar" method="get" action="{e(root + "coverage" + anchor)}">'
                + hidden + f'<label>Search all rows<input type="search" name="coverage_q" maxlength="200" value="{e(keyword)}"></label>'
                + '<button type="submit">Search</button></form>')
    if keyword:
        params["coverage_q"] = keyword
    first = offset + 1 if batch else 0
    last = offset + len(batch) if batch else 0
    if keyword:
        summary = f"Showing {first}–{last} of {total} matching rows ({len(records)} total)."
    elif total:
        summary = f"Showing {first}–{last} of {total} rows."
    else:
        summary = "No rows."
    controls += f'<p class="filter-hint">{e(summary)}</p>'
    if offset:
        controls += f'<a class="button" href="{url(root, "coverage", **params, coverage_offset=max(0, offset-page_size)) + anchor}">Previous batch</a> '
    if not active and len(batch) < total:
        controls += f'<a class="button" href="{url(root, "coverage", **params, coverage_offset=0) + anchor}">Open full table</a> '
    elif offset + len(batch) < total:
        controls += f'<a class="button" href="{url(root, "coverage", **params, coverage_offset=offset+page_size) + anchor}">Next batch</a> '
    if offset and not batch:
        controls += f'<a class="button" href="{url(root, "coverage", **params) + anchor}">First batch</a> '
    return batch, controls


def endpoint_disposition_summary(root, snapshot, records, query, labels):
    """Counts cover all saved paths, not only the loaded table batch."""
    counts = Counter(row["disposition"] for row in records)
    selected = query.get("coverage_q", "") if query.get("coverage_table") == "operations" else ""
    def item(key, label, count):
        token = "disposition:" + key if key else ""
        href = url(root, "coverage", snapshot=snapshot, coverage_table="operations",
                   **({"coverage_q": token} if token else {})) + "#coverage-operations"
        current = ' aria-current="true"' if selected == token else ""
        return f'<a class="gap-filter"{current} href="{href}"><strong>{count}</strong><span>{e(label)}</span></a>'
    return ('<h3>Endpoint review backlog</h3><p class="note">One disposition per documented path. '
            'Counts describe current handling and saved request evidence, not configuration completeness. '
            'Select a disposition to inspect all matching paths.</p><div class="gap-filter-grid">' +
            item("", "All documented paths", len(records)) +
            "".join(item(key, label, counts[key]) for key, label in labels.items() if counts[key]) + "</div>")
