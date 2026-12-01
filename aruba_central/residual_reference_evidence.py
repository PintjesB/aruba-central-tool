"""Read-only cross-checks for residual dependency targets in the saved capture."""
from collections import Counter, defaultdict
from .central_tool import (CONFIG_MODULES, PERSONAS, parse_reference_ids,
                           configuration_operational_vlan)
from .advanced_review import effective_views
from .consolidation import scope_memberships
from .standard_evidence import conflicting_profiles
from .dependency_evidence import reference_review


def residual_capture_evidence(bundle, references):
    """Report only fixed categories/counts; never export identities or bodies.

    A different scope's positive observation is a candidate, not an
    effective binding. Monitoring evidence is historical and not proof
    of current reachability. Preserve unqualified and conflicting evidence.
    """
    needed = defaultdict(set)
    pending = []
    for r in references:
        if reference_review(r)[1] or r.get("status") not in ("unresolved", "not_observed"):
            continue
        module = r.get("target_module")
        if module not in ("roles", "layer2-vlan"):
            continue
        target = r.get("target")
        name = (r.get("role_vlan_name_review") or {}).get("configured_name")
        if isinstance(target, str) and target:
            needed[module].add(target)
        elif module == "layer2-vlan" and isinstance(name, str) and name:
            needed["vlan_names"].add(name)
        else:
            continue
        pending.append((r, target, name))
    sites = {}
    devices = {}
    positives = defaultdict(set)
    name_matches = defaultdict(set)
    for persona, entry in bundle.get("results", {}).items():
        scopes = entry.get("scopes", [])
        counts = Counter(s["id"] for s in scopes)
        membership = scope_memberships(scopes)
        for s in scopes:
            sid = s["id"]
            if counts[sid] != 1:
                continue
            if s["kind"] == "device":
                sites[persona, str(sid)] = membership.get(sid, {}).get("site")
                devices[persona, str(sid)] = sid
            elif s["kind"] == "site":
                sites[persona, str(sid)] = sid
        for module, views in effective_views(entry).items():
            if module not in ("roles", "layer2-vlan"):
                continue
            for sid, view in views.items():
                if counts[sid] != 1 or view.get("status") != "list_parsed":
                    continue
                profiles = view.get("profiles", {})
                wanted = set(profiles) & needed[module]
                if module == "layer2-vlan":
                    wanted |= {key for key, body in profiles.items()
                               if isinstance(body, dict) and isinstance(body.get("name"), str)
                               and body["name"] in needed["vlan_names"]}
                conflicts = conflicting_profiles(bundle, persona, module, sid, view, side="effective")
                for key in wanted:
                    if key in conflicts:
                        continue
                    positives[module, key].add((persona, str(sid)))
                    if module == "layer2-vlan" and isinstance(profiles[key], dict):
                        name = profiles[key].get("name")
                        if isinstance(name, str) and name in needed["vlan_names"]:
                            name_matches[name].add((persona, str(sid), key))
    monitoring = defaultdict(set)
    for (persona, sid), actual_sid in devices.items():
        if persona not in PERSONAS:
            continue
        for vid in needed["layer2-vlan"]:
            if parse_reference_ids(vid) != {vid}:
                continue
            evidence = configuration_operational_vlan(bundle, persona, actual_sid, vid)
            if evidence.get("status") == "observed":
                monitoring[vid].add((persona, sid))
    def relation(r, locations):
        source = (r.get("persona"), str(r.get("scope")))
        if source in locations:
            return "exact_scope"
        site = sites.get(source)
        if site is not None and any(sites.get(loc) == site for loc in locations):
            return "same_site"
        if locations:
            return "other_scope"
        return "not_observed"
    counts = Counter()
    targets = defaultdict(set)
    for r, target, name in pending:
        module = r["target_module"]
        if target is not None:
            config = relation(r, positives[module, target])
            operational = relation(r, monitoring[target]) if module == "layer2-vlan" else "not_applicable"
            identity_kind = "scalar"
            token = target
        else:
            candidates = name_matches[name]
            config = relation(r, {(p, sid) for p, sid, _ in candidates})
            operational = "not_applicable"
            identity_kind = "vlan_name"
            token = name
        source = r.get("source_module")
        source = source if source in CONFIG_MODULES else "other"
        key = (source, module, identity_kind, config, operational)
        counts[key] += 1
        targets[key].add(token)
    return [{"source_module": s, "target_module": t, "identity_kind": k,
             "configuration_context": c, "monitoring_context": m, "observations": n,
             "distinct_targets": len(targets[s,t,k,c,m])}
            for (s,t,k,c,m), n in sorted(counts.items())]
