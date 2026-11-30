"""Per-module adapter contract and captured identity/cardinality evidence.

Aggregate allowlisted module names and fixed evidence categories only.
Candidate parser contracts, observed shapes and qualified semantics are
different things. This register does not infer defaults or support.
"""
from collections import Counter, defaultdict
from .central_tool import CONFIG_MODULES, NETWORK_PERSONAS, keyed_profile_contracts, parse_reference_ids, VLAN_DEFAULT_HINTS
from .inheritance_review import ADDITIVE, ATOMIC, TOPOLOGY_REVIEW
from .standard_evidence import collection_count_qualified

SIDES = ("local", "effective", "library")


def identity_matches(key, body, field):
    if not isinstance(body, dict):
        return False
    value = body.get(field)
    if type(value) not in (str, int) or not str(value).strip():
        return False
    return parse_reference_ids(value) == {key} if field == "vlan" else str(value) == key


def module_contract_register(bundle, matrix=None):
    if matrix is None:
        from .coverage_diagnostics import structured_qualification_matrix
        matrix = structured_qualification_matrix(bundle)
    keyed = keyed_profile_contracts(include_raw=True)
    view_counts = defaultdict(Counter)
    observations = defaultdict(Counter)
    for row in matrix["rows"]:
        view_counts[row["module"], row["view"]].update({
            k: v for k, v in row.items()
            if k not in ("persona", "module", "scope_kind", "view")})
    def observe(module, side, view):
        if not isinstance(view, dict) or view.get("status") != "list_parsed":
            return
        profiles = view.get("profiles")
        if not isinstance(profiles, dict):
            return
        counts = observations[module, side]
        counts["parsed_collections"] += 1
        if collection_count_qualified(view):
            counts["counted_zero" if not profiles else "counted_single" if len(profiles)==1 else "counted_multiple"] += 1
        else:
            counts["cardinality_unverified"] += 1
        for key, body in profiles.items():
            counts["matching_identity" if identity_matches(key,body,CONFIG_MODULES[module][0])
                   else "identity_unqualified"] += 1
            if not isinstance(body, dict):
                continue
            ann = body.get("@")
            default = ann.get("aruba-annotation:is_default") if isinstance(ann,dict) else None
            counts["explicit_default_true" if default is True else "explicit_default_false" if default is False
                   else "default_annotation_unverified"] += 1
    for persona, entry in bundle.get("results",{}).items():
        if persona not in NETWORK_PERSONAS:
            continue
        scopes = defaultdict(list)
        for scope in entry.get("scopes",[]):
            if isinstance(scope,dict) and type(scope.get("id")) in (str,int):
                scopes[str(scope["id"])].append(scope)
        for module, data in entry.get("modules",{}).items():
            if module not in CONFIG_MODULES or module == "auth-profiles":
                continue
            captured = defaultdict(list)
            for record in data.get("scope_results",[]):
                if isinstance(record,dict) and type(record.get("scope")) in (str,int):
                    captured[str(record["scope"])].append(record)
            for sid, records in captured.items():
                if len(records)!=1 or len(scopes[sid])!=1:
                    continue
                scope = scopes[sid][0]
                if (scope.get("kind") not in {"global","collection","site","group","device"}
                        or records[0].get("scope_kind") != scope.get("kind")
                        or CONFIG_MODULES[module][2] and scope.get("kind")!="device"):
                    continue
                for side in ("local","effective"):
                    observe(module,side,records[0].get(side+"_view"))
    library = (bundle.get("library") or {}).get("modules",{})
    for module, view in library.items():
        if module in CONFIG_MODULES and not CONFIG_MODULES[module][2]:
            observe(module,"library",view)
    detail_counts = defaultdict(Counter)
    for scopes in (bundle.get("keyed_profile_details") or {}).get("profiles",{}).values():
        for modules in scopes.values():
            for module, identities in modules.items():
                if module not in CONFIG_MODULES:
                    continue
                for key, views in identities.items():
                    for side, read in views.items():
                        if side not in (*SIDES,"tenant") or not isinstance(read,dict):
                            continue
                        counts = detail_counts[module,side]
                        if read.get("status") != "identity_observed":
                            counts["unqualified_or_not_read"] += 1
                        elif not identity_matches(key,read.get("profile"),CONFIG_MODULES[module][0]):
                            counts["identity_unqualified"] += 1
                        else:
                            diffs = read.get("differences")
                            counts["not_compared" if not isinstance(diffs,list) else "different" if diffs else "identical"] += 1
    rows = []
    for module,(field,functions,device_only) in sorted(CONFIG_MODULES.items()):
        mode = ("topology_sensitive_review" if module in TOPOLOGY_REVIEW else
                "atomic_review" if module in ATOMIC else "additive_review" if module in ADDITIVE else "unqualified")
        rows.append({"module":module,"identity_field":field,
                     "candidate_functions":sorted(functions),
                     "device_only":device_only,
                     "collection_context":"tenant_default" if module=="auth-profiles" else "scoped_named_adapter",
                     "documented_keyed_identity":keyed.get(module),
                     "inheritance_review_mode":mode,
                     "documented_default_hint_count":len(VLAN_DEFAULT_HINTS) if module=="layer2-vlan" else 0,
                     "collections":{side:dict(view_counts[module,side]) for side in SIDES},
                     "observations":{side:dict(observations[module,side]) for side in SIDES},
                     "individual":{side:dict(detail_counts[module,side]) for side in (*SIDES,"tenant")},
                     "schema_verified":False,"cardinality_semantics_verified":False,
                     "defaults_verified":False,"reference_completeness_verified":False,
                     "platform_applicability_verified":False})
    return {"rows":rows,"complete":False,"safe_to_apply":False}


def module_reference_evidence(references):
    """Summarize existing graph edges by known source module and context.

    Each graph record counts once, including compact member sets.
    Conditional NAC observations are not configuration reference edges.
    Unknown status strings are never exported; no identities or paths leave
    the private graph. No reference completeness or actual usage is inferred.
    """
    from .dependency_evidence import reference_semantics, REFERENCE_SEMANTICS
    from .vlan_membership import member_count
    allowed={"observed","definition_observed","not_observed","unresolved","conflicting_observation"}
    counts=defaultdict(Counter)
    for row in references:
        if row.get("source_evidence")=="nac_enforcement":
            continue
        module=row.get("source_module")
        if module not in CONFIG_MODULES:
            continue
        side={"saved":"local","effective":"effective","library":"library"}.get(row.get("source_view"),"other")
        status=row.get("status")
        status=status if status in allowed else "other"
        semantics=reference_semantics(row)
        counts[module,side]["records"]+=1
        counts[module,side][status]+=1
        if semantics in REFERENCE_SEMANTICS:
            counts[module,side][semantics]+=1
        if row.get("target_member_ranges"):
            counts[module,side]["compact_member_records"]+=1
            counts[module,side]["compact_member_equivalents"]+=member_count(row)
    return {"rows":[{"module":module,"view":side,**dict(counter)}
                    for (module,side),counter in sorted(counts.items())],
            "complete":False,"safe_to_apply":False}
