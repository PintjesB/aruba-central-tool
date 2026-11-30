"""Bounded local inspection of explicitly selected practical review reports."""
import json
import re
from .central_tool import CONFIG_MODULES


PATTERN = re.compile(r"central-(device|client|migration)-[0-9]{8}-[0-9]{6}\.json")
MAX_BYTES = 16 * 1024 * 1024


def result_files(directory, workflow):
    if workflow not in ("device", "client", "migration"):
        raise ValueError("Unknown workflow")
    return sorted((p for p in directory.glob("central-" + workflow + "-*.json")
                   if PATTERN.fullmatch(p.name) and not p.is_symlink() and p.is_file()),
                  key=lambda p: p.name, reverse=True)[:100]


def read_result(directory, workflow, name):
    path = next((p for p in result_files(directory, workflow) if p.name == name), None)
    if path is None or path.is_symlink():
        raise ValueError("Unknown local practical report")
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Report exceeds local byte bound")
        return json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError("Invalid local practical report") from exc


def summarize_result(report, workflow, binding):
    expected = "private_targeted_device_review" if workflow == "device" else "anonymous_live_workflow_acceptance"
    if (not isinstance(report, dict) or type(report.get("schema")) is not int or report["schema"] != 1
            or report.get("kind") != expected or type(report.get("central_mutations")) is not int
            or report["central_mutations"] != 0 or type(report.get("budget_exhausted")) is not bool
            or type(report.get("logical_get_attempts")) is not int or report["logical_get_attempts"] < 0):
        raise ValueError("Unqualified practical report")
    rows = []
    def state(value):
        allowed = {"observations_collected", "qualification_blocked", "not_requested", "not_run",
                   "list_parsed", "empty_object", "count_mismatch", "schema_unresolved", "identity_unresolved",
                   "permission_denied", "request_rejected", "read_failed", "not_collected",
                   "exact_client_observed", "response_identity_unqualified", "observed_unchanged",
                   "observed_drift", "collection_unqualified", "baseline_individual_conflict",
                   "adapter_unqualified", "budget_exhausted", "observations_complete", "unqualified",
                   "selected_collections_unchanged", "review_required"}
        return value.replace("_", " ") if isinstance(value, str) and value in allowed else "Unverified"
    def count(value):
        return str(value) if type(value) is int and value >= 0 else "Unavailable"
    if workflow == "device":
        records = report.get("records")
        if not isinstance(records, list) or not 1 <= len(records) <= 12:
            raise ValueError("Invalid targeted collection evidence")
        for record in records:
            if not isinstance(record, dict) or record.get("module") not in CONFIG_MODULES:
                raise ValueError("Invalid module evidence")
            for side in ("local", "effective"):
                view = record.get(side)
                if not isinstance(view, dict):
                    raise ValueError("Invalid collection evidence")
                rows.append((record["module"] + " / " + side,
                             state(view.get("after_status")) + "; " + count(view.get("observed_profiles"))
                             + " profiles; count " + ("confirmed" if view.get("count_confirmed") is True else "unverified")))
    else:
        section = report.get(workflow)
        if not isinstance(section, dict):
            raise ValueError("Missing selected workflow evidence")
        rows.append(("Workflow status", state(section.get("status"))))
        if workflow == "client":
            rows += [("Client observation", state(section.get("monitoring_state"))),
                     ("Recent event rows", count(section.get("event_rows"))),
                     ("Authorization decision", "Unverified")]
        else:
            counts = section.get("counts") or {}
            if not isinstance(counts, dict):
                raise ValueError("Invalid migration counts")
            for key in ("observed_unchanged", "observed_drift", "collection_unqualified",
                        "baseline_individual_conflict", "adapter_unqualified", "budget_exhausted"):
                rows.append((key.replace("_", " ").capitalize(), count(counts.get(key))))
            rows.append(("Execution readiness", "Unverified"))
    return {"attempts": report["logical_get_attempts"], "exhausted": report["budget_exhausted"],
            "binding_matches": workflow == "device" and report.get("baseline_snapshot_binding") == binding,
            "rows": rows, "safe_to_apply": False}
