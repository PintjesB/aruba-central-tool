"""Read-only reconstruction of a laboratory transaction journal.

Journal records are evidence of acknowledgement, not proof of deployment.
An interrupted pending operation has at least two possible direct states.
Never issue a write, automatic retry, or rollback from this module.
"""
import json
from pathlib import Path

from .vlan_change import prepare, exact, transition, inverse, direct_state, device_state, digest, require


def replay_journal(records):
    require(isinstance(records, list) and records and isinstance(records[0], dict)
            and records[0].get("status") == "prepared", "Journal has no qualified prepared plan")
    plan = records[0].get("plan")
    require(isinstance(plan, dict) and plan.get("schema") == 1
            and plan.get("kind") == "lab_vlan_plan" and plan.get("production_qualified") is False,
            "Unqualified laboratory plan")
    baseline = plan["baseline"]
    require(exact(prepare(baseline, plan["mode"], plan["sources"], plan["target"]), plan),
            "Journal plan does not reconstruct")
    expected, applied = baseline, []
    phase, pending, unverified, terminal = "forward", None, None, None
    acknowledged, verified, compensated = 0, 0, 0
    restoration_evidence = "not_recorded"
    for row in records[1:]:
        require(isinstance(row, dict) and terminal is None, "Invalid record after terminal journal status")
        event, operation = row.get("status"), row.get("operation")
        if event == "write_pending":
            require(phase == "forward" and pending is None and unverified is None
                    and acknowledged < len(plan["operations"])
                    and exact(operation, plan["operations"][acknowledged]), "Invalid pending write order")
            pending = operation
        elif event == "write_acknowledged":
            require(phase == "forward" and pending is not None and exact(operation, pending),
                    "Unqualified write acknowledgement")
            expected = transition(expected, pending)
            applied.append(pending)
            unverified, pending = pending, None
            acknowledged += 1
        elif event == "verified_step":
            require(phase == "forward" and unverified is not None and exact(operation, unverified),
                    "Unqualified forward verification")
            unverified = None
            verified += 1
        elif event == "uncertain_write":
            require(phase == "forward" and pending is not None and exact(operation, pending),
                    "Unqualified uncertain write")
            terminal = event
        elif event == "verification_failed":
            require(phase == "forward" and pending is None, "Invalid rollback transition")
            phase, unverified = "rollback", None
        elif event == "rollback_pending":
            require(phase == "rollback" and pending is None and unverified is None and applied
                    and exact(operation, inverse(applied[-1])), "Invalid rollback operation order")
            pending = operation
        elif event == "rollback_acknowledged":
            require(phase == "rollback" and pending is not None and exact(operation, pending),
                    "Unqualified rollback acknowledgement")
            expected = transition(expected, pending)
            applied.pop()
            unverified, pending = pending, None
            compensated += 1
        elif event == "rollback_verified":
            require(phase == "rollback" and unverified is not None and exact(operation, unverified),
                    "Unqualified rollback verification")
            unverified = None
        elif event == "verified_complete":
            require(phase == "forward" and pending is None and unverified is None
                    and verified == acknowledged == len(plan["operations"])
                    and exact(row.get("observed"), device_state(baseline)), "Unqualified terminal verification")
            terminal = event
        elif event == "restored":
            require(phase == "rollback" and pending is None and unverified is None and not applied
                    and exact(direct_state(expected), direct_state(baseline)), "Unqualified restoration")
            if "observed" in row or "direct" in row:
                require(exact(row.get("observed"),device_state(baseline))
                        and exact(row.get("direct"),direct_state(baseline)),
                        "Restoration observation differs from baseline")
                restoration_evidence = "recorded_baseline_match"
            terminal = event
        elif event == "blocked_before_write":
            require(phase == "rollback" and acknowledged == 0 and pending is None and not applied,
                    "Unqualified no-write outcome")
            terminal = event
        elif event == "manual_recovery_required":
            require(phase == "rollback", "Unexpected manual recovery transition")
            terminal = event
        else:
            raise ValueError("Unrecognized journal event")
    return {"plan": plan, "expected": expected, "pending": pending, "unverified": unverified,
            "phase": phase, "terminal": terminal, "acknowledged": acknowledged,
            "verified": verified, "compensated": compensated, "applied": len(applied),
            "restoration_evidence": restoration_evidence}


def read_journal(path):
    path = Path(path)
    require(not path.is_symlink() and path.is_file(), "Journal unavailable")
    def stamp():
        s = path.stat()
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
    before = stamp()
    require(before[2] <= 128 * 1024 * 1024, "Journal exceeds inspection size limit")
    content = path.read_bytes()
    require(not path.is_symlink() and before == stamp(), "Journal changed during inspection")
    # Never infer a complete event from a truncated append. A partial final
    # record could contain acknowledgement of a committed mutation.
    truncated = not content.endswith(b"\n")
    lines = content.splitlines()
    if truncated:
        lines = lines[:-1]
    records = [json.loads(line) for line in lines]
    result = replay_journal(records)
    result["truncated_record"] = truncated
    return result


def recovery_report(replay, *, current=None, live_requested=False):
    plan = replay["plan"]
    baseline, expected = plan["baseline"], replay["expected"]
    pending = replay["pending"]
    truncated = replay.get("truncated_record", False)
    terminal = replay["terminal"]
    status = ("truncated_record" if truncated else terminal or
              ("pending_operation_uncertain" if pending is not None else
               "acknowledged_not_verified" if replay["unverified"] is not None else "interrupted"))
    result = {"schema": 1, "kind": "lab_vlan_journal_inspection",
              "journal_status": status, "plan_sha256": digest(plan),
              "acknowledged_forward_operations": replay["acknowledged"],
              "verified_forward_operations": replay["verified"],
              "acknowledged_rollback_operations": replay["compensated"],
              "acknowledged_operations_not_compensated": replay["applied"],
              "pending_operation_uncertain": pending is not None or truncated,
              "journal_restoration_evidence": replay.get("restoration_evidence","not_recorded"),
              "central_mutations": 0, "write_authorized": False, "safe_to_apply": False,
              "production_qualified": False, "live_comparison": "capture_unqualified" if live_requested else "not_requested",
              "matching_direct_state_candidates": [], "observed_device_baseline_matches": None}
    if current is not None:
        candidates = {"original_baseline": baseline, "acknowledged_state": expected}
        if pending is not None:
            candidates["if_pending_operation_applied"] = transition(expected, pending)
        result["matching_direct_state_candidates"] = [
            label for label, state in candidates.items() if exact(direct_state(current), direct_state(state))]
        result["observed_device_baseline_matches"] = exact(device_state(current), device_state(baseline))
        result["live_comparison"] = "candidate_matches" if result["matching_direct_state_candidates"] else "unexplained_drift"
    # Even an exact match cannot attribute causation or establish that
    # propagation is complete; manual recovery remains independently reviewed.
    return result


def anonymous_lab_acceptance(replay, *, current=None, live_requested=False):
    """Report reconstructed journal evidence separately from fresh state and lab isolation.

    Neither the journal nor an API response establishes that the operator
    selected a physically isolated lab. Never export plan hashes or identities.
    """
    from .vlan_change import postcheck, direct_local
    report=recovery_report(replay,current=current,live_requested=live_requested)
    report.pop("plan_sha256",None)
    report["kind"]="anonymous_lab_vlan_acceptance"
    report["isolated_lab_environment_verified"]=False
    report["traffic_verified"]=False
    report["fresh_terminal_state"]="not_requested" if not live_requested else "capture_unqualified"
    if current is None:return report
    report["fresh_terminal_state"]="terminal_journal_unqualified"
    if replay.get("truncated_record") or replay["pending"] is not None or replay["unverified"] is not None:
        return report
    plan=replay["plan"]
    try:
        if replay["terminal"]=="verified_complete":
            observed=postcheck(None,plan,reader=lambda *_:current)
            report["fresh_terminal_state"]=observed["status"]
            report["source_checks"]=len(observed["source_checks"])
            report["destination_checks"]=len(observed["destination_checks"])
        elif replay["terminal"]=="restored":
            baseline=plan["baseline"]
            vid=plan["vlan"]
            sources=plan["sources"]
            restored=(exact(direct_state(current),direct_state(baseline))
                      and exact(device_state(current),device_state(baseline))
                      and all(direct_local(current,sid,vid,baseline["local"][sid][vid]) for sid in sources))
            report["fresh_terminal_state"]="observed_baseline_restored" if restored else "review_required"
    except (ValueError,KeyError,TypeError):
        report["fresh_terminal_state"]="capture_unqualified"
    return report
