"""Snapshot-bound NAC policy and exact captured rule inspection."""
from .nac_binding_review import context_label, visibility_summary
from .workspace_ui import e, page, intro, table, tr, badge, property_table, pretty
from .workspace_views import list_items, url


def role_evidence_label(target):
    label=pretty(target["status"])
    if target.get("enforcement_qualified") is not True:
        return label+" (partial enforcement)"
    return label


def policy_context_link(root, snapshot, binding, row, default_label="Policy precondition"):
    label = context_label(row, default_label)
    if not binding:
        return e(label)
    params = {"snapshot": snapshot, "policy": row["policy_id"], "binding": binding}
    if row["rule_index"] is not None:
        params["rule"] = row.get("captured_rule_index", row["rule_index"])
    return f'<a href="{url(root, "nac", **params)}">{e(label)}</a>'


def policy_context(authorization, bindings, identity, occurrence=None):
    policies = [p for p in authorization["policies"] if p["id"] == identity]
    if len(policies) != 1:
        raise ValueError("Unknown or ambiguous captured policy")
    policy = policies[0]
    rule = None
    if occurrence is not None:
        if not isinstance(occurrence, str) or not occurrence.isascii() or not occurrence.isdigit() or len(occurrence) > 10:
            raise ValueError("Invalid captured rule occurrence")
        index = int(occurrence)
        matches = [r for r in policy["rules"] if r["captured_index"] == index]
        if len(matches) != 1:
            raise ValueError("Unknown or ambiguous captured rule occurrence")
        rule = matches[0]

    def selected(row):
        if row["policy_id"] != identity:
            return False
        if rule is None:
            return row["rule_index"] is None
        return row["rule_index"] is not None and row.get("captured_rule_index", row["rule_index"]) == rule["captured_index"]

    return {"policy": policy, "rule": rule,
            "conditions": [r for r in bindings["tag_condition_observations"] if selected(r)],
            "vlans": [r for r in bindings["vlan_targets"] if selected(r)],
            "roles": [r for r in bindings["role_enforcement"]["targets"] if selected(r)],
            "safe_to_apply": False}


def policy_review_view(root, snapshot, binding, picker, nav, authorization, bindings, identity, occurrence=None):
    result = policy_context(authorization, bindings, identity, occurrence)
    policy, rule = result["policy"], result["rule"]
    body = intro("NAC policy evidence", "Inspect an exact captured policy or rule occurrence. This is not an authorization decision.", picker)
    body += f'<p><a href="{url(root,"nac",snapshot=snapshot)}#nac-policies">Back to NAC policies</a></p>'
    body += '<section><h2>' + e(policy["name"] or identity) + '</h2><p>Policy ID: ' + e(identity) + ' · Enabled: ' + e(str(policy["enabled"])) + '</p>'
    body += '<p>Policy collection: ' + e(pretty(authorization["policy_capture_status"])) + ' · Count-confirmed order: ' + e(str(authorization["complete_policy_order_observed"])) + '</p>'
    body += '<h3>Policy preconditions</h3>' + property_table(policy["conditions"])
    stores = policy["identity_stores"]
    body += '<h3>Policy identity stores</h3>'
    if stores["status"] == "observed":
        body += table(("Store reference","Evidence"),[tr(e(r["identity"]),badge(pretty(r["status"]))) for r in stores["references"]])
    else:
        body += '<p>Identity store list not qualified.</p>'
    shared=[row for row in authorization.get("identity_store_dependencies",[]) if
            any(r["kind"]=="authorization_policy" and r["identity"]==identity for r in row["references"])]
    if shared:
        body+='<h3>Other captured identity-store consumers</h3><p>Shared references do not prove an authentication profile selects this policy.</p>'+table(
            ("Store","Definition","Authorization policies","Authentication profiles"),[
            tr(e(r["identity"]),e(pretty(r["state"])),str(r["authorization_policy_count"]),str(r["authentication_profile_count"]))
            for r in shared],search=True)
    body += '</section><section><h2>Captured rule occurrences</h2><p>Rule positions may be missing or duplicated. Links select original captured occurrences, not inferred evaluation order.</p>'
    body += f'<p><a href="{url(root,"nac",snapshot=snapshot,policy=identity,binding=binding)}">Review policy default</a></p>'
    body += table(("Captured occurrence","Position","Enabled","Evidence","Review"),[
        tr(str(r["captured_index"]+1),e(r["position"]),e(str(r["enabled"])),badge(pretty(r["status"])),
           f'<a href="{url(root,"nac",snapshot=snapshot,policy=identity,rule=r["captured_index"],binding=binding)}">Review exact rule</a>')
        for r in policy["rules"]],search=True) + '</section>'

    def attrs(values):
        return table(("Attribute type","Name","Value","Source"),[
            tr(e(v["kind"]),e(v["name"]),e(v["value"]),e(v["source"])) for v in values])

    body += '<section id="nac-policy-context">'
    if rule is None:
        body += '<h2>Policy default context</h2>' + attrs(policy["default_attributes"]) + list_items(policy["default_gaps"])
    else:
        body += '<h2>Rule context: captured #' + str(rule["captured_index"]+1) + '</h2><p>Position: ' + e(rule["position"]) + ' · Enabled: ' + e(str(rule["enabled"])) + '</p>'
        body += '<h3>Rule conditions</h3>' + property_table(rule["conditions"])
        body += '<h3>Explicit rule attributes</h3>' + attrs(rule["attributes"])
        if rule["gaps"]:
            body += '<p class="note">Combined enforcement unqualified. Explicit attributes above are partial observations.</p>' + list_items(rule["gaps"])
        else:
            body += '<h3>Conditional default and rule attributes</h3>' + attrs(rule["combined_candidate_attributes"])
    if rule is not None:
        from .nac_condition_review import condition_relationships
        comparisons=condition_relationships(authorization,focus=(identity,rule["captured_index"]))
        pairs=[row for row in comparisons["pairs"] if any(r["policy_id"]==identity and r["rule_index"]==rule["captured_index"] for r in (row["left"],row["right"]))]
        if pairs or comparisons["truncated"]:
            body+='<h3>Identical captured condition candidates</h3><p>Literal policy preconditions, store reference context and rule condition bodies match. This does not establish Boolean equivalence, selection order or actual authorization.</p>'+table(
                ("Other policy / rule","Both explicitly enabled","Candidate attributes","Review"),[
                tr(e(other["policy_id"]+" / "+str(other["rule_index"]+1)),
                   e(str(row["both_explicitly_enabled"])),e("Unqualified" if row["same_candidate_attributes"] is None else "Identical" if row["same_candidate_attributes"] else "Different"),
                   f'<a href="{url(root,"nac",snapshot=snapshot,policy=other["policy_id"],rule=other["rule_index"],binding=binding)}">Inspect occurrence</a>')
                for row in pairs for other in (row["right"] if row["left"]["policy_id"]==identity and row["left"]["rule_index"]==rule["captured_index"] else row["left"],)],search=True)
            if comparisons["truncated"]:body+='<p class="note">Condition comparison limit reached.</p>'
    from .nac_condition_review import criterion_evidence
    criteria = criterion_evidence(rule["conditions"] if rule is not None else policy["conditions"])
    body += '<h3>Captured criterion occurrences</h3><p>All observed criteria, not only values matching static tags. Group connectors, missing defaults, operator semantics and actual selection remain unqualified.</p>'
    body += '<p>Condition structure: ' + e(pretty(criteria["status"])) + '</p>'
    if criteria.get("outer_fields"):
        body += '<p>Additional condition fields: ' + e(", ".join(criteria["outer_fields"])) + '</p>'
    body += table(("Group / occurrence","Attribute","Operator","Literal values","Evidence","Additional fields"),[
        tr(e(str(r["group_index"]+1)+" / "+(str(r["predicate_index"]+1) if r["predicate_index"] is not None else "Unavailable")),
           e(r.get("attribute")),e(r.get("operator")),property_table(r.get("literal_values",{})),
           e(pretty(r["status"])),e(", ".join(r.get("group_fields",[])+r.get("additional_fields",[]))))
        for r in criteria["rows"]],search=True)
    if criteria["truncated"]:
        body += '<p class="note">Criterion occurrence limit reached; remaining criteria not displayed.</p>'
    body += '<h3>Tag condition value observations</h3><p>Exact value matches do not establish tag semantics or rule selection.</p>'
    body += table(("Attribute","Operator","Value","Tag candidates"),[
        tr(e(r["attribute"]),e(r["operator"]),e(r["value"]),", ".join(
            f'<a href="{url(root,"nac",snapshot=snapshot,tag=t)}">{e(t)}</a>' for t in r["tag_candidates"]))
        for r in result["conditions"]],search=True)
    body += '<h3>Configured VLAN and role candidates in this context</h3><p>Device counts describe captured visibility only. They do not identify affected clients or predict authorization.</p>'
    rows = []
    for target in result["vlans"]:
        counts = visibility_summary(bindings["vlan_visibility"].get(target["vlan_id"], []))
        rows.append(tr("VLAN",e(target["value"]),badge(pretty(target["status"])),
                       str(counts["observed"]),str(counts["absent"]),str(counts["other"])))
    for target in result["roles"]:
        evidence = bindings["role_enforcement"]["visibility"][target["role_identity"]]
        counts = visibility_summary(evidence["devices"])
        rows.append(tr("Role",e(target["role_identity"]),badge(role_evidence_label(target)),
                       str(counts["observed"]),str(counts["absent"]),str(counts["other"])))
    body += table(("Target","Configured value","Evidence","Observed","Count-confirmed absent","Other evidence"),rows,search=True)
    joint=[r for r in bindings.get("joint_target_visibility",[]) if r["policy_id"]==identity and
           r["captured_rule_index"]==(rule["captured_index"] if rule is not None else None)]
    if joint:
        body+='<h3>Joint VLAN and role visibility</h3><p>Both targets are compared in the same captured device context. This is not a client authorization or deployment decision.</p>'
        for row in joint:
            if row["status"]!="conditional_joint_candidate":
                body+='<p>Multiple configured target candidates require review.</p>'
                continue
            body+=table(("Outcome","Device/function observations"),[tr(e(pretty(k)),str(n)) for k,n in sorted(row["counts"].items())])
            body+='<details><summary>Inspect device evidence</summary>'+table(("Function / scope","VLAN evidence","Role evidence","Joint state"),[
                tr(e(r["persona"]+" / "+r["scope"]),e(pretty(r["vlan_state"])),e(pretty(r["role_state"])),e(pretty(r["status"])))
                for r in row["devices"]],search=True)+'</details>'
    return page("NAC identities", body + '</section>', nav, context_title="NAC policy evidence")
