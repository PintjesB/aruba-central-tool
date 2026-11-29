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
