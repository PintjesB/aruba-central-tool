"""Summarize local review workload without treating review status as safety."""
from collections import Counter
from .workspace_ui import e


def review_overview(records):
    states = Counter()
    categories = {}
    for row, _, disposition in records:
        state = disposition["state"]
        states[state] += 1
        category = categories.setdefault(row["category"], Counter())
        category["total"] += 1
        category[state] += 1
        if row["next_step"] == "Evidence blocks preview":
            category["blocked"] += 1
    return {"total": sum(states.values()), "states": dict(states),
            "categories": {name: dict(counts) for name, counts in categories.items()}}


def prioritized_reviews(records):
    """Sort active review work before reviewed items and evidence-blocked previews.

    Observed recipients and instance counts are independent quantities, not
    a risk score. Sorting does not change finding identity or eligibility.
    """
    state_order = {"open": 0, "investigate": 1, "reviewed": 2, "intentional": 3, "deferred": 4}
    return sorted(records, key=lambda record: (
        state_order.get(record[2]["state"], 5),
        record[0]["next_step"] == "Evidence blocks preview",
        -record[0]["known"], -record[0]["instances"], record[0]["module"],
        record[0]["profile"], record[1]))


def overview_panel(overview, categories, states):
    """Read-only workload counts. The worklist form owns all filter selection."""
    from .workspace_ui import table, tr
    rows = []
    for key, label in sorted(categories.items(), key=lambda item: (
            -overview["categories"].get(item[0], {}).get("open", 0),
            -overview["categories"].get(item[0], {}).get("investigate", 0), item[1])):
        counts = overview["categories"].get(key, {})
        rows.append(tr(e(label), str(counts.get("total", 0)),
                       *(str(counts.get(state, 0)) for state in states),
                       str(counts.get("blocked", 0))))
    return ('<details class="review-overview"><summary>Review workload breakdown (' +
            str(overview["total"]) + ' groups)</summary>'
            + table(("Category", "Total", *states.values(), "Preview blocked"), rows)
            + '<p class="note">Counts describe review groups, not approved changes. Preview blocked counts can overlap any review status.</p></details>')


OVERVIEW_CSS = """
.assessment-nav { display:flex; flex-wrap:wrap; gap:8px; margin:0 0 18px; }
.review-overview { margin:14px 0; }
.assessment-diagnostics { margin-top:18px; border:1px solid var(--line); border-radius:10px; padding:12px 16px; }
.assessment-diagnostics > summary,.assessment-tools > summary { cursor:pointer; font-weight:650; }
.assessment-diagnostics > section { margin-top:18px; }
.assessment-tools { margin:16px 0; }
.assessment-tools > nav { margin-top:12px; }
#optimization-worklist { scroll-margin-top:80px; container:findings / inline-size; }
/* Avoid laying out every result before the first page is initialized.
   Without JS the class is never added, so every row remains readable. */
.assessment-first-page #optimization-worklist [data-initially-paginated] .compact-review-table > tbody > tr:nth-child(n+31) {display:none!important}
#optimization-worklist .data-grid > .table-toolbar:not(.paging) { gap:12px; align-items:end; margin-bottom:16px; }
.assessment-filters { flex:1 1 420px; min-width:0; margin:0; }
.assessment-filters label { flex:1 1 140px; min-width:0; }
.assessment-filters select { width:100%; min-width:0; }
#optimization-worklist .data-grid > .table-toolbar .table-search { flex:1 1 180px; min-width:0; }
#optimization-worklist .table-search input { width:100%; }
#optimization-worklist .table-scroll { background:var(--surface); }
.bulk-review-controls { display:grid; gap:8px; padding:10px 12px; margin:0 0 12px; border:1px solid var(--line); border-radius:var(--radius); background:var(--surface); }
.bulk-review-summary { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px; }
.bulk-review-summary button { min-height:32px; }
.bulk-review-controls details[open] > summary { margin-bottom:10px; }
.bulk-review-controls form { gap:8px; }
.bulk-review-controls form label { min-width:0; max-width:100%; }
.bulk-review-controls form :is(input,select) { max-width:100%; }
.bulk-review-controls .note { margin-bottom:0; }
.assessment-support { margin-top:var(--space-section); padding:12px 0; border-top:1px solid var(--line); }
.assessment-support > summary { cursor:pointer; font-weight:650; }
.assessment-support[open] > summary { margin-bottom:var(--space-content); }
@container findings (max-width:920px) {
  #optimization-worklist .data-grid { display:grid; grid-template-columns:minmax(0,1fr); gap:12px; }
  #optimization-worklist .data-grid > .table-toolbar:not(.paging) { display:contents; }
  #optimization-worklist .assessment-filters { grid-row:1; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }
  #optimization-worklist .assessment-filters label { min-width:0; }
  #optimization-worklist .assessment-filters button { grid-column:1/-1; justify-self:start; }
  #optimization-worklist .assessment-filters:has(.mobile-record-sort) button { grid-column:1; align-self:end; }
  #optimization-worklist .assessment-filters .mobile-record-sort { display:grid; grid-column:2; grid-row:2; gap:4px; }
  #optimization-worklist .data-grid > .table-toolbar .table-search { grid-row:2; width:100%; margin:0; }
  /* Keep select/export, bulk controls, cards and pagination in their DOM tab order. */
  #optimization-worklist .data-grid > .table-toolbar .table-options { justify-content:space-between; }
  #optimization-worklist .bulk-review-controls { margin:0; }
  #optimization-worklist .data-grid > .table-scroll { overflow:visible; max-height:none; border:0; border-radius:0; background:transparent; }
  #optimization-worklist .data-grid > .paging { margin:0; }
  #optimization-worklist .bulk-review-controls form { display:grid; grid-template-columns:minmax(0,1fr); align-items:start; }
  #optimization-worklist .compact-review-table { display:block; min-width:0; width:100%; }
  #optimization-worklist .compact-review-table thead { position:absolute; width:1px; height:1px; clip-path:inset(50%); overflow:hidden; }
  #optimization-worklist .compact-review-table tbody { display:grid; gap:12px; }
  #optimization-worklist .compact-review-table tbody tr { display:grid; grid-template-columns:24px repeat(2,minmax(0,1fr)); gap:8px 12px; padding:16px; border:1px solid var(--line); border-radius:var(--radius); background:var(--surface); }
  #optimization-worklist .compact-review-table tbody tr[hidden] { display:none!important; }
  #optimization-worklist .compact-review-table tbody td { display:block; padding:0; border:0; min-width:0; width:auto; white-space:normal; overflow-wrap:anywhere; background:transparent; }
  #optimization-worklist .compact-review-table td:first-child { grid-column:1; grid-row:1; width:auto; }
  #optimization-worklist .compact-review-table td:nth-child(2) { grid-column:2/-1; grid-row:1; font-size:15px; }
  #optimization-worklist .compact-review-table td:nth-child(3) { grid-column:2/-1; }
  #optimization-worklist .compact-review-table td:nth-child(4), #optimization-worklist .compact-review-table td:nth-child(6), #optimization-worklist .compact-review-table td:nth-child(8) { grid-column:2; }
  #optimization-worklist .compact-review-table td:nth-child(5), #optimization-worklist .compact-review-table td:last-child { grid-column:3; }
  #optimization-worklist .compact-review-table td:nth-child(7) { grid-column:2/-1; }
  #optimization-worklist .compact-review-table td:nth-child(n+4):nth-child(-n+8)::before { display:block; color:var(--muted); font-size:12px; font-weight:600; margin-bottom:2px; }
  #optimization-worklist .compact-review-table td:nth-child(4)::before { content:"Copies / records"; }
  #optimization-worklist .compact-review-table td:nth-child(5)::before { content:"Conditional reduction"; }
  #optimization-worklist .compact-review-table td:nth-child(6)::before { content:"Recipients"; }
  #optimization-worklist .compact-review-table td:nth-child(7)::before { content:"Next step"; }
  #optimization-worklist .compact-review-table td:nth-child(8)::before { content:"Review status"; }
  #optimization-worklist .compact-review-table td:last-child { align-self:end; justify-self:end; }
  #optimization-worklist .compact-review-table .inspect-trigger { min-height:40px; }
  #optimization-worklist .compact-review-table td:last-child a { display:inline-flex; align-items:center; min-height:40px;
    padding:5px 9px; border:1px solid var(--line); border-radius:7px; background:var(--soft); font-weight:650; }
  #optimization-worklist .compact-review-table td:last-child a:hover { border-color:var(--accent); }
}

.compact-review-table td { vertical-align:middle; }
.compact-review-table td:first-child { width:32px; }
.compact-review-table td:nth-child(2) { min-width:155px; }
.compact-review-table td small { color:var(--muted); line-height:1.4; }
.compact-review-table td:nth-child(5) .tag { white-space:normal; }
.compact-review-table td:last-child a { display:inline-block; }
.compact-review-table td:nth-last-child(2) .inspect-trigger { padding:5px 7px; white-space:normal; text-align:left; }
@container findings (width > 920px) {
  /* Let a focused card sorter finish its keyboard interaction before hiding it. */
  #optimization-worklist .assessment-filters .mobile-record-sort:focus-within { display:grid; gap:4px; }
  .compact-review-table td:nth-last-child(2) .inspect-trigger { white-space:nowrap; }
}
"""
