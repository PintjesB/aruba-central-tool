"""Anonymous NAC configuration review, not client authorization evidence."""
from collections import Counter
from .nac_authorization import policy_review
from .nac_binding_review import nac_bindings

def anonymous_nac_qualification(bundle):
    # Deliberately do not inspect MAC registration rows or export tag values.
    authorization=policy_review(bundle)
    bindings=nac_bindings({**bundle,"results":bundle.get("results",{})},
                          {"tag_definitions":{},"rows":[]},authorization)
    def states(rows,allowed):
        return dict(sorted(Counter(row["status"] if row["status"] in allowed else "other" for row in rows).items()))
    stores=authorization["identity_store_dependencies"]
    joint=bindings["joint_target_visibility"]
    return {"policies":len(authorization["policies"]),
            "rules":sum(len(p["rules"]) for p in authorization["policies"]),
            "policy_order_count_confirmed":authorization["complete_policy_order_observed"],
            "identity_store_definition_states":dict(sorted(Counter(r["state"] if r["state"] in
                ("observed","not_observed","unverified") else "other" for r in stores).items())),
            "identity_store_reference_occurrences":sum(len(r["references"]) for r in stores),
            "shared_store_candidates":sum(r["authorization_policy_count"]>0 and r["authentication_profile_count"]>0 for r in stores),
            "vlan_target_states":states(bindings["vlan_targets"],{"conditional_vlan_candidate","unqualified_vlan_attribute"}),
            "role_target_states":states(bindings["role_enforcement"]["targets"],{"explicit_role_attribute","exact_role_name_candidate_not_attribute_semantics"}),
            "joint_context_states":states(joint,{"conditional_joint_candidate","multiple_target_candidates"}),
            "joint_device_observations":states((d for r in joint for d in r["devices"]),
                {"both_observed","both_count_confirmed_absent","vlan_not_observed","role_not_observed","unqualified"}),
            "client_authorization_verified":False,"safe_to_apply":False}
