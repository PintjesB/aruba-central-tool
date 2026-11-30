"""Re-derive exported consolidation selections from a private saved snapshot.

This validates review-plan selection and export gates, not deployment or
execution. Client-supplied proposal bodies, counts and order are not trusted.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path
from .config_app import Workspace
from .review_dispositions import snapshot_binding
from .optimization_dependencies import attach_dependency_review
from .bulk_review import source_recipient_evidence, source_recipient_index

from .consolidation import PREVIEW_ACTIONS

ACTIONS = PREVIEW_ACTIONS


def validate_selection(workspace, manifest):
    """Return anonymous aggregate review-gate results only."""
    return _selection_review(workspace, manifest, reconstruct=False)[0]


def selection_with_plan(workspace,manifest):
    """Return validation plus a reconstructed plan only when export gates pass."""
    return _selection_review(workspace,manifest,reconstruct=True)

def reconstruct_selection(workspace, manifest):
    """Rebuild a private, non-executable review artifact from validated evidence."""
    report, plan = selection_with_plan(workspace, manifest)
    if not report["review_export_gates_passed"]:
        raise ValueError("Review export gates not passed; resolve selection blockers")
    return plan


def _selection_review(workspace, manifest, *, reconstruct):
    if (not isinstance(manifest, dict)
            or set(manifest) != {"schema", "kind", "snapshot", "snapshot_binding", "selections"}
            or type(manifest["schema"]) is not int or manifest["schema"] != 1
            or manifest["kind"] != "consolidation_selection"
            or not isinstance(manifest["snapshot"], str)):
        raise ValueError("Invalid or unsupported selection manifest")
    selections = manifest["selections"]
    if not isinstance(selections, list) or not selections:
        raise ValueError("Select at least one review proposal")
    if any(not isinstance(s, dict) or set(s) != {"id", "destination"} or not isinstance(s["id"], str)
           or (s["destination"] is not None and not isinstance(s["destination"], str)) for s in selections):
        raise ValueError("Invalid proposal selection")
    ids = [s["id"] for s in selections]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate proposal selection")
    name = manifest["snapshot"]
    bundle = workspace.reviewed_snapshot(name)
    binding = snapshot_binding(workspace, name, bundle)
    if binding != manifest["snapshot_binding"]:
        raise ValueError("Snapshot changed or manifest belongs to another workspace")
    by_id = {f["id"]: f for f in workspace.consolidation_snapshot(bundle)}
    if any(i not in by_id or by_id[i]["action"] not in ACTIONS or not by_id[i]["preview_selectable"] for i in ids):
        raise ValueError("Unknown, changed or blocked proposal")
    chosen = [dict(by_id[i]) for i in ids]
    attach_dependency_review(chosen, workspace.advanced_snapshot(bundle)["references"])
    indexes = {}
    known, unknown = set(), set()
    touched, promotions, recipient_touches = defaultdict(set), defaultdict(set), defaultdict(set)
    uncertain_touches=defaultdict(set)
    reuses, fallbacks = [], []
    reconstructed = {}
    from .destination_review import DestinationEvidence, destination_prerequisite_review
    destination_index = DestinationEvidence(bundle) if reconstruct else None
    missing = 0
    from .inheritance_review import ATOMIC
    for f, selection in zip(chosen, selections):
        fid, persona, module, identity = (f[k] for k in ("id", "persona", "module", "identity"))
        entry = bundle["results"][persona]
        # Atomic modules replace settings at a scope as a unit; different
        # profile names do not establish independent recipient changes.
        touch_identity = None if module in ATOMIC else identity
        if persona not in indexes:
            indexes[persona] = source_recipient_index(entry)
        recipients = source_recipient_evidence(entry, f["sources"], index=indexes[persona])
        def add_recipient(target, rows):
            target.update((persona, d["scope"]) for d in rows)
            index=recipient_touches if target is known else uncertain_touches
            for d in rows:
                index[persona,module,touch_identity,d["scope"]].add(fid)
        add_recipient(known, recipients["known"])
        add_recipient(unknown, recipients["unknown"])
        def key(sid):
            return (persona, module, touch_identity, sid)
        for source in f["sources"]:
            touched[key(source["scope"])].add(fid)
        destination = selection["destination"]
        selected_destination = None
        if f["action"] == "promote_local":
            if destination is None:
                missing += 1
            elif destination == "library":
                if any(d["destination"] == destination for d in f.get("blocked_destinations", [])):
                    raise ValueError("Library destination blocked by captured configuration evidence")
                promotions[module, identity].add(fid)
                selected_destination = {"kind": "library", "assignment_scopes": [r["scope"] for r in f["sources"]]}
            else:
                options = [p for p in f["placement_options"] if p["scope"] == destination]
                if len(options) != 1:
                    raise ValueError("Destination not observed in this proposal")
                p = options[0]
                selected_destination = p
                touched[key(destination)].add(fid)
                add_recipient(known, p["intended_devices"])
                add_recipient(known, p["additional_devices"])
                add_recipient(unknown, p["unknown_membership"])
        elif destination is not None:
            raise ValueError("Unexpected destination on non-promotion proposal")
        elif f["action"] == "reuse_library":
            reuses.append(((module, identity), fid))
            selected_destination = {"kind": "library", "assignment_scopes": [r["scope"] for r in f["sources"]],
                                    "reuse_existing": True}
        if reconstruct:
            compatibility = destination_prerequisite_review(bundle, f, selected_destination, recipients,
                                                               index=destination_index)
            reconstructed[fid] = {**f, "selected_destination": selected_destination,
                                  "recipient_evidence": recipients, "destination_prerequisites": compatibility,
                                  "safe_to_apply": False}
        for fallback in f.get("fallbacks", []):
            if fallback.get("source"):
                fallbacks.append((key(fallback["source"]["scope"]), fid))
    collision_pairs = set()
    def collision(a, b, reason):
        if a != b:
            collision_pairs.add((*sorted((a, b)), reason))
    from itertools import combinations
    for group in touched.values():
        for a, b in combinations(group, 2):
            collision(a, b, "scope_overlap")
    for group in recipient_touches.values():
        for a, b in combinations(group, 2):
            collision(a, b, "recipient_overlap")
    possible_pairs=set()
    for key, uncertain in uncertain_touches.items():
        for a in uncertain:
            for b in uncertain | recipient_touches.get(key,set()):
                if a!=b:
                    possible_pairs.add(tuple(sorted((a,b))))
    confirmed_pairs={(a,b) for a,b,_ in collision_pairs}
    possible_pairs-=confirmed_pairs
    for group in promotions.values():
        for a, b in combinations(group, 2):
            collision(a, b, "library_promotion_overlap")
    for key, fid in reuses:
        for other in promotions.get(key, ()):
            collision(fid, other, "library_reuse_overlap")
    for key, fid in fallbacks:
        for other in touched.get(key, ()):
            collision(fid, other, "fallback_overlap")
    possible_pairs-={(a,b) for a,b,_ in collision_pairs}
    outgoing = {i: set() for i in ids}
    incoming = {i: 0 for i in ids}
    for consumer in chosen:
        for ref in consumer["dependency_review"]["dependencies"]:
            if (ref.get("status") not in ("observed", "definition_observed")
                    or ref.get("target") is None or ref.get("source_view") not in ("effective", "library")
                    or ref["source_module"] != consumer["module"] or ref["source"] != consumer["identity"]):
                continue
            for prereq in chosen:
                a, b = prereq["id"], consumer["id"]
                if (a != b and prereq["module"] == ref["target_module"] and prereq["identity"] == ref["target"]
                        and (prereq["persona"] == ref["persona"] or ref["persona"] == "Library")
                        and b not in outgoing[a]):
                    outgoing[a].add(b)
                    incoming[b] += 1
    ready = sorted(i for i in ids if incoming[i] == 0)
    ordered = []
    while ready:
        fid = ready.pop(0)
        ordered.append(fid)
        for other in sorted(outgoing[fid]):
            incoming[other] -= 1
            if incoming[other] == 0:
                ready.append(other)
    if snapshot_binding(workspace, name, bundle) != binding:
        raise ValueError("Snapshot changed during validation")
    blocked = len(ids) - len(ordered)
    report = {"schema": 1, "kind": "offline_selection_validation",
            "proposal_count": len(ids), "observed_recipient_pairs": len(known),
            "uncertain_recipient_pairs": len(unknown), "missing_destinations": missing,
            "overlapping_proposal_conflicts": len(collision_pairs),
            "possible_recipient_overlap_pairs":len(possible_pairs),
            "conflicts_by_reason": {reason: sum(pair[2] == reason for pair in collision_pairs)
                                    for reason in sorted({pair[2] for pair in collision_pairs})},
            "dependency_order_blocked": blocked,
            "review_export_gates_passed": not (missing or collision_pairs or blocked),
            "complete": False, "safe_to_apply": False}
    plan = None
    if reconstruct and report["review_export_gates_passed"]:
        # The browser's recommendation bodies, order, recipient lists and
        # summary are never consulted. This is private review evidence only.
        plan = {"schema": 1, "kind": "reconstructed_consolidation_review",
                "selection_manifest": {"schema": 1, "kind": "consolidation_selection",
                                       "snapshot": name, "snapshot_binding": binding,
                                       "selections": sorted(selections, key=lambda s: s["id"])},
                "validation": report,
                "recommendations": [reconstructed[fid] for fid in ordered],
                "review_order": ordered,
                "cleanup_review_order": list(reversed(ordered)),
                "possible_recipient_overlap_pairs":[list(pair) for pair in sorted(possible_pairs)],
                "complete": False, "safe_to_apply": False}
    return report, plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--preview", required=True, type=Path)
    parser.add_argument("--reconstruct-output", type=Path,
                        help="Write a new private, independently reconstructed review artifact")
    args = parser.parse_args()
    if args.reconstruct_output is not None and (args.reconstruct_output.exists() or args.reconstruct_output.is_symlink()):
        parser.error("Output already exists; choose a new filename")
    try:
        payload = json.loads(args.preview.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Invalid preview")
        manifest = payload.get("selection_manifest")
        if manifest is None:
            raise ValueError("Preview has no snapshot-bound selection manifest; export again")
        workspace = Workspace(args.directory)
        if args.reconstruct_output is None:
            report = validate_selection(workspace, manifest)
        else:
            from .central_tool import write_private
            plan = reconstruct_selection(workspace, manifest)
            write_private(args.reconstruct_output, plan)
            report = plan["validation"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # Do not print a raw body, snapshot identifier or path in diagnostics.
        parser.error("Selection validation failed: " + (str(exc) if type(exc) is ValueError and not isinstance(exc, json.JSONDecodeError) else "invalid or unavailable local evidence"))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["review_export_gates_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
