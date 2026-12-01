import unittest
from unittest.mock import patch
from aruba_central.nac_authorization import capture_nac_configuration, enforcement_attributes, policy_review


def captured(profiles, confirmed=True):
    return {"status": "list_parsed", "profiles": profiles, "count_confirmed": confirmed}


def radius(*pairs):
    return [{"radius-profile": {"defined-attr": [{"attr-name": name, "value": value} for name, value in pairs]}}]


class NACAuthorizationTests(unittest.TestCase):
    def test_default_queries_for_tenant_resources(self):
        with patch("aruba_central.central_tool.read_module_view", return_value=captured({})) as reader:
            result = capture_nac_configuration(object())
        self.assertEqual(set(result), {"static-tag", "authz-policies", "identity-stores"})
        self.assertTrue(all(call.args[-1] == {} for call in reader.call_args_list))

    def test_conditional_union_and_store_evidence(self):
        bundle = {"nac_configuration": {
            "identity-stores": captured({"store-a": {"id": "store-a"}}),
            "authz-policies": captured({"p": {"policy-id": "p", "name": "Devices",
                "policy-type": "DEVICE", "position": 5, "enable": True, "identity-stores": ["store-a", "missing"],
                "default-enf-profile": radius(("ATTR_VLAN_ID", "20"), ("ATTR_SSID", "Office")),
                "rule": [{"position": 3, "enable": True, "conditions": {"condition": []},
                          "enf-profile": radius(("ATTR_VLAN_ID", "30"))},
                         {"position": 1, "enable": False, "enf-profile": []}]}})},
            "library": {"modules": {"auth-profiles": captured({"auth": {
                "auth-profile-id": "auth", "name": "MAB", "auth-type": "MAB",
                "identity-stores": ["store-a"], "networks": ["Office"]}})}}}
        result = policy_review(bundle)
        p = result["policies"][0]
        self.assertTrue(result["policy_order_verified"])
        self.assertTrue(p["rule_order_verified"])
        self.assertEqual([r["position"] for r in p["rules"]], [1, 3])
        values = {v["name"]: (v["value"], v["source"]) for v in p["rules"][1]["combined_candidate_attributes"]}
        self.assertEqual(values, {"ATTR_VLAN_ID": ("30", "rule"), "ATTR_SSID": ("Office", "default")})
        self.assertEqual([r["status"] for r in p["identity_stores"]["references"]], ["observed", "not_observed"])
        self.assertEqual(result["authentication"][0]["identity_stores"]["references"][0]["status"], "observed")
        self.assertFalse(result["safe_to_apply"])

    def test_unknown_and_repeated_attributes_do_not_qualify_union(self):
        attrs, gaps = enforcement_attributes(radius(("ATTR_VLAN_ID", "20"), ("ATTR_VLAN_ID", "30")))
        self.assertTrue(gaps)
        bundle = {"nac_configuration": {"authz-policies": captured({"p": {
            "position": 1, "default-enf-profile": radius(("ATTR_VLAN_ID", "20")),
            "rule": [{"position": 1, "enf-profile": [{"unknown-profile": {}}]}]}})}}
        row = policy_review(bundle)["policies"][0]["rules"][0]
        self.assertEqual(row["status"], "enforcement_unqualified")
        self.assertFalse(row["combined_candidate_attributes"])


    def test_rule_occurrences_remain_exact_after_sorting_and_malformed_rows_are_retained(self):
        def bundle(rules,confirmed):
            return {"nac_configuration":{"authz-policies":captured({"p":{"position":1,
                "default-enf-profile":[],"rule":rules}},confirmed)}}
        result=policy_review(bundle([{"position":3,"enf-profile":[]},{"position":1,"enf-profile":[]}],False))
        self.assertTrue(result["policy_order_verified"])
        self.assertFalse(result["complete_policy_order_observed"])
        self.assertEqual([r["captured_index"] for r in result["policies"][0]["rules"]],[1,0])
        result=policy_review(bundle([{"position":3,"enf-profile":[]},None,{"position":3,"enf-profile":[]}],True))
        p=result["policies"][0]
        self.assertFalse(p["rule_order_verified"])
        self.assertEqual([r["captured_index"] for r in p["rules"]],[0,1,2])
        self.assertEqual(p["rules"][1]["status"],"rule_schema_unqualified")
        self.assertEqual(p["rules"][1]["combined_candidate_attributes"],[])
        self.assertTrue(result["complete_policy_order_observed"])


    def test_partial_identity_store_and_policy_collections_cannot_prove_absence_or_complete_order(self):
        from aruba_central.nac_authorization import identity_store_refs
        stores={**captured({"store-a":{"id":"store-a"}}),"pagination_status":"request_failed"}
        refs=identity_store_refs({"identity-stores":["store-a","missing",""]},stores)["references"]
        self.assertEqual([r["status"] for r in refs],["observed","unverified","unverified"])
        policies={**captured({"p":{"position":1,"default-enf-profile":[]}}),"pagination_status":"request_failed"}
        report=policy_review({"nac_configuration":{"authz-policies":policies}})
        self.assertTrue(report["policy_order_verified"])
        self.assertFalse(report["policy_count_confirmed"])
        self.assertFalse(report["complete_policy_order_observed"])


    def test_identity_store_dependencies_keep_occurrences_and_no_pairing_claim(self):
        from aruba_central.nac_authorization import identity_store_dependencies,identity_store_refs
        stores=captured({"store":{"id":"store"},"unused":{"id":"unused"}})
        policy={"id":"p","identity_stores":identity_store_refs({"identity-stores":["store","store","missing"]},stores)}
        auth={"id":"a","identity_stores":identity_store_refs({"identity-stores":["store"]},stores)}
        rows={r["identity"]:r for r in identity_store_dependencies([policy],[auth],stores)}
        self.assertEqual(rows["store"]["authorization_policy_count"],1)
        self.assertEqual(rows["store"]["authentication_profile_count"],1)
        self.assertEqual(len(rows["store"]["references"]),3)
        self.assertEqual(rows["missing"]["state"],"not_observed")
        self.assertEqual(rows["unused"]["references"],[])
        self.assertFalse(rows["store"]["pairing_verified"])

    def test_captured_wrapper_retains_observed_radius_attributes_without_claiming_complete(self):
        profile={"profile-id":"p","type":"RADIUS","unqualified-field":"private",
                 "radius-profile":{"defined-attr":[{"attr-name":"ATTR_VLAN_ID","value":"20"},
                                                  {"attr-name":"ATTR_ARUBA_ROLE","value":"Guest"}]}}
        attrs,gaps=enforcement_attributes([profile])
        self.assertEqual(len(attrs),2)
        self.assertTrue(gaps)
        del profile["unqualified-field"]
        self.assertEqual(enforcement_attributes([profile])[1],[])
        bundle={"nac_configuration":{"authz-policies":captured({"p":{"position":1,"rule":[{"enf-profile":[profile]}]}})}}
        policy=policy_review(bundle)["policies"][0]
        self.assertFalse(policy["default_returned"])
        self.assertEqual(len(policy["rules"][0]["attributes"]),2)
        self.assertEqual(policy["rules"][0]["combined_candidate_attributes"],[])
        self.assertTrue(policy["rules"][0]["gaps"])

    def test_repeated_attribute_never_leaves_arbitrary_first_value(self):
        attrs,gaps=enforcement_attributes(radius(("ATTR_VLAN_ID","20"),("ATTR_VLAN_ID","30"),("ATTR_VLAN_ID","40")))
        self.assertFalse(attrs)
        self.assertTrue(gaps)


    def test_profile_name_is_validated_capture_metadata_not_enforcement(self):
        profile={"profile-id":"p","profile-name":"Observed profile","type":"RADIUS",
                 "radius-profile":{"defined-attr":[{"attr-name":"ATTR_ARUBA_ROLE","value":"Guest"}]}}
        attrs,gaps=enforcement_attributes([profile])
        self.assertEqual(attrs,{("defined-attr","ATTR_ARUBA_ROLE"):"Guest"})
        self.assertEqual(gaps,[])
        for name in (None, {}, "", 42):
            _,issues=enforcement_attributes([{**profile,"profile-name":name}])
            self.assertTrue(issues)
        self.assertTrue(enforcement_attributes([{**profile,"unknown-field":"value"}])[1])
