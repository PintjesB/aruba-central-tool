"""Read-only destination reference evidence, not deployment simulation."""
from collections import defaultdict
from .advanced_review import profile_reference_observations, target_reference_evidence
from .central_tool import canonical, profile_body
from .dependency_evidence import reference_semantics
from .standard_evidence import conflicting_profiles
from .vlan_membership import known_vlan_ids, target_fields


def assignment_dependency_review(bundle, persona, module, identity, recipients):
    entry = bundle["results"][persona]
    library = (bundle.get("library") or {}).get("modules", {})
    source = library[module]["profiles"][identity]
    library_conflict = conflicting_profiles(bundle, "Library", module, "", library[module],
                                           {identity}, side="library")
    selected = {row["device"] for row in recipients}
    observations = defaultdict(list)
    for target_module, data in entry["modules"].items():
        for row in data.get("scope_results", []):
            if row["scope"] in selected:
                observations[target_module, row["scope"]].append(row.get("effective_view", {}))
    # Compact large explicit sets only outside the observed VLAN identities.
    from .advanced_review import effective_views
    ids = known_vlan_ids(bundle, {persona: effective_views(entry)})
    def view(target_module, sid):
        records = observations[target_module, sid]
        return records[0] if len(records) == 1 else {}
    rows = []
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {})
    for recipient in recipients:
        sid = recipient["device"]
        vlan_view = view("layer2-vlan", sid)
        vlans = vlan_view.get("profiles", {}) if vlan_view.get("status") == "list_parsed" else {}
        # Resolve context-dependent named VLAN candidates separately for each
        # recipient, never against the source Library or another device.
        seen = set()
        for target_module, target, path in profile_reference_observations(
                module, identity, profile_body(source), vlans, known_ids=ids):
            key = (target_module, target, tuple(path))
            if key in seen:
                continue
            seen.add(key)
            target_view = view(target_module, sid)
            if target_view.get("pagination_status") not in (None, "complete", "pagination_exhausted"):
                target_view = {**target_view, "count_confirmed": False}
            status, reason = target_reference_evidence(target_view, target)
            target_profile = target_view.get("profiles", {}).get(target) if isinstance(target, str) and target_view.get("status") == "list_parsed" else None
            individual = direct.get(persona, {}).get(sid, {}).get(target_module, {}).get(target, {}).get("effective", {}) if isinstance(target, str) else {}
            target_conflict = bool(isinstance(target, str) and conflicting_profiles(
                bundle, persona, target_module, sid, target_view, {target}))
            library_view = library.get(target_module, {})
            lib_profile = library_view.get("profiles", {}).get(target) if isinstance(target, str) and library_view.get("status") == "list_parsed" else None
            lib_conflict = bool(isinstance(target, str) and conflicting_profiles(
                bundle, "Library", target_module, "", library_view, {target}, side="library"))
            if library_conflict or target_conflict or lib_conflict:
                status, reason = "evidence_conflict", "collection_individual_disagreement"
            elif individual.get("status") == "identity_observed" and isinstance(individual.get("profile"), dict) and status != "observed":
                status, reason = "individual_only", "individual_identity_observed_collection_unqualified"
            comparison = "not_compared"
            if isinstance(lib_profile, dict) and isinstance(target_profile, dict) and not (target_conflict or lib_conflict):
                comparison = "matching" if canonical(profile_body(lib_profile)) == canonical(profile_body(target_profile)) else "different"
            record = {"device": sid, "name": recipient["name"], "source_module": module,
                      "source": identity, "target_module": target_module, **target_fields(target_view, target),
                      "path": list(path), "status": status, "target_evidence": reason,
                      "library_comparison": comparison}
            record["semantics"] = reference_semantics(record)
            rows.append(record)
    return {"rows": rows, "source_conflict": bool(library_conflict),
            "complete": False, "safe_to_apply": False}
