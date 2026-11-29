"""Build offline optimization worklists without inventing a safety or risk score."""
import hashlib
from .central_tool import canonical
from .bulk_review import source_recipient_evidence, source_recipient_index


def engineering_group_id(workflow, record):
    if workflow == "duplicates":
        identity = [record["module"], sorted(record["identities"])]
    elif workflow == "ports":
        identity = [record["persona"], sorted((p["scope"], p["port"]) for p in record["ports"])]
    else:
        raise ValueError("Unknown engineering workflow")
    return hashlib.sha256(canonical([workflow, identity]).encode()).hexdigest()[:24]


def optimization_worklist(bundle, findings, engineering):
    rows = []
    indexes = {}
    for f in findings:
        action = f["action"]
        if action not in ("remove_override", "promote_local", "reuse_library"):
            continue
        persona = f["persona"]
        entry = bundle["results"][persona]
        if persona not in indexes:
            indexes[persona] = source_recipient_index(entry)
        recipients = source_recipient_evidence(entry, f["sources"], index=indexes[persona])
        rows.append({"category": action, "module": f["module"], "persona": persona,
                     "profile": f["identity"], "instances": len(f["sources"]), "unit": "local copies",
                     "known": len(recipients["known"]), "unknown": len(recipients["unknown"]),
                     "next_step": ("Evidence blocks preview" if not f["preview_selectable"] else
                                   "Choose destination and review" if action == "promote_local" else "Inspect change preview"),
                     "route": "advisor", "params": {"finding": action, "group": f["id"]}})
    for g in engineering["library_duplicates"]:
        devices = {(d["persona"], d["scope"]) for u in g["usage"].values() for d in u["shared_devices"]}
        unknown = {(d["persona"], d["scope"]) for u in g["usage"].values() for d in u["unknown_devices"]}
        rows.append({"category": "duplicates", "module": g["module"], "persona": "Library",
                     "profile": ", ".join(g["identities"]), "instances": len(g["identities"]), "unit": "Library names",
                     "known": len(devices), "unknown": len(unknown),
                     "next_step": "Choose retained name and review references",
                     "route": "advanced", "params": {"workflow": "duplicates", "group": engineering_group_id("duplicates", g)}})
    for g in engineering["port_groups"]:
        devices = {p["scope"] for p in g["ports"]}
        rows.append({"category": "ports", "module": "ethernet-interfaces", "persona": g["persona"],
                     "profile": "Repeated switchport settings", "instances": len(g["ports"]), "unit": "ports",
                     "known": len(devices), "unknown": None,
                     "next_step": "Review saved settings and profile mapping",
                     "route": "advanced", "params": {"workflow": "ports", "group": engineering_group_id("ports", g)}})
    return sorted(rows, key=lambda r: (r["category"], -r["instances"], -r["known"], r["persona"], r["module"], r["profile"]))


def reduction_scenario(row):
    """Conditional definition-count scenario, never a forecast of safe deletes.

    Keep this separate from the stable review disposition row identity.
    """
    count = row["instances"]
    action = row["category"]
    if action in ("remove_override", "promote_local", "reuse_library") and row["next_step"] == "Evidence blocks preview":
        return {"count": None, "unit": "definitions", "reason": "Preview blocked by evidence; no reduction estimated."}
    if action == "remove_override":
        return {"count": count, "unit": "definitions", "reason": "If all listed local copies can be removed and the inherited definitions remain unchanged."}
    if action == "reuse_library":
        return {"count": count, "unit": "definitions", "reason": "If the existing Library definition can replace every listed local copy; excludes assignment objects."}
    if action == "promote_local":
        return {"count": max(0, count - 1), "unit": "definitions", "reason": "If one new shared definition replaces all listed local copies; excludes assignment objects."}
    if action == "duplicates":
        return {"count": max(0, count - 1), "unit": "Library names", "reason": "If one name is retained and all other names can be retired after migrating references and assignments."}
    if action == "ports":
        return {"count": None, "unit": "definitions", "reason": "Port identities remain; shared field reduction depends on saved settings and the chosen profile."}
    raise ValueError("Unknown optimization category")


BLOCKER_GUIDANCE = {
    "protected_routing": "Review the protected SVI and routing context",
    "contradictory_reads": "Resolve conflicting collection and individual reads",
    "destination_conflict": "Inspect conflicting destination definitions",
    "different_fallback": "Retain local settings or review intentional differences",
    "unqualified_fallback": "Establish the actual nearest inherited definition",
    "other_evidence": "Inspect the proposal's exact evidence requirements",
}


def preview_blocker_reasons(finding):
    """Explain why a preview is blocked, not every future execution gate.

    Multiple reasons may apply; never turn an incomplete proposal into an
    eligible one. Keep this presentation separate from persisted finding keys.
    """
    if finding.get("preview_selectable") is not False:
        return []
    reasons = []
    if finding.get("protected_svi_review"):
        reasons.append("protected_routing")
    if finding.get("individual_conflicts"):
        reasons.append("contradictory_reads")
    if finding.get("blocked_destinations"):
        reasons.append("destination_conflict")
    if finding.get("action") == "remove_override":
        statuses = [f.get("status") for f in finding.get("fallbacks",[])]
        if "different_fallback" in statuses:
            reasons.append("different_fallback")
        if not statuses or any(s not in ("matching_fallback","different_fallback") for s in statuses):
            reasons.append("unqualified_fallback")
    return reasons or ["other_evidence"]


def promotion_destination_guidance(finding):
    """Explain excluded promotion destinations without changing review eligibility."""
    if finding.get("action") != "promote_local" or not finding.get("blocked_destinations"):
        return None
    blocked = finding["blocked_destinations"]
    library_blocked = any(row.get("destination") == "library" for row in blocked)
    return {"blocked_scopes": len({row["destination"] for row in blocked
                                  if row.get("destination") not in (None, "library")}),
            "library_blocked": library_blocked,
            "remaining_scope_options": len(finding.get("placement_options", [])),
            "contradictory_reads": any(row.get("individual_conflicts") for row in blocked),
            "different_definitions": any(row.get("existing_definition_conflicts") for row in blocked),
            "ambiguous_collections": any(row.get("ambiguous_collection") for row in blocked)}
