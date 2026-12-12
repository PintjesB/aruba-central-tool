"""Read-only authorization policy and enforcement review.

HPE requires default query parameters for authz-policies and identity-stores.
https://developer.arubanetworks.com/new-central-config/reference/readauthzpolicies
https://developer.arubanetworks.com/new-central-config/reference/readidentitystores
https://developer.arubanetworks.com/new-central-config/reference/replaceauthzpoliciespolicybyid
"""
from collections import defaultdict
from .central_tool import canonical, profile_body
from .standard_evidence import collection_count_qualified


NAC_TENANT_MODULES = {"authz-policies": "policy-id", "identity-stores": "id", "static-tag": "tag-id"}
NAC_KEYED_PROFILE_MODULES = {**NAC_TENANT_MODULES, "auth-profiles": "auth-profile-id"}


def capture_nac_configuration(client, progress=None, *, checkpoint=None):
    from .central_tool import APIError, read_module_view, audit_progress
    results = {}
    for i, (module, identity) in enumerate(NAC_TENANT_MODULES.items(), 1):
        audit_progress(progress, "NAC configuration", i-1, len(NAC_TENANT_MODULES), module)
        try:
            read = lambda: read_module_view(client, module, identity, {})
            results[module] = checkpoint.observe("nac_configuration", [module, identity], read, lambda v: v.get("status") == "list_parsed" and v.get("count_confirmed") is True) if checkpoint else read()
        except APIError as exc:
            if exc.status in (401, 429):
                raise
            results[module] = {"status": "request_rejected", "http_error": exc.status, "profiles": {}}
        except (OSError, RuntimeError, ValueError):
            results[module] = {"status": "read_failed", "profiles": {}}
        audit_progress(progress, "NAC configuration", i, len(NAC_TENANT_MODULES), module)
    return results


def nac_collection(bundle, module):
    from .central_tool import module_view
    views = bundle.get("nac_configuration", {})
    if module in views:
        current = views[module]
        if module != "static-tag" or current.get("status") == "list_parsed":
            return current
        raw = bundle.get("unadapted_profiles", {}).get(module, {}).get("library", {})
        fallback = module_view(raw.get("raw"), NAC_TENANT_MODULES[module]) if raw.get("status") == "response_received" else {}
        if fallback.get("status") == "list_parsed":
            return {**fallback, "qualification": "raw_library_fallback", "tenant_read_status": current.get("status")}
        return current
    if module == "auth-profiles":
        return bundle.get("library", {}).get("modules", {}).get(module, {})
    # Older captures have only generic raw Library evidence.
    raw = bundle.get("unadapted_profiles", {}).get(module, {}).get("library", {})
    if raw.get("status") == "response_received" and module in NAC_TENANT_MODULES:
        return module_view(raw.get("raw"), NAC_TENANT_MODULES[module])
    return {"status": raw.get("status", "not_collected"), "profiles": {}}


def explicit_state(value):
    if type(value) is bool:
        return value
    if value in ("true", "false"):
        return value == "true"
    return None


def enforcement_attributes(profiles):
    """Extract explicit RADIUS attributes; retain unsupported/ambiguous evidence."""
    attributes, gaps, repeated = {}, [], set()
    if not isinstance(profiles, list):
        return attributes, ["Enforcement profile not returned as a list"]
    for i, profile in enumerate(profiles):
        if not isinstance(profile, dict) or "radius-profile" not in profile:
            gaps.append(f"Profile {i+1}: unsupported enforcement structure")
            continue
        # Retain valid RADIUS observations in captured response wrappers.
        # profile-name is observed string metadata in the actual Central response.
        # Unknown sibling fields still block full enforcement qualification.
        extras=set(profile)-{"radius-profile","profile-id","profile-name","type"}
        if extras:
            gaps.append(f"Profile {i+1}: unsupported enforcement wrapper fields")
        if any(k in profile and (not isinstance(profile[k],str) or not profile[k])
               for k in ("profile-id","profile-name","type")):
            gaps.append(f"Profile {i+1}: invalid enforcement wrapper metadata")
        radius = profile["radius-profile"]
        if not isinstance(radius, dict) or set(radius) - {"defined-attr", "custom-attr"}:
            gaps.append(f"Profile {i+1}: unsupported RADIUS structure")
            continue
        for kind, field in (("defined-attr", "attr-name"), ("custom-attr", "custom-attr-name")):
            values = radius.get(kind, [])
            if not isinstance(values, list):
                gaps.append(f"Profile {i+1}: invalid {kind} list")
                continue
            for item in values:
                if (not isinstance(item, dict) or set(item) != {field, "value"}
                        or not isinstance(item[field], str) or not item[field] or not isinstance(item["value"], str)):
                    gaps.append(f"Profile {i+1}: unqualified {kind} attribute")
                    continue
                key = (kind, item[field])
                if key in attributes or key in repeated:
                    gaps.append(f"Repeated {kind} attribute: {item[field]}")
                    attributes.pop(key,None)
                    repeated.add(key)
                else:
                    attributes[key] = item["value"]
    return attributes, gaps


def attribute_rows(defaults, overrides):
    return [{"kind": kind, "name": name, "value": value,
             "source": "rule" if (kind, name) in overrides else "default"}
            for (kind, name), value in sorted({**defaults, **overrides}.items())]


def identity_store_refs(profile, store_view):
    values = profile.get("identity-stores")
    if not isinstance(values, list):
        return {"status": "reference_list_unverified", "references": []}
    stores = store_view.get("profiles", {}) if store_view.get("status") == "list_parsed" else {}
    references = [{"identity": value, "status": "observed" if isinstance(value, str) and isinstance(stores.get(value), dict) else
                   "not_observed" if isinstance(value, str) and bool(value.strip()) and value not in stores and collection_count_qualified(store_view) else "unverified"}
                  for value in values]
    return {"status": "observed", "references": references}


def policy_review(bundle):
    policies = nac_collection(bundle, "authz-policies")
    stores = nac_collection(bundle, "identity-stores")
    auth = nac_collection(bundle, "auth-profiles")
    reports = []
    profiles = policies.get("profiles", {}) if policies.get("status") == "list_parsed" else {}
    positions = [body.get("position") for body in profiles.values()]
    order_verified = (all(type(pos) is int and 0 <= pos <= 255 for pos in positions)
                      and len(set(positions)) == len(positions))
    for identity, raw in profiles.items():
        body = profile_body(raw)
        defaults, gaps = enforcement_attributes(body.get("default-enf-profile"))
        rules = body.get("rule")
        report = {"id": identity, "name": body.get("name"), "type": body.get("policy-type"),
                  "position": body.get("position"), "enabled": explicit_state(body.get("enable")),
                  "identity_stores": identity_store_refs(body, stores), "conditions": body.get("conditions"),
                  "default_attributes": attribute_rows(defaults, {}), "default_gaps": gaps,
                  "default_returned": "default-enf-profile" in body, "rules": [],
                  "rules_observed": isinstance(rules, list), "rule_order_verified": False}
        if isinstance(rules, list):
            pos = [r.get("position") if isinstance(r, dict) else None for r in rules]
            report["rule_order_verified"] = all(type(p) is int and p >= 0 for p in pos) and len(set(pos)) == len(pos)
            occurrences = list(enumerate(rules))
            if report["rule_order_verified"]:
                occurrences.sort(key=lambda pair: pair[1]["position"])
            for occurrence, rule in occurrences:
                if not isinstance(rule, dict):
                    report["rules"].append({"position":None,"captured_index":occurrence,"enabled":None,
                        "conditions":None,"attributes":[],"combined_candidate_attributes":[],
                        "gaps":["Captured rule is not an object"],"status":"rule_schema_unqualified"})
                    continue
                overrides, issues = enforcement_attributes(rule.get("enf-profile"))
                combined = attribute_rows(defaults, overrides) if not gaps and not issues else []
                report["rules"].append({"position": rule.get("position"), "captured_index":occurrence, "enabled": explicit_state(rule.get("enable")),
                    "conditions": rule.get("conditions"), "attributes": attribute_rows({}, overrides),
                    "combined_candidate_attributes": combined, "gaps": [*gaps, *issues],
                    "rule_attribute_gaps":issues,
                    "status": "candidate_if_rule_matches" if not gaps and not issues else "enforcement_unqualified"})
        reports.append(report)
    if order_verified:
        reports.sort(key=lambda p: p["position"])
    authentication = [{"id": identity, "name": raw.get("name"), "type": raw.get("auth-type"),
                       "networks": raw.get("networks"), "identity_stores": identity_store_refs(raw, stores)}
                      for identity, raw in auth.get("profiles", {}).items()] if auth.get("status") == "list_parsed" else []
    return {"policy_capture_status": policies.get("status", "not_collected"),
            "policy_count_confirmed": collection_count_qualified(policies),
            "store_capture_status": stores.get("status", "not_collected"),
            "auth_capture_status": auth.get("status", "not_collected"),
            "policy_order_verified": order_verified and policies.get("status") == "list_parsed",
            "complete_policy_order_observed": order_verified and policies.get("status") == "list_parsed" and collection_count_qualified(policies),
            "policies": reports, "authentication": authentication,
            "identity_store_dependencies": identity_store_dependencies(reports,authentication,stores), "safe_to_apply": False}


def identity_store_dependencies(policies,authentication,store_view):
    """Exact shared-store references, without guessing auth/authorization pairing."""
    from collections import defaultdict
    consumers=defaultdict(list)
    for kind,rows in (("authorization_policy",policies),("authentication_profile",authentication)):
        for row in rows:
            for index,ref in enumerate(row["identity_stores"]["references"]):
                identity=ref["identity"]
                if not isinstance(identity,str) or not identity.strip():
                    continue
                consumers[identity].append({"kind":kind,"identity":row["id"],"occurrence":index,
                                            "state":ref["status"]})
    profiles=store_view.get("profiles",{}) if store_view.get("status")=="list_parsed" else {}
    result=[]
    for identity in sorted(set(profiles)|set(consumers)):
        refs=consumers[identity]
        state=("observed" if isinstance(profiles.get(identity),dict) else
               "not_observed" if identity not in profiles and collection_count_qualified(store_view) else "unverified")
        result.append({"identity":identity,"state":state,"references":refs,
                       "authorization_policy_count":len({r["identity"] for r in refs if r["kind"]=="authorization_policy"}),
                       "authentication_profile_count":len({r["identity"] for r in refs if r["kind"]=="authentication_profile"}),
                       "pairing_verified":False,"safe_to_apply":False})
    return result
