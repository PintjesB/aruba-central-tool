"""Aggregate named-adapter qualification detail for customer-facing reports."""
from collections import Counter, defaultdict
from .coverage_diagnostics import structured_qualification_matrix

OUTCOME_KEYS = ("counted_positive", "counted_empty", "parsed_uncounted", "empty_unqualified",
                "partial_collection", "missing_selector", "missing_view", "ambiguous_selector",
                "scope_kind_unqualified", "forbidden", "selector_or_contract_rejected",
                "schema_unqualified", "read_failed", "unqualified")
HEADERS = ("Module", "Expected", "Count-confirmed positive", "Count-confirmed empty",
           "Parsed uncounted", "Unqualified empty", "Partial", "Other unqualified", "Unexpected observations")


def customer_qualification(bundle):
    matrix = structured_qualification_matrix(bundle)
    groups = defaultdict(Counter)
    totals = Counter()
    for row in matrix["rows"]:
        counts = {k: row.get(k, 0) for k in ("expected", "unexpected_observations", *OUTCOME_KEYS)}
        groups[row["module"]].update(counts)
        totals.update(counts)
    def values(module, c):
        return [module, c["expected"], c["counted_positive"], c["counted_empty"],
                c["parsed_uncounted"], c["empty_unqualified"], c["partial_collection"],
                sum(c[k] for k in OUTCOME_KEYS[5:]), c["unexpected_observations"]]
    return {"headers": HEADERS, "rows": [values(m,c) for m,c in sorted(groups.items())],
            "totals": values("All named adapters",totals),
            "basis": "Current named adapter candidates including Library; not the historical observed scope-only denominator.",
            "limitation": "No count, empty response or candidate selector establishes supported applicability, semantic completeness or deployment readiness."}
