"""Snapshot-pair-bound drift triage using the workspace disposition store."""
from .history_view import OBSERVED_DRIFT
from .operations_review import capture_time
from .review_dispositions import digest


def change_window(interval, start, end):
    """Classify capture intervals without attributing individual changes to a window."""
    if not start and not end:
        return None
    opened, closed = capture_time(start + "+00:00"), capture_time(end + "+00:00")
    if opened is None or closed is None or opened >= closed:
        raise ValueError("Enter both UTC window times, with the end after the start.")
    before, after = map(capture_time, interval[:2])
    if interval[2] or before is None or after is None or before >= after:
        return "Window comparison unavailable for the recorded capture times."
    if opened <= before and after <= closed:
        return "Both captures fall within the window. Individual change times remain unknown."
    if after <= opened or before >= closed:
        return "The recorded capture interval is outside the window."
    return "The recorded capture interval overlaps the window. Changes could have occurred outside it."


def inbox_items(report, binding):
    groups = report["profile_change_groups"]
    grouped = {id(row) for group in groups for row in group["observations"]}
    for index, group in enumerate(groups):
        yield {
            "key": digest(["drift-inbox", binding, "group", index]),
            "kind": "group", "index": index, "module": group["module"], "label": group["identity"],
            "status": group["status"], "observations": len(group["observations"]),
            "devices": group["effective_device_count"], "gaps": group["has_field_gaps"],
        }
    for index, row in enumerate(report["records"]):
        if id(row) in grouped or row["status"] not in OBSERVED_DRIFT:
            continue
        yield {
            "key": digest(["drift-inbox", binding, "record", index]),
            "kind": "record", "index": index, "module": row["module"],
            "label": row.get("identity") or row["scope_name"], "status": row["status"],
            "observations": 1, "devices": None, "gaps": any(
                field["kind"] in {"missing_local", "missing_reference", "null_vs_value"}
                for field in row.get("fields", [])),
        }
