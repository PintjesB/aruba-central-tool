"""Compare literal audit observations, not compliance certification."""
from collections import Counter
from .audit_rule_collections import evaluate_collection
from .remediation_review import comparable,same_device

MATCH={"matches_rule","matches_literal_absence"}
DIFFERENCE={"does_not_match_rule","literal_field_not_present"}
QUALIFIED=MATCH|DIFFERENCE
def compare_collection(before,after,document,*,confirmed=False,row_limit=10000):
    comparable(before,after,confirmed)
    a=evaluate_collection(before,document,row_limit=row_limit)
    b=evaluate_collection(after,document,row_limit=row_limit)
    rules=[]
    for rule,old,new in zip(document["rules"],a["rules"],b["rules"]):
        left={(r["scope"],r["identity"]):r for r in old["rows"]}
        right={(r["scope"],r["identity"]):r for r in new["rows"]}
        counts=Counter();directions=Counter();rows=[]
        for key in sorted(left.keys()|right.keys()):
            x,y=left.get(key),right.get(key)
            if not x or not y:reason="unpaired_observation"
            elif not same_device(before,after,rule["persona"],key[0]):reason="device_identity_unverified"
            elif x["status"] not in QUALIFIED or y["status"] not in QUALIFIED:reason="literal_outcome_unqualified"
            else:reason=None
            state="comparison_unqualified" if reason else "same_literal_outcome" if x["status"]==y["status"] else "literal_outcome_changed"
            counts[state]+=1
            direction="unqualified" if reason else "match_to_difference" if x["status"] in MATCH and y["status"] in DIFFERENCE else "difference_to_match" if x["status"] in DIFFERENCE and y["status"] in MATCH else "same_match_class"
            directions[direction]+=1
            rows.append({"scope":key[0],"identity":key[1],"state":state,"reason":reason,"direction":direction,"before":x,"after":y})
        rules.append({"name":rule["name"],"before_state":old["state"],"after_state":new["state"],
                      "before_counts":old["counts"],"after_counts":new["counts"],"transitions":dict(counts),"directions":dict(directions),"rows":rows,
                      "before_coverage":old.get("coverage",{}),"after_coverage":new.get("coverage",{}),
                      "before_selected":old.get("selected_devices"),"after_selected":new.get("selected_devices"),
                      "before_device_evidence":old.get("device_evidence"),"after_device_evidence":new.get("device_evidence"),
                      "before_uncertain":old.get("uncertain_membership"),"after_uncertain":new.get("uncertain_membership")})
    return {"rules":rules,"complete":False,"safe_to_apply":False}
