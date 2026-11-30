"""Structural NAC condition comparisons, not Boolean or selection semantics."""
from collections import defaultdict
from .central_tool import canonical

def condition_relationships(authorization,*,limit=1000,comparison_limit=50000,focus=None,differences_only=False):
    if not 1<=limit<=5000 or not 1<=comparison_limit<=100000:raise ValueError("Invalid comparison limit")
    if focus is not None and (not isinstance(focus,tuple) or len(focus)!=2 or not isinstance(focus[0],str) or type(focus[1]) is not int):raise ValueError("Invalid condition focus")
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
        selected={i for i,r in enumerate(rows) if (r["policy_id"],r["rule_index"])==focus} if focus is not None else None
        if selected is not None and not selected:continue
        for i,a in enumerate(rows):
            candidates=range(i+1,len(rows)) if selected is None or i in selected else sorted(j for j in selected if j>i)
            for j in candidates:
                b=rows[j]
                if compared>=comparison_limit or len(pairs)>=limit:return result(True)
                compared+=1
                same=None
                if a["status"]==b["status"]=="candidate_if_rule_matches":
                    same=canonical(a["attributes"])==canonical(b["attributes"])
                if differences_only and same is not False:continue
                pairs.append({"left":a,"right":b,"status":"identical_captured_condition_bodies",
                              "same_candidate_attributes":same,"both_explicitly_enabled":all(x["policy_enabled"] is True and x["rule_enabled"] is True for x in (a,b))})
    return result(False)
