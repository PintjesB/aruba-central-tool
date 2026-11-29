"""Compare literal audit observations, not compliance certification."""
from collections import Counter
from .audit_rule_collections import evaluate_collection
from .remediation_review import comparable,same_device

QUALIFIED={"matches_rule","matches_literal_absence","does_not_match_rule","literal_field_not_present"}
def compare_collection(before,after,document,*,confirmed=False,row_limit=10000):
    comparable(before,after,confirmed)
    a=evaluate_collection(before,document,row_limit=row_limit)
    b=evaluate_collection(after,document,row_limit=row_limit)
    rules=[]
    for rule,old,new in zip(document["rules"],a["rules"],b["rules"]):
        left={(r["scope"],r["identity"]):r for r in old["rows"]}
        right={(r["scope"],r["identity"]):r for r in new["rows"]}
        counts=Counter()
        for key in sorted(left.keys()|right.keys()):
            x,y=left.get(key),right.get(key)
            if not x or not y or not same_device(before,after,rule["persona"],key[0]) or x["status"] not in QUALIFIED or y["status"] not in QUALIFIED:
                counts["comparison_unqualified"]+=1
            elif x["status"]==y["status"]:counts["same_literal_outcome"]+=1
            else:counts["literal_outcome_changed"]+=1
        rules.append({"name":rule["name"],"before_state":old["state"],"after_state":new["state"],
                      "before_counts":old["counts"],"after_counts":new["counts"],"transitions":dict(counts),
                      "before_coverage":old.get("coverage",{}),"after_coverage":new.get("coverage",{}),
                      "before_uncertain":old.get("uncertain_membership"),"after_uncertain":new.get("uncertain_membership")})
    return {"rules":rules,"complete":False,"safe_to_apply":False}
