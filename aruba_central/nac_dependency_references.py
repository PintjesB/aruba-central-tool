"""Expose NAC enforcement targets as conditional dependency observations.

Never attach a policy to a device, infer attribute semantics or traverse an
authorization candidate as a resolved configuration dependency.
"""
from collections import Counter
from .nac_authorization import policy_review
from .nac_binding_review import nac_bindings
from .central_tool import canonical


def candidate_visibility(module, identity, bindings):
    """Retain already collected visibility, never turn it into authorization."""
    if identity is None:
        return {"library_status": "unverified", "device_states": {}}
    if module == "roles":
        review = bindings["role_enforcement"]["visibility"].get(identity, {})
        devices = review.get("devices", [])
        library = review.get("library_status", "unverified")
    else:
        devices = bindings["vlan_visibility"].get(identity, [])
        # VLAN coverage currently qualifies device views, not Library views.
        library = "not_assessed"
    return {"library_status": library,
            "device_states": dict(sorted(Counter(r["status"] for r in devices).items()))}


def nac_dependency_references(bundle):
    policies=policy_review(bundle)
    if not policies["policies"]:
        return []
    bindings=nac_bindings(bundle,{"tag_definitions":{},"rows":[]},policies)
    result=[]
    seen=set()
    visibility_cache = {}
    policies_by_id = {p["id"]: p for p in policies["policies"]}
    for module,targets in (("layer2-vlan",bindings["vlan_targets"]),("roles",bindings["role_enforcement"]["targets"])):
        for row in targets:
            identity=row.get("vlan_id") if module=="layer2-vlan" else row["role_identity"]
            path=["default-enf-profile"] if row["rule_index"] is None else ["rule",row.get("captured_rule_index",row["rule_index"])]
            path += [row["source"],row.get("name","ATTR_VLAN_ID")]
            ref={"persona":"NAC","scope":"NAC","device":str(row["policy"] or row["policy_id"]),
                 "source_scope_kind":"tenant","source_view":"tenant","source_module":"authz-policies","source":row["policy_id"],
                 "target_module":module,"target":identity,"path":path,"status":"conditional_enforcement_candidate" if identity is not None else "unresolved",
                 "source_evidence":"nac_enforcement","attribute_status":row["status"],
                 "enforcement_qualified":row.get("enforcement_qualified") is True if module=="roles" else row["status"]=="conditional_vlan_candidate",
                 "policy_enabled":row["policy_enabled"],
                 "rule_enabled":row["rule_enabled"],"rule_position":row["rule"],"rule_index":row["rule_index"]}
            policy = policies_by_id[row["policy_id"]]
            rule = policy["rules"][row["rule_index"]] if row["rule_index"] is not None else None
            default_state = ("omitted" if not policy["default_returned"] else
                             "unqualified" if policy["default_gaps"] else "qualified")
            source_qualified = (not policy["default_gaps"] if row["source"] == "default" else
                                rule is not None and rule.get("rule_attribute_gaps") == [])
            ref["nac_source_attributes_qualified"] = source_qualified
            ref["nac_default_profile_state"] = default_state
            # The literal source can qualify independently; the existing
            # enforcement_qualified flag still requires the complete union.
            key = (module, identity)
            if key not in visibility_cache:
                visibility_cache[key] = candidate_visibility(module, identity, bindings)
            ref["nac_target_visibility"] = visibility_cache[key]
            # Paths identify review occurrences, not an executable JSON patch.
            key=canonical(ref)
            if key not in seen:
                seen.add(key)
                result.append(ref)
    return result
