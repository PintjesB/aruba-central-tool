"""Local correlation of Central NAC UI observations to exact saved rule occurrences.

https://arubanetworking.hpe.com/techdocs/new-central-review/content/nac/nac-monitoring.htm
Operator-entered observations are not independently verified API evidence.
Never export identifiers, change Central, or promote reference graph edges.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

from .central_tool import profile_body, write_private
from .nac_authorization import nac_collection
from .residual_role_runtime_probe import residual_targets, attach_rule_names, captured_rule_name


def candidate_rows(bundle, references):
    _, _, candidates = residual_targets(references)
    attach_rule_names(bundle, candidates)
    view = nac_collection(bundle, "authz-policies")
    profiles = view.get("profiles", {}) if view.get("status") == "list_parsed" else {}
    names = Counter(profile_body(p).get("name") for p in profiles.values()
                    if isinstance(p, dict) and isinstance(profile_body(p).get("name"), str))
    rows = []
    for row in candidates:
        profile = profiles.get(row["policy_id"])
        body = profile_body(profile) if isinstance(profile, dict) else {}
        name = body.get("name")
        rules = body.get("rule")
        rule = row.get("rule_name")
        unique = (isinstance(name, str) and bool(name.strip()) and names[name] == 1
                  and isinstance(rule, str) and bool(rule.strip()) and isinstance(rules, list)
                  and sum(captured_rule_name(x) == rule for x in rules) == 1)
        rows.append({"policy_id": row["policy_id"], "rule_index": row["captured_rule_index"],
                     "policy": name, "rule": rule, "role": row["role"],
                     "qualified": bool(unique and row["identity_qualified"])})
    return rows


def review(rows, observations, *, now=None):
    if not isinstance(observations, list) or len(observations) > 200:
        raise ValueError("Invalid observation list")
    now = now or datetime.now(timezone.utc)
    counts = Counter()
    qualified = Counter((r["policy"], r["rule"], r["role"]) for r in rows if r["qualified"])
    matches = set()
    for obs in observations:
        if not isinstance(obs, dict) or set(obs) != {"policy", "rule", "role", "authentication_time"}:
            counts["invalid_observations"] += 1
            continue
        if not all(isinstance(obs[k], str) and obs[k].strip() for k in obs):
            counts["invalid_observations"] += 1
            continue
        try:
            stamp = datetime.fromisoformat(obs["authentication_time"].replace("Z", "+00:00"))
            if stamp.tzinfo is None or stamp > now:
                raise ValueError("Invalid time")
        except ValueError:
            counts["invalid_observations"] += 1
            continue
        key = (obs["policy"], obs["rule"], obs["role"])
        if qualified[key] != 1:
            counts["unmatched_or_ambiguous_observations"] += 1
            continue
        matches.add(key)
        counts["matched_observations"] += 1
    return {"schema": 1, "kind": "anonymous_operator_nac_decision_correlation",
            "candidate_observations": len(rows),
            "uniquely_named_candidates": sum(qualified[k] == 1 for k in qualified),
            "operator_correlated_candidates": len(matches),
            "remaining_without_operator_correlation": len(rows) - len(matches),
            "outcomes": dict(counts), "authorization_decisions_verified": 0,
            "source": "operator_transcribed_central_nac_ui",
            "central_mutations": 0, "complete": False, "safe_to_apply": False}


def review_browser_records(rows, evidence, *, now=None):
    """Correlate sanitized records exported by an operator's authenticated GUI.

    An import is not an independent API read. Exact names are required, so a
    historical rule name cannot qualify a renamed rule or current deployment.
    """
    if (not isinstance(evidence, dict)
            or set(evidence) != {"schema", "kind", "records"}
            or type(evidence["schema"]) is not int or evidence["schema"] != 1
            or evidence["kind"] != "private_nac_browser_records"
            or not isinstance(evidence["records"], list)
            or len(evidence["records"]) > 200):
        raise ValueError("Invalid browser evidence envelope")
    now = now or datetime.now(timezone.utc)
    fields = {"policy", "rule", "role", "authType", "authenticated",
              "authorized", "status", "timestamp"}
    outcomes = Counter()
    accepted = []
    unattributed = 0
    for record in evidence["records"]:
        if (not isinstance(record, dict) or set(record) != fields
                or not all(isinstance(record[k], str) for k in ("policy", "rule", "role"))
                or not all(isinstance(record[k], str) and record[k].strip()
                           for k in ("authType", "status", "timestamp"))
                or type(record["authenticated"]) is not bool
                or type(record["authorized"]) is not bool):
            outcomes["invalid_records"] += 1
            continue
        try:
            stamp = datetime.strptime(record["timestamp"], "%Y-%m-%d %H:%M:%S.%f %z UTC")
            if stamp.utcoffset() != timezone.utc.utcoffset(stamp) or stamp > now:
                raise ValueError("Invalid record time")
        except ValueError:
            outcomes["invalid_records"] += 1
            continue
        if not (record["authenticated"] and record["authorized"] and record["status"] == "accept"):
            outcomes["not_successful"] += 1
            continue
        if not all(record[k].strip() for k in ("policy", "rule", "role")):
            unattributed += 1
            outcomes["successful_unattributed_records"] += 1
            continue
        accepted.append({"policy": record["policy"], "rule": record["rule"],
                         "role": record["role"], "authentication_time": stamp.isoformat()})
    result = review(rows, accepted, now=now)
    result["kind"] = "anonymous_browser_nac_decision_correlation"
    result["source"] = "operator_supplied_sanitized_central_gui_graphql"
    result["browser_records"] = len(evidence["records"])
    result["successful_browser_records"] = len(accepted) + unattributed
    result["successful_attributed_browser_records"] = len(accepted)
    result["successful_unattributed_browser_records"] = unattributed
    result["browser_correlated_candidates"] = result.pop("operator_correlated_candidates")
    result["remaining_without_browser_correlation"] = result.pop("remaining_without_operator_correlation")
    result["browser_record_outcomes"] = dict(outcomes)
    result["current_configuration_at_authentication_verified"] = False
    result["independent_api_reads"] = 0
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--snapshot")
    parser.add_argument("--output", type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare", action="store_true", help="Write a private worklist; keep local")
    group.add_argument("--evidence", type=Path, help="Read the filled private worklist; output anonymous counts")
    group.add_argument("--browser-evidence", type=Path, help="Import sanitized GUI GraphQL records; output anonymous counts")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new report filename")
    from .config_app import Workspace, audit_files
    from .review_dispositions import snapshot_binding
    try:
        w = Workspace(args.directory)
        files = audit_files(w.directory)
        if not files:
            raise ValueError("No saved capture")
        name = args.snapshot or files[0].name
        bundle = w.reviewed_snapshot(name)
        binding = snapshot_binding(w, name, bundle)
        rows = candidate_rows(bundle, w.advanced_snapshot(bundle)["references"])
        if args.prepare:
            result = {"schema": 1, "kind": "private_nac_decision_worklist",
                      "capture_binding": binding, "snapshot": name,
                      "candidates": rows, "observations": []}
        elif args.browser_evidence:
            evidence = json.loads(args.browser_evidence.read_text(encoding="utf-8-sig"))
            result = review_browser_records(rows, evidence)
        else:
            evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
            if (evidence.get("schema") != 1 or evidence.get("kind") != "private_nac_decision_worklist"
                    or evidence.get("capture_binding") != binding or evidence.get("candidates") != rows):
                raise ValueError("Worklist does not match the saved capture")
            result = review(rows, evidence.get("observations"))
        if snapshot_binding(w, name, bundle) != binding:
            raise ValueError("Capture changed")
        write_private(args.output, result)
        if not args.prepare:
            print(json.dumps(result, indent=2))
    except (ValueError, KeyError, TypeError, RuntimeError, OSError):
        parser.exit(1, "NAC decision review blocked; verify capture and private worklist.\n")


if __name__ == "__main__":
    main()
