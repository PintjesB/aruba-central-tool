"""Offline review of an existing anonymous input-qualification report.

Validate the reported candidate accounting and prioritize concrete gaps. This
does not authenticate the input, rerun Central or certify collection coverage.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from .central_tool import CONFIG_MODULES, NETWORK_PERSONAS, write_private

OUTCOMES = frozenset({
    "counted_positive", "counted_empty", "parsed_uncounted", "empty_unqualified",
    "partial_collection", "missing_view", "missing_selector", "ambiguous_selector",
    "scope_kind_unqualified", "forbidden", "selector_or_contract_rejected",
    "schema_unqualified", "read_failed", "unqualified",
})
DIMENSIONS = {"persona", "module", "scope_kind", "view"}
KINDS = {"global", "site", "group", "collection", "device", "library", "other"}
VIEWS = {"local", "effective", "library"}


def coverage_acceptance(report):
    if not isinstance(report, dict) or report.get("schema") != 1 or report.get("kind") != "anonymous_input_qualification":
        raise ValueError("Expected anonymous input qualification report")
    if type(report.get("central_mutations")) is not int or report["central_mutations"] != 0:
        raise ValueError("Read-only qualification not established")
    matrix = report.get("saved_structured_qualification")
    rows = matrix.get("rows") if isinstance(matrix, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("Missing qualification matrix")
    totals = Counter()
    modules = defaultdict(Counter)
    keys = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid qualification row")
        if set(row) - (DIMENSIONS | OUTCOMES | {"expected", "unexpected_observations"}):
            raise ValueError("Unknown qualification field")
        persona, module, kind, view = (row.get(k) for k in ("persona", "module", "scope_kind", "view"))
        if (persona not in NETWORK_PERSONAS | {"Library"} or module not in CONFIG_MODULES
                or kind not in KINDS or view not in VIEWS):
            raise ValueError("Unknown qualification dimension")
        key = (persona, module, kind, view)
        if key in keys:
            raise ValueError("Duplicate qualification row")
        keys.add(key)
        for k, v in row.items():
            if k not in DIMENSIONS and (type(v) is not int or v < 0):
                raise ValueError("Invalid qualification count")
        expected = row.get("expected", 0)
        if sum(row.get(k, 0) for k in OUTCOMES) != expected:
            raise ValueError("Qualification outcomes do not reconcile to expected views")
        values = {k: v for k, v in row.items() if k not in DIMENSIONS}
        totals.update(values)
        modules[module].update(values)
    def priority(item):
        module, counts = item
        # Review explicit evidence failures before unverified absences;
        # absence never establishes unsupported applicability.
        failures = sum(counts[k] for k in (
            "missing_view", "missing_selector", "ambiguous_selector", "scope_kind_unqualified",
            "forbidden", "selector_or_contract_rejected", "schema_unqualified", "read_failed",
            "partial_collection", "unexpected_observations"))
        return (-failures, -counts["empty_unqualified"], -counts["parsed_uncounted"], module)
    priorities = [{"module": module, **dict(counts)} for module, counts in sorted(modules.items(), key=priority)
                  if counts["expected"] != counts["counted_positive"] + counts["counted_empty"]
                  or counts["unexpected_observations"]]
    return {"schema": 1, "kind": "anonymous_coverage_accounting_review",
            "accounting_reconciled": True, "totals": dict(totals), "adapter_priorities": priorities,
            "capture_freshness_verified": False, "authoritative_tenant_identity_verified": False,
            "complete": False, "safe_to_apply": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new output filename")
    try:
        if args.report.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("Report exceeds local byte bound")
        result = coverage_acceptance(json.loads(args.report.read_text(encoding="utf-8-sig")))
        write_private(args.output, result)
    except (OSError, ValueError, TypeError, KeyError):
        parser.exit(1, "Coverage accounting review blocked; use a valid anonymous qualification report.\n")
    print("Anonymous coverage accounting reconciled; completeness remains unverified.")


if __name__ == "__main__":
    main()
