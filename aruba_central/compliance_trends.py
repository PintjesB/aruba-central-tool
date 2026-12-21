"""Historical assessments of a frozen local standard; no retrospective approvals."""
from collections import Counter
from datetime import datetime, date, timezone
from .local_standards import evaluate_standard, exception_candidates, apply_approvals, records


def capture_time(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            return None
        return stamp.astimezone(timezone.utc)
    except (OverflowError, ValueError, TypeError):
        return None


def historical_approvals(approvals, revocations, standard_id, candidates, stamp, *, observed_since=None):
    """Match exact exception records active over the entire supported interval."""
    observed_since = stamp if observed_since is None else observed_since
    if observed_since > stamp:
        return {}
    revoked = set()
    for row in revocations:
        if row.get("standard") != standard_id or not isinstance(row.get("exception"), str):
            continue
        when = capture_time(row.get("created_at"))
        # A recorded revocation with unknown timing cannot prove this
        # exact approval remained effective during the observation window.
        if when is None or when <= stamp:
            revoked.add(row["exception"])
    active = {}
    for row in approvals:
        try:
            created = capture_time(row.get("created_at"))
            if (row["standard"] == standard_id and row["candidate"] in candidates and row["id"] not in revoked
                    and created is not None and created <= observed_since
                    and date.fromisoformat(row["expiry"]) >= stamp.date()):
                active.setdefault(row["candidate"], []).append(row)
        except (KeyError, ValueError, TypeError):
            continue
    return active


def approval_observation_window(bundle, stamp):
    """A checkpoint can bound observation times, but cannot date individual rows."""
    if "collection_checkpoint" not in bundle:
        return "capture_timestamp", stamp
    checkpoint = bundle["collection_checkpoint"]
    if not isinstance(checkpoint, dict):
        return "unverified_window", None
    mixed = checkpoint.get("mixed_capture_times")
    extra = checkpoint.get("additional_observations_reused", {})
    reused = checkpoint.get("reused_pairs", 0)
    if (("mixed_capture_times" in checkpoint and type(mixed) is not bool)
            or ("enabled" in checkpoint and type(checkpoint["enabled"]) is not bool)
            or not isinstance(extra, dict) or type(reused) is not int or reused < 0
            or any(type(value) is not int or value < 0 for value in extra.values())):
        return "unverified_window", None
    reused_any = bool(reused or any(extra.values()))
    if checkpoint.get("enabled") is False and (mixed is True or reused_any):
        return "unverified_window", None
    if mixed is False and not reused_any:
        return "capture_timestamp", stamp
    if mixed is not True and not reused_any:
        return "unverified_window", None
    start = capture_time(checkpoint.get("started_at"))
    if start is None or start >= stamp:
        return "unverified_window", None
    return "checkpoint_window", start


def compliance_trends(directory, standard, snapshots, *, confirmed=False):
    if not confirmed:
        raise ValueError("Confirm selected captures belong to the same tenant")
    if len(snapshots) > 20:
        raise ValueError("Select at most 20 captures")
    approvals = records(directory, "exception")
    revocations = records(directory, "exception-revocation")
    entries = []
    skipped = []
    for name in snapshots:
        try:
            bundle, result = evaluate_standard(directory, standard, name, confirmed=True)
            stamp = capture_time(bundle.get("captured_at"))
            if stamp is None:
                raise ValueError("Capture timestamp unavailable")
            basis, start = approval_observation_window(bundle, stamp)
            candidates = exception_candidates(bundle, standard, result, include_legacy=True)
            active = (historical_approvals(approvals, revocations, standard["id"], candidates, stamp,
                                           observed_since=start) if start is not None else {})
            apply_approvals(result, candidates, active)
            counts = Counter(row["status"] for row in result["findings"])
            entries.append({"snapshot": name, "captured_at": stamp.isoformat(), "counts": dict(counts),
                            "known_recipients": result["target_count"], "unknown_membership": result["unknown_membership"],
                            "devices_with_evidence_gaps": sum(bool(row.get("has_gaps")) or row["status"] == "membership_unverified" for row in result["findings"]),
                            "active_approval_count": len(active), "findings": result["findings"],
                            "approval_time_basis": basis,
                            "approval_window_started_at": start.isoformat() if basis == "checkpoint_window" else None})
        except (ValueError, KeyError, TypeError, OSError):
            skipped.append({"snapshot": name, "reason": "Timestamp, tenant, baseline, target identity or evidence could not be verified"})
    entries.sort(key=lambda row: (row["captured_at"], row["snapshot"]))
    return {"standard_id": standard["id"], "entries": entries, "skipped": skipped,
            "approval_policy": "UTC expiry date; mixed-time approvals must cover the whole verified checkpoint window. Unknown approval window or revocation timing cannot qualify an approval.", "safe_to_apply": False}
