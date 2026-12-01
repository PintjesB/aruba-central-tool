"""Shared read-only variant evidence for aggregate and detailed reports."""
from .central_tool import field_differences
from .standard_evidence import profile_conflict_kind


def expanded_differences(left, right, path=()):
    """Expose literal positions in ordered arrays, never infer rule alignment."""
    if isinstance(left, list) and isinstance(right, list):
        for i in range(max(len(left), len(right))):
            if i >= len(left):
                yield {"path": [*path, i], "kind": "missing_local", "reference_value": right[i]}
            elif i >= len(right):
                yield {"path": [*path, i], "kind": "missing_reference", "local_value": left[i]}
            else:
                yield from expanded_differences(left[i], right[i], (*path, i))
    elif isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(left.keys() | right.keys()):
            if key not in left:
                yield {"path": [*path, key], "kind": "missing_local", "reference_value": right[key]}
            elif key not in right:
                yield {"path": [*path, key], "kind": "missing_reference", "local_value": left[key]}
            else:
                yield from expanded_differences(left[key], right[key], (*path, key))
    else:
        yield from field_differences(left, right, path)


def variant_pairs(group):
    if group.get("comparison_kind") == "cross_function":
        return [(c["left_variant"], c["right_variant"]) for c in group["comparisons"]]
    return [(1, n) for n in range(2, len(group["variants"]) + 1)]


def consistent_count_omission(module, observation):
    left, right = observation.get("collection_body"), observation.get("individual_body")
    return (observation.get("collection_state") == "present"
            and isinstance(left, dict) and isinstance(right, dict)
            and profile_conflict_kind(module, left, right) == "server_count_consistent_omission")


def zero_count_only_omission(module, observation):
    """Zero reported with no membership list is evidence, not a confirmed empty group."""
    left, right = observation.get("collection_body"), observation.get("individual_body")
    return (observation.get("collection_state") == "present"
            and isinstance(left, dict) and isinstance(right, dict)
            and profile_conflict_kind(module, left, right) == "server_count_list_unavailable"
            and type(left.get("servers-count")) is int and left["servers-count"] == 0
            and "servers" not in left and "servers" not in right)


def variant_review_summary(groups):
    """Count mutually exclusive review/evidence groups, not unique defects."""
    summary = dict.fromkeys(("returned_difference_groups", "unresolved_conflict_groups",
                             "review_groups", "evidence_only_groups",
                             "consistent_count_omission_groups", "zero_count_only_omission_groups"), 0)
    for group in groups:
        explicit = any(
            diff["kind"] not in ("missing_local", "missing_reference", "null_vs_value")
            for left, right in variant_pairs(group)
            for diff in expanded_differences(group["variants"][left-1]["body"],
                                             group["variants"][right-1]["body"]))
        conflicts = group.get("individual_conflicts", [])
        consistent = [consistent_count_omission(group["module"], obs) for obs in conflicts]
        zero_only = [zero_count_only_omission(group["module"], obs) for obs in conflicts]
        unresolved = any(not (a or b) for a, b in zip(consistent, zero_only))
        summary["returned_difference_groups"] += explicit
        summary["unresolved_conflict_groups"] += unresolved
        summary["consistent_count_omission_groups"] += any(consistent)
        summary["zero_count_only_omission_groups"] += any(zero_only)
        summary["review_groups"] += explicit or unresolved
        summary["evidence_only_groups"] += not (explicit or unresolved)
    return summary
