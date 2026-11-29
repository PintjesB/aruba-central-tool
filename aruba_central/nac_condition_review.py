"""Structural NAC condition comparisons, not Boolean or selection semantics."""
from collections import defaultdict
from .central_tool import canonical

def condition_relationships(authorization,*,limit=1000,comparison_limit=50000):
    if not 1<=limit<=5000 or not 1<=comparison_limit<=100000:raise ValueError("Invalid comparison limit")
    groups=defaultdict(list)
    skipped=0
    for policy in authorization["policies"]:
        context=policy.get("conditions")
        if not isinstance(context,(dict,list)) or not context:
            skipped+=1
            continue
        for rule in policy["rules"]:
            conditions=rule.get("conditions")
            if not isinstance(conditions,(dict,list)) or not conditions:
                skipped+=1
                continue
            # Both policy and rule body must be literally identical; policy
            # type/store list/enable state are retained, not evaluated.
            key=canonical([policy.get("type"),policy["identity_stores"],context,conditions])
            groups[key].append({"policy_id":policy["id"],"policy_position":policy["position"],
               "policy_enabled":policy["enabled"],"rule_index":rule["captured_index"],"rule_position":rule["position"],
               "rule_enabled":rule["enabled"],"status":rule["status"],"attributes":rule["combined_candidate_attributes"]})
    pairs=[];compared=0
    def result(truncated):
        return {"pairs":pairs,"qualified_condition_occurrences":sum(map(len,groups.values())),"unqualified_occurrences":skipped,
                "comparisons":compared,"truncated":truncated,"selection_verified":False,"safe_to_apply":False}
    for key,rows in sorted(groups.items()):
        for i,a in enumerate(rows):
            for b in rows[i+1:]:
                if compared>=comparison_limit or len(pairs)>=limit:return result(True)
                compared+=1
                same=None
                if a["status"]==b["status"]=="candidate_if_rule_matches":
                    same=canonical(a["attributes"])==canonical(b["attributes"])
                pairs.append({"left":a,"right":b,"status":"identical_captured_condition_bodies",
                              "same_candidate_attributes":same,"both_explicitly_enabled":all(x["policy_enabled"] is True and x["rule_enabled"] is True for x in (a,b))})
    return result(False)
