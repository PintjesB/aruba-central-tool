"""Shared, literal evidence filters for private engineering review screens."""
from .workspace_ui import e, pretty

EFFECTIVE_STATES = ("observed", "count_confirmed_absent", "unqualified",
                    "individual_conflict", "individual_only", "ambiguous_collection", "ambiguous_scope")
COMPARISONS = ("matching_body", "different_body", "effective_only_count_confirmed", "unqualified")


def review_filter_fields(query):
    state = query.get("evidence_state", "")
    comparison = query.get("body_comparison", "")
    if state and state not in EFFECTIVE_STATES:
        raise ValueError("Unknown effective evidence filter")
    if comparison and comparison not in COMPARISONS:
        raise ValueError("Unknown body comparison filter")
    return (("evidence_state", "Effective evidence", state, [("", "All effective states")] +
             [(s, pretty(s)) for s in EFFECTIVE_STATES]),
            ("body_comparison", "Body comparison", comparison, [("", "All comparisons")] +
             [(s, pretty(s)) for s in COMPARISONS]))


def matching_rows(rows, query):
    review_filter_fields(query)
    state = query.get("evidence_state", "")
    comparison = query.get("body_comparison", "")
    return [row for row in rows if
            (not state or row["evidence"]["effective"]["state"] == state) and
            (not comparison or row["comparison"] == comparison)]


def result_count(rows, matching):
    return '<p class="note">' + e(f"Showing {len(matching)} of {len(rows)} profile observations. Collection coverage remains unfiltered.") + '</p>'


ACCESS_REVIEW_CSS = """
.access-review-filters{flex:1 1 100%;min-width:0;margin:0;padding:0}
.access-review-filters[open] > summary{margin-bottom:8px}
.access-review-filters > .filter-bar{gap:8px 12px}
.access-review-summary{display:flex;flex-wrap:wrap;gap:4px 14px;margin:0 0 12px;font-size:13px}
.access-review-summary span{min-width:0;overflow-wrap:anywhere}
.access-review-summary strong{font-variant-numeric:tabular-nums}
.access-review-nav{display:inline-flex;gap:0;padding:3px;border:1px solid var(--line);border-radius:var(--radius-control);background:var(--bg)}
.access-review-nav a.button{border:0;background:transparent;color:var(--muted);box-shadow:none}
.access-review-nav a[aria-current=true]{background:var(--surface);color:var(--text);box-shadow:0 0 0 1px var(--line)}
.access-review-nav{margin-bottom:12px}
"""

def compact_review_filters(form, query):
    """Keep the original submitted fields; disclose only secondary evidence filters."""
    from .workspace_views import select
    fields=review_filter_fields(query)
    rendered="".join(select(name,options,value,label) for name,label,value,options in fields)
    if rendered not in form:
        raise ValueError("Evidence filter form does not match its controls")
    count=sum(bool(value) for _,_,value,_ in fields)
    disclosure=('<details class="access-review-filters"><summary>Evidence filters'
                + (' ('+str(count)+' active)' if count else '')
                + '</summary><div class="filter-bar">'+rendered+'</div></details>')
    return form.replace(rendered,disclosure,1)


def access_summary(items):
    return '<p class="access-review-summary">'+"".join(
        '<span><strong>'+e(value)+'</strong> '+e(label)+'</span>' for label,value in items)+'</p>'
