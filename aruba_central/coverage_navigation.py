"""Compact navigation for the diagnostic coverage page."""
import re
from collections import Counter
from .workspace_ui import e, persona_label
from .workspace_views import select, url


def section_links(content):
    """Link the sections inside one group; a single section needs no index."""
    sections = re.findall(r'<section id="(coverage-[a-z-]+)"><h2>([^<]+)</h2>', content)
    if len(sections) < 2:
        return ""
    return '<nav class="coverage-nav" aria-label="Sections in this group">' + "".join(
        f'<a href="#{target}">{title}</a>' for target, title in sections) + '</nav>'


def gap_label(reason):
    """Name a captured gap and say what it leaves unknown, never that settings are absent."""
    if reason.startswith("HTTP "):
        return f"Request failed ({reason})", "Central did not return these settings, so they are unknown."
    if reason == "Unverified empty response":
        return "Empty answer", "Central returned nothing. That does not prove nothing is configured."
    if reason == "Record count unverified":
        return "May be incomplete", "Central gave no matching total, so some profiles may be missing."
    if reason.startswith("Pagination unverified: "):
        return "Pages may be missing", "Not every page was confirmed: " + reason.partition(": ")[2] + "."
    if reason == "Scopes not surveyed":
        return "Not checked", "These scopes were not read in this capture."
    return reason, "No usable answer was captured, so these settings are unknown."


def gap_place(source):
    """Split a captured context into a readable place and the view that was read."""
    parts = source.split(" / ")
    if parts[0] == "Supplemental" and len(parts) == 3:
        return persona_label(parts[1]) + " (additional type)", parts[2]
    if len(parts) == 2:
        return persona_label(parts[0]), parts[1]
    return {"Supplemental Library": "Library (additional type)",
            "Supplemental scope survey": "All scopes (additional type)"}.get(source, source), ""


def gap_groups(gaps):
    """Join views of one type and place: they share a cause and open the same reads."""
    groups = {}
    for gap in gaps:
        place, view = gap_place(gap["source"])
        group = groups.setdefault((gap["module"], place, gap["reason"]),
            {"module": gap["module"], "source": gap["source"], "place": place, "reason": gap["reason"], "observations": 0, "views": []})
        group["observations"] += gap["observations"]
        if view:
            group["views"].append((view, gap["observations"]))
    return sorted(groups.values(), key=lambda g: (
        0 if g["reason"].startswith("HTTP ") else 2 if g["reason"] == "Record count unverified" else 1,
        -g["observations"], g["module"], g["place"]))


def gap_filter(gaps, selected):
    """Choose one kind of gap; counts are reads, not table rows."""
    counts = Counter()
    for row in gaps:
        counts[row["reason"]] += row["observations"]
    return select("gap_reason", [("", f"All gaps ({sum(counts.values())})")] + [
        (reason, f"{gap_label(reason)[0]} ({count})")
        for reason, count in sorted(counts.items(), key=lambda x: (-x[1], x[0]))], selected, "Show")


COVERAGE_CSS = """
.coverage-warning{margin:0 0 8px;font-size:13px}
.coverage-inline-summary{font-size:13px;line-height:1.55;margin:0 0 12px}
.coverage-inline-summary strong{font-variant-numeric:tabular-nums}
#coverage-gaps td small{color:var(--muted)}
.coverage-nav { display:flex; flex-wrap:wrap; gap:4px 16px; margin:0 0 16px; }
.gap-filter-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:8px; margin:12px 0; }
.gap-filter { border:1px solid var(--line); border-radius:var(--radius); padding:9px 12px; display:flex; gap:5px; flex-direction:column; color:var(--text); text-decoration:none; min-width:0; }
.gap-filter strong { font-size:21px; font-variant-numeric:tabular-nums; }
.gap-filter span { font-size:12px; overflow-wrap:anywhere; }
.gap-filter[aria-current=true],.gap-filter:hover { border-color:var(--accent); background:var(--soft); text-decoration:none; }
.coverage-group { border-top:1px solid var(--line); padding:10px 0; }
.coverage-group > summary { cursor:pointer; font-weight:650; color:var(--text); }
.coverage-group > summary small { display:block; font-weight:400; color:var(--muted); }
.coverage-group[open] > summary { margin-bottom:14px; }
.coverage-group > section:last-child { margin-bottom:0; }
[id^=coverage-] { scroll-margin-top:80px; }
"""


def coverage_batch(root, snapshot, query, section, records, search_text, *, page_size=100, filters=""):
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
    hidden = "".join(f'<input type="hidden" name="{e(key)}" value="{e(value)}">' for key, value in params.items()
                     if not (filters and key == "gap_reason"))
    controls = (f'<form class="filter-bar"{" data-refresh-on=gap_reason" if filters else ""} method="get" action="{e(root + "coverage" + anchor)}">'
                + hidden + filters + f'<label>Search all rows<input type="search" name="coverage_q" maxlength="200" value="{e(keyword)}"></label>'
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
