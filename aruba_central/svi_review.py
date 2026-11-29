"""Read-only review of Layer 3 associated VLAN definitions.

Never treat a matching L2 definition as a portable SVI, or qualify a write
based on count-confirmed visibility. Preserve actual routing bodies privately.
"""
from collections import Counter, defaultdict
from .central_tool import canonical, profile_body, svi_vlan_id, configuration_operational_vlan
from .standard_evidence import conflicting_profiles


def positive_svi_index(bundle, persona):
    """Index explicit positive SVI identities even if the L2 flag is absent.

    A contradiction is still evidence requiring protection. Do not infer
    absence from this positive-only index or use another function's bodies.
    """
    entry = bundle["results"][persona]
    scopes = {str(s["id"]) for s in entry["scopes"]}
    index = defaultdict(set)
    def add(sid, raw, evidence):
        if sid not in scopes or not isinstance(raw, dict):
            return
        try:
            vid = svi_vlan_id(raw)
        except (ValueError, TypeError, AttributeError):
            return
        index[sid, vid].add(evidence)
    for row in entry.get("modules", {}).get("vlan-interfaces", {}).get("scope_results", []):
        for side in ("local", "effective"):
            view = row.get(side + "_view", {})
            if view.get("status") == "list_parsed":
                for raw in view.get("profiles", {}).values():
                    add(str(row["scope"]), raw, side + "_collection")
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {})
    for sid, modules in direct.items():
        for sides in modules.get("vlan-interfaces", {}).values():
            for side in ("local", "effective"):
                read = sides.get(side, {})
                if read.get("status") == "identity_observed":
                    add(str(sid), read.get("profile"), side + "_individual")
    return index


def source_svi_observations(entry, vid, sources, index, *, recipient_index=None):
    from .bulk_review import source_recipient_evidence
    recipients = source_recipient_evidence(entry, sources, index=recipient_index)
    names = {str(s["id"]): s.get("name") or str(s["id"]) for s in entry["scopes"]}
    # Source scopes themselves can contain explicit SVI bodies. Include
    # their known recipients, but do not assert membership of unknowns.
    scopes = {str(s["scope"]) for s in sources} | {str(d["scope"]) for d in recipients["known"]}
    return [{"scope": sid, "name": names.get(sid, sid), "evidence": sorted(index[sid, vid])}
            for sid in sorted(scopes) if (sid, vid) in index]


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
    counted = view.get("count_confirmed") is True and view.get("pagination_status") in (None, "complete", "pagination_exhausted")
    return {"status": "svi_not_observed_count_confirmed" if counted else "svi_presence_unverified"}


def protected_svi_review(bundle, persona, vid, sources):
    from .bulk_review import source_recipient_evidence
    entry = bundle["results"][persona]
    recipients = source_recipient_evidence(entry, sources)
    views = defaultdict(list)
    for row in entry.get("modules", {}).get("vlan-interfaces", {}).get("scope_results", []):
        views[str(row["scope"])].append(row)
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {})
    observations, variants, outcomes = [], defaultdict(list), Counter()
    for device in recipients["known"]:
        sid = str(device["scope"])
        records = views[sid]
        row = records[0] if len(records) == 1 else {}
        reads = {}
        for kind in ("local", "effective"):
            view = row.get(kind + "_view", {})
            conflict = conflicting_profiles(bundle, persona, "vlan-interfaces", sid, view, side=kind)
            reads[kind] = svi_view(view, vid, conflict)
            positives = []
            for identity, sides in direct.get(sid, {}).get("vlan-interfaces", {}).items():
                read = sides.get(kind, {})
                if read.get("status") != "identity_observed" or not isinstance(read.get("profile"), dict):
                    continue
                try:
                    matches = svi_vlan_id(read["profile"]) == vid
                except (ValueError, TypeError, AttributeError):
                    matches = False
                if matches:
                    positives.append({"identity": identity, "body": profile_body(read["profile"])})
            if positives:
                reads[kind]["individual_observations"] = positives
                if reads[kind]["status"] not in ("svi_observed", "individual_evidence_conflict", "duplicate_svi_identity"):
                    reads[kind]["status"] = "individual_svi_observed_collection_unqualified"
            if len(records) > 1:
                reads[kind]["duplicate_collection_observations"] = len(records)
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
