"""Review several Library profiles for one function and common destinations.

Ordering describes captured reference candidates only. It is not an executable
sequence, a dependency-complete graph, or a predicted resulting configuration.
"""
from collections import Counter, defaultdict
from .assignment_plan import assignment_plan_preview
from .consolidation import placement_index
from .inheritance_review import ATOMIC

MAX_PROFILES = 12
MAX_RECIPIENT_PAIRS = 1200


def assignment_batch_review(bundle, persona, profiles, targets):
    if persona not in bundle["results"]:
        raise ValueError("Unknown device function")
    if (not isinstance(profiles, (list, tuple)) or not 1 <= len(profiles) <= MAX_PROFILES
            or any(not isinstance(row, (list, tuple)) or len(row) != 2
                   or any(not isinstance(value, str) or not value or len(value) > 512 for value in row)
                   for row in profiles)):
        raise ValueError(f"Select one to {MAX_PROFILES} distinct Library profiles")
    selected = {tuple(row) for row in profiles}
    if len(selected) != len(profiles):
        raise ValueError("Duplicate Library profile selection")
    if (not isinstance(targets, (list, tuple)) or not 1 <= len(targets) <= 100
            or any(not isinstance(sid, str) for sid in targets) or len(set(targets)) != len(targets)):
        raise ValueError("Select one to 100 distinct destination scopes")
    entry = bundle["results"][persona]
    _, scopes, _, recipient_sets = placement_index(entry["scopes"])
    if any(sid not in scopes or scopes[sid]["kind"] not in ("global", "collection", "site", "group", "device")
           for sid in targets):
        raise ValueError("Unknown destination scope")
    known = set().union(*(recipient_sets[sid][0] for sid in targets))
    if len(known) * len(selected) > MAX_RECIPIENT_PAIRS:
        raise ValueError("Selection exceeds the batch recipient review limit; divide the review into smaller batches")
    library = (bundle.get("library") or {}).get("modules", {})
    for module, identity in selected:
        view = library.get(module, {})
        if view.get("status") != "list_parsed" or not isinstance(view.get("profiles", {}).get(identity), dict):
            raise ValueError("Select only observed structured Library profiles")
    plans = [assignment_plan_preview(bundle, persona, module, identity, sorted(targets))
             for module, identity in sorted(selected)]
    by_module = defaultdict(list)
    for module, identity in sorted(selected):
        by_module[module].append(identity)
    atomic = [{"module": module, "identities": identities}
              for module, identities in sorted(by_module.items()) if module in ATOMIC and len(identities) > 1]
    from .advanced_review import profile_reference_observations
    from .central_tool import profile_body
    from .dependency_evidence import reference_semantics
    from .standard_evidence import conflicting_profiles
    edges = {}
    def edge_for(target, consumer):
        return edges.setdefault((target, consumer), {"prerequisite": list(target), "consumer": list(consumer),
                          "devices": set(), "states": Counter(), "paths": set(), "library_paths": set(),
                          "library_source_conflict": False})
    # Direct literal definitions remain reviewable even when the destination
    # has no known recipients. Do not use a Library VLAN display-name mapping
    # as a recipient's named mapping, and do not expand VLAN set membership
    # into prerequisite relationships.
    known_ids = {identity for module, identity in selected if module == "layer2-vlan"}
    for module, identity in sorted(selected):
        consumer = (module, identity)
        collection = library[module]
        source_conflict = bool(conflicting_profiles(bundle, "Library", module, "", collection, {identity}, side="library"))
        for target_module, name, path in profile_reference_observations(
                module, identity, profile_body(collection["profiles"][identity]), {}, known_ids=known_ids):
            target = (target_module, name)
            if target not in selected or reference_semantics({"source_module": module, "target_module": target_module,
                                                             "path": path}) != "direct_or_unclassified":
                continue
            edge = edge_for(target, consumer)
            edge["library_paths"].add(tuple(path))
            edge["paths"].add(tuple(path))
            edge["library_source_conflict"] = source_conflict
    for plan in plans:
        consumer = (plan["module"], plan["identity"])
        for row in plan["dependencies"]["rows"]:
            target = (row["target_module"], row["target"])
            if (row["source_context"] != "proposed_library" or row["depth"] != 1
                    or row["semantics"] != "direct_or_unclassified" or target not in selected):
                continue
            # A proposed reference to a selected profile is still only an
            # observed reference candidate, even if its current target is missing.
            edge = edge_for(target, consumer)
            edge["devices"].add(row["device"])
            edge["states"][row["status"]] += 1
            edge["paths"].add(tuple(row["path"]))
    dependencies = defaultdict(set)
    for prerequisite, consumer in edges:
        dependencies[consumer].add(prerequisite)
    remaining = set(selected)
    layers = []
    while remaining:
        ready = sorted(node for node in remaining if not (dependencies[node] & remaining))
        if not ready:
            break
        layers.append([list(node) for node in ready])
        remaining.difference_update(ready)
    observed_edges = [{"prerequisite": edge["prerequisite"], "consumer": edge["consumer"],
                       "devices": sorted(edge["devices"]), "states": dict(sorted(edge["states"].items())),
                       "paths": [list(path) for path in sorted(edge["paths"], key=str)],
                       "library_paths": [list(path) for path in sorted(edge["library_paths"], key=str)],
                       "library_source_conflict": edge["library_source_conflict"]}
                      for _, edge in sorted(edges.items())]
    return {"persona": persona, "targets": sorted(targets), "profiles": [list(row) for row in sorted(selected)],
            "plans": plans, "known_recipient_count": len(known),
            "profile_recipient_pairs": sum(len(plan["recipients"]) for plan in plans),
            "atomic_module_collisions": atomic, "selected_reference_candidates": observed_edges,
            "review_layers": layers, "cycle_or_dependent_nodes": [list(node) for node in sorted(remaining)],
            "reference_order_complete": False, "complete": False, "safe_to_apply": False}
