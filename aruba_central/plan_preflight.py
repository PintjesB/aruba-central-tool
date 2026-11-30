"""Revalidate a private exported review against a newer saved capture.

This is an offline evidence comparison, not a live write preflight, approval,
deployment simulation or proof of operational equivalence.
"""
import argparse
import json
from pathlib import Path

from .config_app import Workspace
from .review_manifest import reconstruct_selection
from .review_dispositions import snapshot_binding
from .remediation_review import comparable, same_device, scope_meta
from .central_tool import canonical, write_private


def assignment_evidence(bundle, module, identity, *, contexts=()):
    """Preserve qualification changes as well as the exact assignment records.

    The merged inventory may keep a positive row when a scoped read disagrees.
    An unchanged row is therefore not sufficient evidence of an unchanged read.
    """
    from .scope_evidence import assignment_identity
    view = (bundle.get("library") or {}).get("assignments") or {}
    rows = [row for row in view.get("rows",[]) if isinstance(row,dict)
            and row.get("profile-type") == module and str(row.get("profile-instance")) == identity]
    def quality(read):
        return {"status": read.get("status", "not_collected"),
                **{key: read[key] for key in ("collection_count_verified","pagination_status",
                    "http_error","rejected_rows") if key in read}}
    exact = set(contexts)
    for row in rows:
        selector = assignment_identity(row)
        if selector is not None:
            exact.add((selector[1], selector[0]))
    scoped = [{"persona": persona, "scope": sid, **quality(
        view.get("scope_reads", {}).get(persona, {}).get(sid, {}))}
        for persona,sid in sorted(exact)]
    keyed = []
    for record in (bundle.get("keyed_assignment_details") or {}).get("records", []):
        if not isinstance(record,dict):
            continue
        selector = assignment_identity(record.get("selector"))
        if selector is None or selector[2:] != (module, identity):
            continue
        keyed.append({"selector": list(selector), "status": record.get("status","not_collected"),
                      **{key: record[key] for key in ("identity_format","body_matches_inventory",
                          "missing_identity_fields","http_error","raw") if key in record}})
    return {"inventory":quality(view), "rows":sorted(canonical(row) for row in rows),
            "scope_reads":scoped, "keyed_reads":sorted(keyed,key=canonical)}


def revalidate_plan(workspace, manifest, current_name, *, confirmed=False):
    if not confirmed:
        raise ValueError("Confirm both captures belong to the same tenant")
    plan = reconstruct_selection(workspace,manifest)
    previous = plan["selection_manifest"]["snapshot"]
    if previous == current_name:
        raise ValueError("Choose a newer capture")
    before = workspace.reviewed_snapshot(previous)
    before_binding = snapshot_binding(workspace,previous,before)
    if before_binding != plan["selection_manifest"]["snapshot_binding"]:
        raise ValueError("Original snapshot changed")
    current_workspace = Workspace(workspace.directory)
    after = current_workspace.reviewed_snapshot(current_name)
    current_binding = snapshot_binding(current_workspace,current_name,after)
    identity_checks = comparable(before,after,confirmed)
    current_by_id = {f["id"]:f for f in current_workspace.consolidation_snapshot(after)}
    combined_reasons = []
    rows = []
    current_manifest = {**plan["selection_manifest"],"snapshot":current_name,"snapshot_binding":current_binding}
    current_plan = None
    if all(s["id"] in current_by_id and current_by_id[s["id"]]["preview_selectable"] for s in current_manifest["selections"]):
        try:
            current_plan = reconstruct_selection(current_workspace,current_manifest)
        except ValueError:
            combined_reasons.append("combined_review_selection_no_longer_passes")
    else:
        combined_reasons.append("one_or_more_prior_proposals_changed_or_missing")
    rebuilt = {f["id"]:f for f in current_plan["recommendations"]} if current_plan is not None else {}
    from .preflight_evidence import (compare_profile_evidence,compare_prerequisite_evidence,
        prerequisite_index,compare_transitive_prerequisites)
    old_index=prerequisite_index(workspace.advanced_snapshot(before)["references"])
    new_index=prerequisite_index(current_workspace.advanced_snapshot(after)["references"])
    target_cache={}
    from .destination_review import DestinationEvidence, destination_prerequisite_review
    current_destination_index=DestinationEvidence(after)
    for proposal in plan["recommendations"]:
        fid,persona,module,identity = (proposal[k] for k in ("id","persona","module","identity"))
        reasons = []
        current = current_by_id.get(fid)
        if not current or not current["preview_selectable"]:
            reasons.append("proposal_evidence_changed_or_missing")
        if current_plan is not None:
            if proposal["dependency_review"] != rebuilt[fid]["dependency_review"]:
                reasons.append("dependency_evidence_changed")
            if proposal["recipient_evidence"] != rebuilt[fid]["recipient_evidence"]:
                reasons.append("recipient_evidence_changed")
            if proposal["selected_destination"] != rebuilt[fid]["selected_destination"]:
                reasons.append("destination_evidence_changed")
        destination = proposal.get("selected_destination") or {}
        before_compatibility = proposal["destination_prerequisites"]
        after_compatibility = destination_prerequisite_review(after,proposal,destination,proposal["recipient_evidence"],index=current_destination_index)
        compatibility_changed = canonical(before_compatibility) != canonical(after_compatibility)
        if compatibility_changed:
            reasons.append("destination_prerequisite_evidence_changed")
        if before_compatibility["truncated"] or after_compatibility["truncated"]:
            reasons.append("destination_prerequisite_review_truncated")
        # Check all device observations, including outside recipients; a
        # matching scope ID alone cannot establish device continuity.
        device_ids = {str(row["scope"]) for values in proposal.get("observed_devices",{}).values() for row in values}
        device_ids.update(str(row["scope"]) for values in proposal["recipient_evidence"].values() for row in values)
        for key in ("intended_devices","additional_devices","unknown_membership"):
            device_ids.update(str(row["scope"]) for row in destination.get(key,[]))
        source_scopes = {str(row["scope"]):row["kind"] for row in proposal["sources"]}
        if destination.get("kind") not in (None,"library"):
            source_scopes[str(destination["scope"])] = destination["kind"]
        if any(scope_meta(before,persona,sid).get("kind") != kind or scope_meta(after,persona,sid).get("kind") != kind
               for sid,kind in source_scopes.items()):
            reasons.append("source_or_destination_scope_unverified")
        device_ids.update(sid for sid,kind in source_scopes.items() if kind == "device")
        unverified = sum(not same_device(before,after,persona,sid) for sid in device_ids)
        if unverified:
            reasons.append("device_identity_unverified")
        library_destination = destination.get("kind") == "library" or proposal["action"] == "reuse_library"
        prerequisites=compare_prerequisite_evidence(before,after,proposal,library_destination)
        transitive=compare_transitive_prerequisites(before,after,proposal,library_destination,
                                                    old_index,new_index,cache=target_cache)
        if prerequisites["changes"] or transitive["changes"]:
            reasons.append("prerequisite_profile_evidence_changed")
        if transitive["removed_or_changed_edges"] or transitive["added_or_changed_edges"]:
            reasons.append("prerequisite_graph_changed")
        if transitive["truncated"]:
            reasons.append("prerequisite_graph_review_truncated")
        profile_changes = compare_profile_evidence(before,after,persona,module,identity,library_destination)
        if profile_changes:
            reasons.append("exact_profile_evidence_changed")
        assignment_changes = None
        if library_destination:
            assignment_contexts = {(persona, str(sid)) for sid in destination.get("assignment_scopes", [])}
            old_assignments = assignment_evidence(before,module,identity,contexts=assignment_contexts)
            new_assignments = assignment_evidence(after,module,identity,contexts=assignment_contexts)
            if old_assignments != new_assignments:
                reasons.append("library_assignment_evidence_changed")
                assignment_changes = {"before":old_assignments,"after":new_assignments,
                                      "changed_sections":[key for key in old_assignments if old_assignments[key] != new_assignments[key]]}
        if current_plan is None and not reasons:
            reasons.append("combined_review_not_reconstructed")
        rows.append({"id":fid,"action":proposal["action"],"persona":persona,"module":module,"identity":identity,
                     "status":"review_required" if reasons else "observed_evidence_unchanged",
                     "reasons":reasons,"device_pairs_checked":len(device_ids),"unverified_device_pairs":unverified,
                     "profile_evidence_changes":profile_changes,"prerequisite_evidence":prerequisites,
                     "transitive_prerequisite_evidence":transitive,"assignment_evidence_changes":assignment_changes,
                     "destination_prerequisite_changes": {"before":before_compatibility,"after":after_compatibility}
                     if compatibility_changed else None})
    if current_plan is not None and (current_plan["review_order"] != plan["review_order"] or current_plan["validation"] != plan["validation"]):
        combined_reasons.append("combined_review_order_or_gate_evidence_changed")
    if (snapshot_binding(workspace,previous,before) != before_binding or
            snapshot_binding(current_workspace,current_name,after) != current_binding):
        raise ValueError("Snapshot changed during revalidation")
    matches=bool(current_plan is not None and not combined_reasons and all(not r["reasons"] for r in rows))
    return {"schema":1,"kind":"private_plan_preflight","selection_manifest":plan["selection_manifest"],
            "current_snapshot":current_name,"current_binding":current_binding,"identity_checks":identity_checks,
            "rows":rows,"combined_reasons":combined_reasons,
            "observed_review_matches": matches,
            "revalidated_selection":current_manifest if matches else None,
            "complete":False,"safe_to_apply":False}


def load_private_manifest(path):
    """Read only the selection from a bounded local export, never stored results."""
    path=Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Private plan unavailable")
    with path.open("rb") as stream:
        raw=stream.read(32*1024*1024+1)
    if len(raw)>32*1024*1024:
        raise ValueError("Private plan exceeds read bound")
    payload=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(payload,dict):
        raise ValueError("Invalid private plan")
    manifest=payload if payload.get("kind")=="consolidation_selection" else payload.get("selection_manifest")
    if not isinstance(manifest,dict) or manifest.get("kind")!="consolidation_selection":
        raise ValueError("Missing original selection manifest")
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--preview",type=Path,required=True)
    parser.add_argument("--current",required=True)
    parser.add_argument("--confirm-same-tenant",action="store_true",required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Output already exists; choose a new filename")
    try:
        manifest=load_private_manifest(args.preview)
        report=revalidate_plan(Workspace(args.directory),manifest,args.current,
                               confirmed=args.confirm_same_tenant)
        write_private(args.output,report)
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        parser.error("Plan revalidation failed; check the original manifest and both unchanged captures")
    print("Private captured-plan revalidation saved; no deployment qualification.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
