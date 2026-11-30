import unittest
from aruba_central.nac_binding_review import tag_condition_observations, vlan_identity, nac_bindings


class NACBindingTests(unittest.TestCase):
    def test_condition_values_are_candidates_not_authorization(self):
        tags = {"t1": {"name": "Office"}, "t2": {"name": "Office"}}
        conditions = {"condition": [{"position": 1, "condition-group": [
            {"position": 2, "attr": "unknown.attribute", "operator": "OP_EQUALS", "value": "Office"},
            {"position": 3, "attr": "other", "values": ["t1", "missing"]}]}]}
        matches = tag_condition_observations(conditions, tags)
        self.assertEqual(matches[0]["tag_candidates"], ["t1", "t2"])
        self.assertEqual(matches[1]["tag_candidates"], ["t1"])
        self.assertEqual(matches[0]["status"], "exact_value_observation_not_tag_semantics")

    def test_vlan_visibility_distinguishes_absence_and_unknown(self):
        def view(profiles, confirmed):
            return {"status": "list_parsed", "profiles": profiles, "count_confirmed": confirmed}
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": [
            {"id": sid, "kind": "device", "name": sid} for sid in ("1", "2", "3")],
            "modules": {"layer2-vlan": {"scope_results": [
                {"scope": "1", "effective_view": view({"20": {"vlan": 20, "name": "Office"}}, True)},
                {"scope": "2", "effective_view": view({}, True)},
                {"scope": "3", "effective_view": view({}, False)}]}}}}}
        regs = {"tag_definitions": {}, "rows": []}
        auth = {"policies": [{"id": "p", "name": "Policy", "conditions": None, "enabled": True,
            "default_attributes": [{"kind": "defined-attr", "name": "ATTR_VLAN_ID", "value": "20", "source": "default"}],
            "default_gaps": [], "rules": []}]}
        result = nac_bindings(bundle, regs, auth)
        self.assertEqual([v["status"] for v in result["vlan_visibility"]["20"]],
                         ["observed", "count_confirmed_absence", "unverified"])
        self.assertEqual(result["vlan_targets"][0]["status"], "conditional_vlan_candidate")
        self.assertFalse(result["safe_to_apply"])
        self.assertIsNone(vlan_identity("20-30"))
        self.assertIsNone(vlan_identity("4095"))


    def test_role_attribute_value_candidates_do_not_imply_authorization(self):
        from aruba_central.nac_role_review import role_enforcement_review
        role={"name":"Employee","enable":True}
        bundle={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"device"},{"id":"2","kind":"device"}],"modules":{"roles":{"scope_results":[
            {"scope":"1","effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":{"Employee":role}}},
            {"scope":"2","effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":{"employee":{"name":"employee"}}}}]}}}},
            "library":{"modules":{"roles":{"status":"list_parsed","profiles":{"Employee":role}}}}}
        attrs=[{"kind":"custom-attr","name":"Aruba-User-Role","value":"Employee"},
               {"kind":"defined-attr","name":"UNKNOWN_ENUM","value":"Employee"},
               {"kind":"custom-attr","name":"Aruba-User-Role","value":"Missing"},
               {"kind":"defined-attr","name":"ATTR_VLAN_ID","value":"Employee"}]
        r=role_enforcement_review(bundle,attrs)
        self.assertEqual([t["status"] for t in r["targets"]],["explicit_role_attribute","exact_role_name_candidate_not_attribute_semantics","explicit_role_attribute"])
        self.assertEqual(r["visibility"]["Employee"]["similar_exact_names"],["employee"])
        self.assertEqual([d["status"] for d in r["visibility"]["Employee"]["devices"]],["observed","count_confirmed_absence"])
        self.assertEqual(r["visibility"]["Employee"]["devices"][0]["library_comparison"],"exact_library_body")
        self.assertFalse(r["safe_to_apply"])
        bundle["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"1":{"roles":{"Employee":{"effective":{"status":"identity_observed","profile":{"name":"Employee","enable":False}}}}}}}}
        r=role_enforcement_review(bundle,attrs)
        self.assertEqual(r["visibility"]["Employee"]["devices"][0]["status"],"individual_evidence_conflict")


    def test_nac_vlan_conflicting_individual_evidence_and_original_occurrence(self):
        from aruba_central.nac_binding_review import vlan_coverage,context_label
        from test_configuration_history import snapshot
        data=snapshot()
        data["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"4":{"layer2-vlan":{"20":{
            "effective":{"status":"identity_observed","profile":{"vlan":20,"name":"Different"}}}}}}}}
        rows=vlan_coverage(data,{"20"})["20"]
        self.assertEqual(next(r for r in rows if r["scope"]=="4")["status"],"individual_evidence_conflict")
        self.assertEqual(next(r for r in rows if r["scope"]=="3")["status"],"observed")
        self.assertEqual(context_label({"rule":1,"rule_index":0,"captured_rule_index":2}),"Rule 1 (captured #3)")


    def test_nac_visibility_keeps_individual_only_and_duplicate_collection_states(self):
        from aruba_central.nac_binding_review import vlan_coverage
        from aruba_central.nac_role_review import role_enforcement_review
        persona="ACCESS_SWITCH"
        def partial():
            return {"status":"list_parsed","profiles":{},"count_confirmed":True,"pagination_status":"request_failed"}
        modules={m:{"scope_results":[{"scope":"1","effective_view":partial()}]} for m in ("layer2-vlan","roles")}
        bundle={"results":{persona:{"scopes":[{"id":"1","kind":"device"}],"modules":modules}},
                "keyed_profile_details":{"profiles":{persona:{"1":{
                    "layer2-vlan":{"20":{"effective":{"status":"identity_observed","profile":{"vlan":20}}}},
                    "roles":{"Employee":{"effective":{"status":"identity_observed","profile":{"name":"Employee"}}}}}}}}}
        attrs=[{"kind":"custom-attr","name":"Aruba-User-Role","value":"Employee"}]
        self.assertEqual(vlan_coverage(bundle,{"20"})["20"][0]["status"],"individual_only")
        self.assertEqual(role_enforcement_review(bundle,attrs)["visibility"]["Employee"]["devices"][0]["status"],"individual_only")
        for module in modules.values():
            module["scope_results"].append(module["scope_results"][0])
        self.assertEqual(vlan_coverage(bundle,{"20"})["20"][0]["status"],"ambiguous_collection")
        self.assertEqual(role_enforcement_review(bundle,attrs)["visibility"]["Employee"]["devices"][0]["status"],"ambiguous_collection")

    def test_partial_library_role_collection_cannot_prove_absence(self):
        from aruba_central.nac_role_review import role_enforcement_review
        view={"status":"list_parsed","profiles":{},"count_confirmed":True,"pagination_status":"request_failed"}
        bundle={"library":{"modules":{"roles":view}}}
        attrs=[{"kind":"custom-attr","name":"Aruba-User-Role","value":"Missing"}]
        self.assertEqual(role_enforcement_review(bundle,attrs)["visibility"]["Missing"]["library_status"],"unverified")

    def test_library_keyed_only_role_is_a_candidate_not_a_qualified_body(self):
        from aruba_central.nac_role_review import role_enforcement_review
        bundle = {"keyed_profile_details":{"profiles":{"Library":{"":{"roles":{"Employee":{
            "library":{"status":"identity_observed","profile":{"name":"Employee"}}}}}}}}}
        attrs = [{"kind":"defined-attr","name":"UNKNOWN_ENUM","value":"Employee"}]
        result = role_enforcement_review(bundle,attrs)
        self.assertEqual(result["targets"][0]["status"],"exact_role_name_candidate_not_attribute_semantics")
        self.assertEqual(result["visibility"]["Employee"]["library_status"],"individual_only")

    def test_visibility_summary_accounts_for_every_state(self):
        from aruba_central.nac_binding_review import visibility_summary
        rows = [{"status":s} for s in ("observed","count_confirmed_absence","unverified",
                "individual_evidence_conflict","individual_only","ambiguous_collection")]
        self.assertEqual(visibility_summary(rows),{"observed":1,"absent":1,"other":4})


    def test_joint_targets_require_same_occurrence_and_device_context(self):
        from aruba_central.nac_binding_review import joint_target_visibility
        key={"policy_id":"p","rule_index":0,"captured_rule_index":2}
        vlan={**key,"vlan_id":"20","status":"conditional_vlan_candidate"}
        role={**key,"role_identity":"Guest","status":"explicit_role_attribute","enforcement_qualified":True}
        def obs(sid,state):
            return {"persona":"ACCESS_SWITCH","scope":sid,"status":state}
        result=joint_target_visibility([vlan],{"20":[obs("1","observed"),obs("2","count_confirmed_absence")]},
            {"targets":[role],"visibility":{"Guest":{"devices":[obs("1","observed"),obs("2","observed"),obs("3","observed")]}}})
        self.assertEqual(result[0]["counts"],{"both_observed":1,"vlan_not_observed":1,"unqualified":1})
        self.assertFalse(result[0]["authorization_verified"])
        self.assertFalse(joint_target_visibility([vlan],{},{"targets":[{**role,"captured_rule_index":3}],"visibility":{}}))

    def test_defined_role_attribute_is_explicit_even_without_definition(self):
        from aruba_central.nac_role_review import role_enforcement_review
        attrs=[{"kind":"defined-attr","name":"ATTR_ARUBA_ROLE","value":"Missing"},
               {"kind":"defined-attr","name":"ATTR_VLAN_NAME","value":"Employee"},
               {"kind":"defined-attr","name":"ATTR_POLICY_ACTION","value":"Employee"},
               {"kind":"defined-attr","name":"ATTR_REAUTH_TIMER","value":"Employee"}]
        bundle={"library":{"modules":{"roles":{"status":"list_parsed","count_confirmed":True,"profiles":{"Employee":{"name":"Employee"}}}}}}
        result=role_enforcement_review(bundle,attrs)
        self.assertEqual([row["role_identity"] for row in result["targets"]],["Missing"])
        self.assertEqual(result["targets"][0]["status"],"explicit_role_attribute")
        self.assertEqual(result["visibility"]["Missing"]["library_status"],"count_confirmed_absence")
        self.assertFalse(result["safe_to_apply"])

    def test_partial_role_observation_remains_visible_and_dependency_qualified_flag_is_false(self):
        from aruba_central.nac_policy_review import role_evidence_label
        from aruba_central.nac_dependency_references import nac_dependency_references
        bundle={"results":{},"nac_configuration":{"authz-policies":{"status":"list_parsed","profiles":{"p":{
            "rule":[{"enf-profile":[{"profile-id":"p","type":"RADIUS","unknown":"private",
                "radius-profile":{"defined-attr":[{"attr-name":"ATTR_ARUBA_ROLE","value":"Guest"}]}}]}]}}}}}
        refs=nac_dependency_references(bundle)
        self.assertEqual(len(refs),1)
        self.assertEqual(refs[0]["target"],"Guest")
        self.assertEqual(refs[0]["status"],"conditional_enforcement_candidate")
        self.assertFalse(refs[0]["enforcement_qualified"])
        self.assertIn("partial enforcement",role_evidence_label({"status":"explicit_role_attribute","enforcement_qualified":False}))
        self.assertNotIn("partial enforcement",role_evidence_label({"status":"explicit_role_attribute","enforcement_qualified":True}))
