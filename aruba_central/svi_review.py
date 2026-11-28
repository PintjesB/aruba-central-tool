"""Read-only review of Layer 3 associated VLAN definitions.

Never treat a matching L2 definition as a portable SVI, or qualify a write
based on count-confirmed visibility. Preserve actual routing bodies privately.
"""
from collections import Counter, defaultdict
from .central_tool import canonical, profile_body, svi_vlan_id, configuration_operational_vlan
from .standard_evidence import conflicting_profiles


def svi_view(view, vid, conflicts):
    if view.get("status") != "list_parsed":
        return {"status": "view_unqualified"}
    matches, malformed = [], 0
    for identity, raw in view.get("profiles", {}).items():
        try:
            actual = svi_vlan_id(raw)
        except (ValueError, TypeError, AttributeError):
            malformed += 1
            continue
        if actual == vid:
            matches.append((identity, raw))
    if len(matches) > 1:
        return {"status": "duplicate_svi_identity"}
    if matches:
        identity, raw = matches[0]
        if identity in conflicts:
            return {"status": "individual_evidence_conflict", "conflict": conflicts[identity]}
        return {"status": "svi_observed", "body": profile_body(raw), "annotations": raw.get("@")}
    # A contradictory individual record can positively identify a VLAN even
    # when its collection omitted that record.
    for evidence in conflicts.values():
        try:
            actual = svi_vlan_id(evidence["individual_body"])
        except (ValueError, TypeError, AttributeError, KeyError):
            continue
        if actual == vid:
            return {"status": "individual_evidence_conflict", "conflict": evidence}
    if malformed:
        return {"status": "svi_identity_unqualified"}
    return {"status": "svi_not_observed_count_confirmed" if view.get("count_confirmed") is True else "svi_presence_unverified"}


def protected_svi_review(bundle, persona, vid, sources):
    from .bulk_review import source_recipient_evidence
    entry = bundle["results"][persona]
    recipients = source_recipient_evidence(entry, sources)
    views = {str(row["scope"]): row for row in entry.get("modules", {}).get("vlan-interfaces", {}).get("scope_results", [])}
    observations, variants, outcomes = [], defaultdict(list), Counter()
    for device in recipients["known"]:
        sid = str(device["scope"])
        row = views.get(sid, {})
        reads = {}
        for kind in ("local", "effective"):
            view = row.get(kind + "_view", {})
            conflict = conflicting_profiles(bundle, persona, "vlan-interfaces", sid, view, side=kind)
            reads[kind] = svi_view(view, vid, conflict)
        outcomes[reads["effective"]["status"]] += 1
        if reads["effective"]["status"] == "svi_observed":
            variants[canonical(reads["effective"]["body"])].append(sid)
        monitor = configuration_operational_vlan(bundle, persona, sid, vid)
        observations.append({**device, **reads, "monitoring_status": monitor["status"],
                             "monitoring_ipv4_reported": "ipv4" in monitor.get("fields", {})})
    return {"status": "protected_svi_review_only", "known_recipients": len(recipients["known"]),
            "unknown_membership": recipients["unknown"], "devices": observations,
            "effective_outcomes": dict(outcomes), "observed_effective_body_variants": len(variants),
            "routing_behavior_verified": False, "safe_to_apply": False}
