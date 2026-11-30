"""Qualify one saved consolidation candidate against fresh read-only Central evidence.

This connects independently reconstructed advisor choices to the restricted
VLAN lab planner without generating an executable plan or writing to Central.
"""
import argparse
from collections import Counter
import getpass
import json
import os
from pathlib import Path

from .central_tool import Central, EU_REGIONS, PERSONAS, detect_region, health_serial, write_private
from .config_app import Workspace, audit_files
from .review_dispositions import snapshot_binding
from .review_manifest import reconstruct_selection
from .vlan_change import LabEvidenceError, capture, exact, prepare, writable


def candidate_requests(findings, *, include_library=False):
    counts = Counter()
    candidates = []
    for finding in findings:
        if finding.get("module") != "layer2-vlan":
            continue
        counts["vlan_findings"] += 1
        if finding.get("protected_svi_review"):
            counts["protected_svi_review"] += 1
            continue
        if finding.get("preview_selectable") is not True or finding.get("persona") not in PERSONAS:
            counts["review_blocked"] += 1
            continue
        action = finding.get("action")
        if action not in ("remove_override", "promote_local") and not (include_library and action=="reuse_library"):
            counts["unsupported_lab_mapping"] += 1
            continue
        sources = finding.get("sources") or []
        if not sources or any(row.get("kind") != "device" or not isinstance(row.get("scope"), str)
                              or not row["scope"].isdigit() for row in sources):
            counts["non_device_source"] += 1
            continue
        source_ids = sorted({row["scope"] for row in sources})
        if len(source_ids) != len(sources):
            counts["duplicate_sources"] += 1
            continue
        body, vid = finding.get("local"), finding.get("identity")
        try:
            writable(body)
            if vid != str(body["vlan"]):
                raise ValueError("VLAN identity mismatch")
        except (ValueError, TypeError, KeyError):
            counts["unsupported_vlan_body"] += 1
            continue
        options = [None] if action == "remove_override" else [
            p["scope"] for p in finding.get("placement_options", [])
            if p.get("kind") in ("site", "group", "collection", "global")
            and isinstance(p.get("scope"), str) and p["scope"].isdigit()
            and p.get("membership_status") == "exact_observed_recipient_set"
            and not p.get("additional_devices") and not p.get("unknown_membership")
            and {row["scope"] for row in p.get("intended_devices", [])} == set(source_ids)
            and p["scope"] not in {d["destination"] for d in finding.get("blocked_destinations", [])}]
        if action == "promote_local" and len(source_ids) < 2:
            options = []
        if include_library and action in ("promote_local","reuse_library") and not any(d["destination"]=="library" for d in finding.get("blocked_destinations",[])):
            if action=="reuse_library":options=[None]
            elif len(source_ids)>=2:options.append("library")
        if not options:
            counts["no_exact_supported_destination"] += 1
            continue
        for target in options:
            candidates.append({"id": finding["id"], "persona": finding["persona"],
                               "vlan": vid, "sources": source_ids, "body": body, "target": target,
                               "mode": "library_source_reuse" if action=="reuse_library" else "library_source_create_or_reuse" if target=="library" else "remove" if action == "remove_override" else "promote"})
        counts["supported_findings"] += 1
    candidates.sort(key=lambda row: (row["mode"] != "remove", -len(row["sources"]), row["id"], row["target"] or ""))
    return candidates, dict(counts)


def saved_identity(bundle, persona):
    scopes = bundle["results"][persona]["scopes"]
    global_ids = {str(row["id"]) for row in scopes if row["kind"] == "global"}
    devices = {str(row["id"]): health_serial(row.get("metadata"))
               for row in scopes if row["kind"] == "device"}
    if len(global_ids) != 1 or not devices or not all(devices.values()):
        raise ValueError("Saved scope identity not qualified")
    if len(devices) != sum(row["kind"] == "device" for row in scopes):
        raise ValueError("Duplicate saved device identity")
    return {"region": bundle["region"], "global_ids": global_ids, "devices": devices}


def live_identity_matches(saved, current):
    global_ids = {sid for sid, kind in current["kinds"].items() if kind == "global"}
    devices = {sid: health_serial(current["scope_identity"].get(sid))
               for sid, kind in current["kinds"].items() if kind == "device"}
    return (saved["region"] == current["region"] and saved["global_ids"] == global_ids
            and saved["devices"] == devices)


def reconstruct_live_candidate(client, request, identity, *, reader=capture):
    report = {"status": "capture_unqualified", "source_devices": len(request["sources"]),
              "mode": request["mode"], "operation_counts": {}, "write_authorized": False,
              "production_qualified": False, "write_permissions_verified": False}
    try:
        current = reader(client, request["persona"], request["vlan"], request["sources"])
    except LabEvidenceError as exc:
        report["reason"] = str(exc)
        return report, None
    except (ValueError, KeyError, TypeError, OSError, RuntimeError):
        return report, None
    try:
        if not live_identity_matches(identity, current):
            report["status"] = "scope_identity_changed"
            return report, None
        if any(not exact(current["local"][sid].get(request["vlan"]), request["body"])
               for sid in request["sources"]):
            report["status"] = "saved_source_body_changed"
            return report, None
        if request["mode"] in ("library_source_reuse","library_source_create_or_reuse"):
            from .library_vlan_review import library_source_review
            result=library_source_review(current,request["sources"],request["body"],reuse=request["mode"]=="library_source_reuse")
            report["status"]=result["status"]
            report["library_definition"]=result["library_definition"]
            report["existing_assignment_count"]=len(result["existing_assignments"])
            report["blocked_source_count"]=sum(bool(row["reasons"]) for row in result["sources"])
            report["block_reasons"]=dict(Counter(result["reasons"]+[reason for row in result["sources"] for reason in row["reasons"]]))
            report["coexistence_verified"]=False
            return report,None
        plan = prepare(current, request["mode"], request["sources"], request["target"])
    except LabEvidenceError as exc:
        report["status"] = "live_plan_blocked"
        report["reason"] = str(exc)
        return report, None
    except (ValueError, KeyError, TypeError):
        report["status"] = "live_plan_blocked"
        return report, None
    report["status"] = "read_only_reconstruction_passed"
    report["operation_counts"] = dict(Counter(op["kind"] for op in plan["operations"]))
    return report, plan



def qualify_candidate(client, request, identity, *, reader=capture):
    report, _ = reconstruct_live_candidate(client, request, identity, reader=reader)
    return report

def inspect_workspace(directory, snapshot=None, *, selection_manifest=None, include_library=False):
    workspace = Workspace(directory)
    files = audit_files(Path(directory))
    if not files:
        raise ValueError("No saved capture")
    explicit = selection_manifest is not None
    if explicit:
        if not isinstance(selection_manifest, dict):
            raise ValueError("Invalid original selection manifest")
        selected_snapshot = selection_manifest.get("snapshot")
        if not isinstance(selected_snapshot, str) or (snapshot is not None and snapshot != selected_snapshot):
            raise ValueError("Selected snapshot does not match original selection manifest")
        snapshot = selected_snapshot
    name = snapshot or files[0].name
    bundle = workspace.reviewed_snapshot(name)
    binding = snapshot_binding(workspace, name, bundle)
    findings = workspace.consolidation_snapshot(bundle)
    candidates, counts = candidate_requests(findings,include_library=explicit and include_library)
    selected_review = None
    if include_library:
        candidates=[r for r in candidates if r["mode"] in ("library_source_reuse","library_source_create_or_reuse")]
    if explicit:
        # Ignore all supplied proposal bodies, destinations outside the original
        # selection and browser summaries. Never replace an unsupported explicit
        # choice with a different automatically selected candidate.
        selected_review = reconstruct_selection(workspace, selection_manifest)
        selections = selected_review["selection_manifest"]["selections"]
        if len(selections) != 1:
            raise ValueError("Select exactly one proposal for bounded live qualification")
        selected = selections[0]
        candidates = [r for r in candidates if r["id"] == selected["id"] and r["target"] == selected["destination"]]
    action_counts = Counter()
    body_blocks = Counter()
    svi_counts = Counter()
    known_actions = {"remove_override", "promote_local", "reuse_library", "default_review",
                     "conflict", "create_library", "unassigned_library"}
    for finding in findings:
        if finding.get("module") != "layer2-vlan":
            continue
        action = finding.get("action")
        action_counts[action if action in known_actions else "other"] += 1
        if svi := finding.get("protected_svi_review"):
            body_blocks["SVI-associated VLAN is protected"] += 1
            svi_counts["findings"] += 1
            svi_counts["known_recipients"] += svi["known_recipients"]
            svi_counts["unknown_membership"] += len(svi["unknown_membership"])
            for state, count in svi["effective_outcomes"].items():
                svi_counts[state] += count
            continue
        if action not in ("remove_override", "promote_local") or finding.get("preview_selectable") is not True:
            continue
        try:
            writable(finding.get("local"))
        except LabEvidenceError as exc:
            body_blocks[str(exc)] += 1
    report = {"schema": 1, "kind": "anonymous_vlan_review_qualification", "counts": counts,
              "supported_options": len(candidates), "selection_mode": "explicit_manifest" if explicit else "automatic", "central_mutations": 0,
              "actions": dict(action_counts), "lab_body_block_reasons": dict(body_blocks),
              "protected_svi_observations": dict(svi_counts),
              "write_authorized": False, "safe_to_apply": False, "production_qualified": False,
              "status": "no_supported_saved_candidate", "live_qualification": "not_requested"}
    fallback = (workspace, name, bundle, binding, None, None)
    if not candidates:
        if explicit:
            report["status"] = "selected_proposal_not_supported"
        return report, fallback
    # Choose one bounded read-only candidate. The selection is independently
    # reconstructed; the actual plan is never published or executed.
    for request in candidates:
        manifest = {"schema": 1, "kind": "consolidation_selection", "snapshot": name,
                    "snapshot_binding": binding,
                    "selections": [{"id": request["id"], "destination": request["target"]}]}
        try:
            review = selected_review if explicit else reconstruct_selection(workspace, manifest)
            if len(review["recommendations"]) != 1 or review["validation"]["uncertain_recipient_pairs"]:
                raise ValueError("Uncertain recipient coverage")
            proposal = review["recommendations"][0]
            if not exact(proposal["local"], request["body"]):
                raise ValueError("Saved proposal changed")
            identity = saved_identity(bundle, request["persona"])
        except (ValueError, KeyError, TypeError):
            report["counts"]["candidate_selection_blocked"] = report["counts"].get("candidate_selection_blocked", 0) + 1
            continue
        report.update(status="saved_candidate_selected", selected_mode=request["mode"],
                      selected_source_devices=len(request["sources"]))
        return report, (workspace, name, bundle, binding, request, identity)
    report["status"] = "saved_selection_blocked"
    return report, fallback


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--snapshot")
    parser.add_argument("--preview", type=Path, help="Qualify exactly one selection from a private exported preview or reconstructed plan")
    parser.add_argument("--live", action="store_true", help="Read fresh VLAN discovery evidence and optionally qualify one supported proposal; no writes")
    parser.add_argument("--max-scopes", type=int, choices=range(1, 41), default=20, help="Bound independent live VLAN discovery scope reads")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--library-readiness",action="store_true",help="Review exact explicitly selected Library source-scope readiness; never generate a lab write plan")
    parser.add_argument("--lab-plan-output", type=Path, help="Private fresh laboratory plan; requires --live and one explicit --preview. No writes.")
    args = parser.parse_args()
    if args.lab_plan_output is not None:
        if not args.live or args.preview is None:parser.error("Lab handoff requires an explicit selection and live reads")
        if args.lab_plan_output.exists() or args.lab_plan_output.is_symlink() or args.lab_plan_output.resolve()==args.output.resolve():parser.error("Choose a separate new private plan filename")
    if args.library_readiness and (args.preview is None or not args.live or args.lab_plan_output is not None):parser.error("Library readiness requires an explicit selection and live reads, without plan output")
    lab_plan = None
    if args.output.exists() or args.output.is_symlink():
        parser.error("Output already exists")
    try:
        manifest = None
        if args.preview is not None:
            payload = json.loads(args.preview.read_text(encoding="utf-8"))
            if isinstance(payload,dict) and payload.get("kind")=="consolidation_selection":payload={"selection_manifest":payload}
            if not isinstance(payload, dict) or not isinstance(payload.get("selection_manifest"), dict):
                raise ValueError("Original selection manifest required")
            manifest = payload["selection_manifest"]
        report, context = inspect_workspace(args.directory, args.snapshot, selection_manifest=manifest,include_library=args.library_readiness)
        if args.live and args.preview is not None and (context is None or context[4] is None):
            report["live_qualification"] = "selected_proposal_blocked_no_live_requests"
        elif args.live and context is not None:
            workspace, name, bundle, binding, request, identity = context
            region = bundle["region"]
            if region not in EU_REGIONS:
                raise ValueError("Unqualified API region")
            token = os.getenv("CENTRAL_ACCESS_TOKEN")
            client_id = os.getenv("CENTRAL_CLIENT_ID")
            secret = os.getenv("CENTRAL_CLIENT_SECRET")
            if not token:
                client_id = client_id or getpass.getpass("Central client ID: ")
                secret = secret or getpass.getpass("Central client secret: ")
            client = Central(region, token, client_id, secret)
            try:
                detect_region(client, region)
                from .vlan_live_baseline import read_only_baseline
                report["live_baseline"] = read_only_baseline(client, bundle, max_scopes=args.max_scopes)
                if request is not None and report["live_baseline"]["status"] == "read_only_baseline_collected":
                    if args.lab_plan_output is not None:
                        report["live_qualification"], lab_plan = reconstruct_live_candidate(client, request, identity)
                    else:
                        report["live_qualification"] = qualify_candidate(client, request, identity)
                else:
                    report["live_qualification"] = "no_supported_candidate" if request is None else "identity_continuity_unqualified"
            finally:
                client.client_id = client.client_secret = client.token = None
            if snapshot_binding(workspace, name, bundle) != binding:
                raise ValueError("Saved capture changed during qualification")
        elif args.live:
            report["live_qualification"] = "no_supported_candidate"
        if args.lab_plan_output is not None:
            report["private_lab_plan_created"] = lab_plan is not None
            if lab_plan is not None:
                from .vlan_change import digest
                write_private(args.lab_plan_output, lab_plan)
                report["lab_plan_sha256"] = digest(lab_plan)
        write_private(args.output, report)
        print("Read-only VLAN review qualification saved.")
        if args.lab_plan_output is not None and lab_plan is None:
            print("Lab handoff blocked; no plan created.")
            return 1
        if args.library_readiness:
            qualification=report["live_qualification"]
            return 0 if isinstance(qualification,dict) and qualification.get("status")=="baseline_qualified_lab_required" else 1
        return 0
    except (ValueError, KeyError, TypeError, OSError, RuntimeError):
        parser.error("Qualification blocked; verify the private capture and Central access")


if __name__ == "__main__":
    raise SystemExit(main())
