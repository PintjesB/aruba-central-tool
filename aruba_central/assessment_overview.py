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
#optimization-worklist { scroll-margin-top:80px; }
.compact-review-table td { vertical-align:middle; }
.compact-review-table td:first-child { width:32px; }
.compact-review-table td:nth-child(2) { min-width:155px; }
.compact-review-table td small { color:var(--muted); line-height:1.4; }
.compact-review-table td:nth-child(5) .tag { white-space:normal; }
.compact-review-table td:last-child a { display:inline-block; }
.compact-review-table td:nth-last-child(2) .inspect-trigger { padding:5px 7px; white-space:normal; text-align:left; }
"""
