"""Conservative paired acceptance of observed Deep collection performance."""
from datetime import datetime
from math import isfinite

from .central_tool import health_serial
from .configuration_history import snapshot_identity_checks
from .coverage_diagnostics import compare_coverage


def numeric(value, *, integer=False, positive=False):
    return (type(value) in ((int,) if integer else (int, float))
            and isfinite(value) and (value > 0 if positive else value >= 0))


def topology(bundle):
    """Private selector identities and explicit device membership, never exported."""
    scopes = set()
    identities = set()
    for function, entry in bundle["results"].items():
        for scope in entry["scopes"]:
            metadata = scope.get("metadata") or {}
            serial = health_serial(metadata) if scope["kind"] == "device" else None
            if scope["kind"] == "device" and not serial:
                raise ValueError("Device identity missing")
            fields = tuple((key, str(metadata[key]) if metadata[key] is not None else None)
                           for key in ("siteId", "deviceGroupId", "collectionId") if key in metadata)
            selector = (function, str(scope["id"]), scope["kind"], serial, fields)
            identity = (function, str(scope["id"]))
            if identity in identities:
                raise ValueError("Duplicate scope identity")
            identities.add(identity)
            scopes.add(selector)
    if not scopes:
        raise ValueError("No topology")
    return scopes


def deep_collection_acceptance(previous, current, *, confirmed=False):
    """Compare measured workloads, not semantic completeness or production safety."""
    if not confirmed:
        raise ValueError("Confirm that both snapshots belong to the same tenant")
    identity = snapshot_identity_checks(previous, current)
    coverage = compare_coverage(previous, current)
    blockers = []
    try:
        before = datetime.fromisoformat(previous["captured_at"].replace("Z", "+00:00"))
        after = datetime.fromisoformat(current["captured_at"].replace("Z", "+00:00"))
        if before.tzinfo is None or after.tzinfo is None or before >= after:
            blockers.append("capture_order_unqualified")
    except (ValueError, KeyError, TypeError, AttributeError):
        blockers.append("capture_order_unqualified")
    try:
        topology_equal = topology(previous) == topology(current)
    except (ValueError, KeyError, TypeError):
        topology_equal = False
    if not topology_equal:
        blockers.append("scope_topology_changed_or_unqualified")
    if any(bundle.get("collection_strategy") != "deep" for bundle in (previous, current)):
        blockers.append("deep_collection_required")
    if any((bundle.get("keyed_profile_details") or {}).get("detail_strategy") != "adaptive"
           for bundle in (previous, current)):
        blockers.append("adaptive_detail_strategy_required")
    def fresh(bundle):
        checkpoint = bundle.get("collection_checkpoint")
        return (isinstance(checkpoint, dict) and checkpoint.get("mixed_capture_times") is False
                and (checkpoint.get("enabled") is False or
                     (type(checkpoint.get("reused_pairs")) is int and checkpoint["reused_pairs"] == 0
                      and isinstance(checkpoint.get("additional_observations_reused"), dict)
                      and all(type(n) is int and n == 0 for n in checkpoint["additional_observations_reused"].values()))))
    if not all(fresh(bundle) for bundle in (previous, current)):
        blockers.append("fresh_capture_required")
    losses = ("previous_only", "previous_duplicate_selectors", "current_duplicate_selectors",
              "previous_positive_now_unqualified", "previous_count_confirmed_now_unqualified")
    retained = not any(row[key] for row in coverage["selectors"].values() for key in losses)
    if not retained:
        blockers.append("selector_or_qualification_regression")
    if not all(coverage["selectors"][kind]["previous"] for kind in ("structured", "supplemental", "library", "keyed")):
        blockers.append("baseline_selector_coverage_unqualified")
    metrics = {}
    for label, section, key, integer, positive in (
            ("wall_seconds", "collection_timing", "elapsed_before_save_seconds", False, True),
            ("http_get_attempts", "http_get_transport", "http_get_attempts", True, True),
            ("http_get_429", "http_get_transport", "http_get_429", True, False),
            ("http_get_retries", "http_get_transport", "http_get_retries", True, False)):
        values = [(bundle.get(section) or {}).get(key) for bundle in (previous, current)]
        if not all(numeric(value, integer=integer, positive=positive) for value in values):
            blockers.append("missing_" + label)
            continue
        old, new = values
        metrics[label] = {"previous": old, "current": new, "delta": round(new-old, 3),
                          "change_percent": round((new-old)*100/old, 2) if old else None}
    if metrics.get("http_get_429", {}).get("current", 0):
        blockers.append("rate_limit_observed")
    comparable = not blockers
    improvement = comparable and all(metrics[key]["delta"] < 0 for key in ("wall_seconds", "http_get_attempts"))
    return {"schema": 1, "kind": "anonymous_deep_collection_acceptance",
            "identity_continuity": identity, "same_scope_topology": topology_equal,
            "retained_prior_selector_evidence": retained, "coverage_comparison": coverage,
            "metrics": metrics, "blocking_reasons": blockers,
            "comparable": comparable, "observed_time_and_request_improvement": improvement,
            "status": ("observed_improvement" if improvement else "no_joint_improvement") if comparable else "not_qualified",
            "complete": False, "safe_to_apply": False, "central_api_requests": 0}
