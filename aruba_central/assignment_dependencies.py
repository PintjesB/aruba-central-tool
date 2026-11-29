"""Read-only destination reference evidence, not deployment simulation."""
from collections import defaultdict, deque
from .advanced_review import profile_reference_observations, target_reference_evidence
from .central_tool import canonical, profile_body
from .dependency_evidence import reference_semantics
from .standard_evidence import conflicting_profiles
from .vlan_membership import known_vlan_ids, target_fields


def assignment_dependency_review(bundle, persona, module, identity, recipients, *, max_depth=8, max_rows_per_device=1000):
    if not 1 <= max_depth <= 32 or not 1 <= max_rows_per_device <= 10000:
        raise ValueError("Invalid dependency traversal limits")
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
    truncated_devices = []
    for recipient in recipients:
        sid = recipient["device"]
        vlan_view = view("layer2-vlan", sid)
        vlans = vlan_view.get("profiles", {}) if vlan_view.get("status") == "list_parsed" else {}
        root = (module, identity)
        queue = deque([(root, source, (root,), "proposed_library")])
        expanded = {root}
        device_rows = 0
        truncated = False
        while queue:
            (source_module, source_identity), source_profile, chain, source_context = queue.popleft()
            seen = set()
            for target_module, target, path in profile_reference_observations(
                    source_module, source_identity, profile_body(source_profile), vlans, known_ids=ids):
                key = (target_module, target, tuple(path))
                if key in seen:
                    continue
                seen.add(key)
                if device_rows >= max_rows_per_device:
                    truncated = True
                    queue.clear()
                    break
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
                record = {"device": sid, "name": recipient["name"], "source_module": source_module,
                          "source": source_identity, "target_module": target_module, **target_fields(target_view, target),
                          "path": list(path), "status": status, "target_evidence": reason,
                          "library_comparison": comparison, "depth": len(chain),
                          "source_context": source_context, "chain": [list(node) for node in chain]}
                record["semantics"] = reference_semantics(record)
                node = (target_module, target)
                # Follow only literal, observed, non-conflicting effective
                # profile bodies. Do not replace an absent recipient target
                # with its Library definition, or traverse a numeric set.
                if status != "observed" or not isinstance(target_profile, dict):
                    traversal = "unqualified_target"
                elif record["semantics"] != "direct_or_unclassified":
                    traversal = "set_member"
                elif node in chain:
                    traversal = "returns_to_chain"
                elif node in expanded:
                    traversal = "already_expanded"
                elif len(chain) >= max_depth:
                    traversal = "depth_limit"
                    truncated = True
                else:
                    traversal = "followed_effective"
                    expanded.add(node)
                    queue.append((node, target_profile, (*chain, node), "captured_effective"))
                record["traversal"] = traversal
                rows.append(record)
                device_rows += 1
        if truncated:
            truncated_devices.append(sid)
    return {"rows": rows, "source_conflict": bool(library_conflict),
            "truncated_devices": truncated_devices, "max_depth": max_depth,
            "max_rows_per_device": max_rows_per_device,
            "complete": False, "safe_to_apply": False}
