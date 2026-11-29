"""Cross-reference NAC tag values and configured VLAN attributes with captured evidence."""
from collections import defaultdict
from .central_tool import PERSONAS


def tag_condition_observations(conditions, tags):
    """Match exact captured values only; do not interpret attribute semantics."""
    result = []
    if not isinstance(conditions, dict) or not isinstance(conditions.get("condition"), list):
        return result
    by_value = defaultdict(set)
    for identity, tag in tags.items():
        by_value[identity].add(identity)
        if isinstance(tag.get("name"), str) and tag["name"]:
            by_value[tag["name"]].add(identity)
    for group in conditions["condition"]:
        if not isinstance(group, dict) or not isinstance(group.get("condition-group"), list):
            continue
        for predicate in group["condition-group"]:
            if not isinstance(predicate, dict):
                continue
            values = [predicate.get("value")]
            if isinstance(predicate.get("values"), list):
                values += predicate["values"]
            for value in dict.fromkeys(v for v in values if isinstance(v, str) and v):
                if value in by_value:
                    result.append({"value": value, "attribute": predicate.get("attr"),
                                   "operator": predicate.get("operator"), "condition_position": group.get("position"),
                                   "predicate_position": predicate.get("position"), "tag_candidates": sorted(by_value[value]),
                                   "status": "exact_value_observation_not_tag_semantics"})
    return result


def vlan_identity(value):
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 4:
        n = int(value)
        if 1 <= n <= 4094:
            return str(n)
    return None


def vlan_coverage(bundle, identities):
    """Only switch device configuration is eligible for L2 VLAN visibility checks."""
    from .group_review import device_profile_evidence
    output = {identity: [] for identity in identities}
    for persona, entry in sorted(bundle["results"].items()):
        if persona not in PERSONAS:
            continue
        views = defaultdict(list)
        for row in entry["modules"].get("layer2-vlan", {}).get("scope_results", []):
            views[row["scope"]].append(row)
        from .fleet_cohorts import cohort_selection
        for scope in cohort_selection(entry["scopes"])["devices"]:
            sid = scope["id"]
            evidence = device_profile_evidence(bundle, persona, "layer2-vlan", sid, views[sid], identities)
            for vid, sides in evidence.items():
                observation = sides["effective"]
                state = {"individual_conflict": "individual_evidence_conflict",
                         "count_confirmed_absent": "count_confirmed_absence",
                         "unqualified": "unverified"}.get(observation["state"], observation["state"])
                raw = observation["collection_body"]
                output[vid].append({"persona": persona, "scope": sid, "device": scope.get("name") or sid,
                                    "status": state, "name": raw.get("name") if isinstance(raw, dict) else None})
    return output


def nac_bindings(bundle, registrations, authorization):
    tags = registrations["tag_definitions"]
    conditions, vlan_targets, role_attributes = [], [], []
    for policy in authorization["policies"]:
        for row in tag_condition_observations(policy["conditions"], tags):
            conditions.append({"policy_id": policy["id"], "policy": policy["name"], "rule": None, "rule_index": None, **row})
        groups = [(None, None, policy["default_attributes"], not policy["default_gaps"], policy["enabled"])]
        for index, rule in enumerate(policy["rules"]):
            for row in tag_condition_observations(rule["conditions"], tags):
                conditions.append({"policy_id": policy["id"], "policy": policy["name"], "rule": rule["position"], "rule_index": index,
                                   "captured_rule_index":rule.get("captured_index",index), **row})
            groups.append((rule["position"], index, rule["combined_candidate_attributes"] if not rule["gaps"] else rule["attributes"],
                           not rule["gaps"], rule["enabled"]))
        for position, index, attrs, qualified, enabled in groups:
            for attr in attrs:
                role_attributes.append({"policy_id":policy["id"],"policy":policy["name"],"rule":position,"rule_index":index,
                                        "policy_enabled":policy["enabled"],"rule_enabled":enabled if index is not None else None,
                                        "captured_rule_index":policy["rules"][index].get("captured_index",index) if index is not None else None,
                                        "enforcement_qualified":qualified,**attr})
                if attr["kind"] != "defined-attr" or attr["name"] != "ATTR_VLAN_ID":
                    continue
                vid = vlan_identity(attr["value"])
                vlan_targets.append({"policy_id": policy["id"], "policy": policy["name"], "rule": position, "rule_index": index,
                    "policy_enabled": policy["enabled"], "rule_enabled": enabled if index is not None else None,
                    "captured_rule_index":policy["rules"][index].get("captured_index",index) if index is not None else None,
                    "value": attr["value"], "vlan_id": vid, "source": attr["source"],
                    "status": "conditional_vlan_candidate" if qualified and vid is not None else "unqualified_vlan_attribute"})
    identities = {v["vlan_id"] for v in vlan_targets if v["vlan_id"] is not None}
    coverage = vlan_coverage(bundle, identities)
    usage = defaultdict(set)
    for row in registrations["rows"]:
        for ref in row["references"]:
            if ref["status"] == "observed_id":
                usage[ref["candidates"][0]].add(row["id"])
    tag_summary = [{"id": identity, "name": tag.get("name"),
                    "registered_id_count": len(usage[identity]),
                    "condition_observations": [row for row in conditions if identity in row["tag_candidates"]]}
                   for identity, tag in tags.items()]
    from .nac_role_review import role_enforcement_review
    role_enforcement=role_enforcement_review(bundle,role_attributes)
    return {"joint_target_visibility":joint_target_visibility(vlan_targets,coverage,role_enforcement),
            "role_enforcement":role_enforcement,"tag_summary": tag_summary, "tag_condition_observations": conditions, "vlan_targets": vlan_targets,
            "vlan_visibility": coverage, "complete": False, "safe_to_apply": False}


def context_label(row, policy_label="Policy precondition"):
    """Use captured rule occurrence, not an ambiguous position, as context."""
    index = row.get("captured_rule_index",row["rule_index"])
    if index is None:
        return policy_label
    position = row.get("rule")
    return f"Rule {position} (captured #{index+1})" if position is not None else f"Rule position unknown (captured #{index+1})"


def visibility_summary(rows):
    """All device observations are accounted for, including disputed and individual-only evidence."""
    observed = sum(r["status"] == "observed" for r in rows)
    absent = sum(r["status"] == "count_confirmed_absence" for r in rows)
    return {"observed": observed, "absent": absent, "other": len(rows) - observed - absent}


def joint_target_visibility(vlan_targets,vlan_visibility,role_review):
    """Correlate explicit VLAN and role candidates within the same occurrence.

    Exact device/function observations only. Missing role/VLAN evidence is
    unverified, not absence. A positive pair never predicts authorization.
    """
    from collections import Counter
    def context(row):
        return (row["policy_id"],row.get("captured_rule_index",row["rule_index"]))
    vlans,roles=defaultdict(list),defaultdict(list)
    for row in vlan_targets:
        if row["status"]=="conditional_vlan_candidate" and row["vlan_id"] is not None:
            vlans[context(row)].append(row)
    for row in role_review["targets"]:
        if row["status"]=="explicit_role_attribute" and row.get("enforcement_qualified") is True:
            roles[context(row)].append(row)
    result=[]
    def index(rows):
        grouped=defaultdict(list)
        for row in rows:
            grouped[row["persona"],row["scope"]].append(row["status"])
        return grouped
    for key in sorted(vlans.keys()&roles.keys(),key=lambda k:(k[0],-1 if k[1] is None else k[1])):
        # Multiple distinct values are not a single joint target.
        vids={r["vlan_id"] for r in vlans[key]}
        names={r["role_identity"] for r in roles[key]}
        if len(vids)!=1 or len(names)!=1:
            result.append({"policy_id":key[0],"captured_rule_index":key[1],"status":"multiple_target_candidates","devices":[],"counts":{}})
            continue
        vid,role=next(iter(vids)),next(iter(names))
        a=index(vlan_visibility.get(vid,[]))
        b=index(role_review["visibility"].get(role,{}).get("devices",[]))
        devices=[]
        for persona,sid in sorted(a.keys()|b.keys()):
            def state(values):
                return values[0] if len(values)==1 else "ambiguous_observations" if values else "unverified"
            v,r=state(a[persona,sid]),state(b[persona,sid])
            outcome=("both_observed" if v==r=="observed" else
                     "both_count_confirmed_absent" if v==r=="count_confirmed_absence" else
                     "vlan_not_observed" if v=="count_confirmed_absence" and r=="observed" else
                     "role_not_observed" if r=="count_confirmed_absence" and v=="observed" else "unqualified")
            devices.append({"persona":persona,"scope":sid,"vlan_state":v,"role_state":r,"status":outcome})
        result.append({"policy_id":key[0],"captured_rule_index":key[1],"status":"conditional_joint_candidate",
                       "vlan":vid,"role":role,"devices":devices,"counts":dict(Counter(r["status"] for r in devices)),
                       "safe_to_apply":False,"authorization_verified":False})
    return result
