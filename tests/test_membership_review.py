import json
import unittest
from aruba_central.membership_review import membership_review, anonymous_membership_review
from test_group_review import group_fixture


class MembershipReviewTests(unittest.TestCase):
    def fixture(self):
        bundle = group_fixture()
        groups = [s for s in bundle["results"]["ACCESS_SWITCH"]["scopes"] if s["kind"] == "group"]
        groups[0]["metadata"]["deviceCount"] = 2
        groups[1]["metadata"]["deviceCount"] = 3
        bundle["inventory"] = [{"inventory": {"scopeId": sid, "serialNumber": serial, "deviceGroupId": group}}
                               for sid, serial, group in [("3", "PRIVATE-1", 60), ("4", "PRIVATE-2", 70),
                                                          ("100", "PRIVATE-3", 60), ("5", "PRIVATE-4", 999)]]
        return bundle

    def test_counts_include_uncollected_functions_without_claiming_complete(self):
        bundle = self.fixture()
        review = membership_review(bundle)
        rows = {r["scope"]: r for r in review["rows"] if r["kind"] == "group"}
        self.assertEqual(rows["6"]["state"], "observed_count_matches")
        self.assertEqual(rows["6"]["observed"], 2)
        self.assertEqual(rows["6"]["captured_configuration_members"], 1)
        self.assertEqual(rows["7"]["state"], "observed_below_reported")
        self.assertEqual(rows["7"]["unknown_inventory_membership"], 1)
        self.assertFalse(review["complete"])
        self.assertFalse(review["safe_to_apply"])
        self.assertNotIn("PRIVATE", json.dumps(anonymous_membership_review(bundle)))

    def test_conflicting_and_duplicate_inventory_records_do_not_qualify(self):
        bundle = self.fixture()
        bundle["inventory"].append(bundle["inventory"][0])
        review = membership_review(bundle)
        self.assertEqual(review["unqualified_inventory_records"], 2)
        row = next(r for r in review["rows"] if r["scope"] == "6")
        self.assertEqual(row["observed"], 1)
        self.assertEqual(row["state"], "observed_below_reported")
        bundle["results"]["CAMPUS_AP"] = {"scopes": [
            {"id": "6", "kind": "group", "metadata": {"id": 61, "deviceCount": 2}}]}
        row = next(r for r in membership_review(bundle)["rows"] if r["scope"] == "6")
        self.assertEqual(row["state"], "scope_identity_conflict")
        self.assertIsNone(row["observed"])

    def test_missing_inventory_is_not_zero(self):
        bundle = self.fixture()
        del bundle["inventory"]
        review = membership_review(bundle)
        self.assertFalse(review["inventory_available"])
        self.assertTrue(all(row["observed"] is None for row in review["rows"]))


    def test_scope_membership_workbench_distinguishes_inventory_and_configuration(self):
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            bundle = self.fixture()
            (Path(directory)/name).write_text(json.dumps(bundle))
            w = Workspace(directory)
            self.assertIn("Review site and group members", w.scopes({"snapshot": name}))
            query = {"snapshot": name, "mode": "membership", "kind": "group", "scope": "6"}
            html = w.scopes(query)
            self.assertIn("Site and group members", html)
            self.assertIn("Configuration members", html)
            self.assertIn("Not captured", html)
            self.assertIn("Source · observed members", html)
            self.assertIn("mode=device", html)
            self.assertNotIn("PRIVATE-1", html)
            filtered = w.scopes({"snapshot": name, "mode": "membership", "kind": "group",
                                 "membership_state": "observed_below_reported"})
            self.assertIn("Observed below reported", filtered)
            with self.assertRaises(ValueError):
                w.scopes({**query, "scope": "unknown"})


    def test_hierarchy_observations_match_exact_scope_kind_and_selector(self):
        from aruba_central.membership_review import hierarchy_read_context
        bundle = {"scope_hierarchy_evidence": {"records": [
            {"scope":"7","kind":"group","scope_type":"device-groups","endpoint_version":"v1","status":"request_rejected","http_error":400},
            {"scope":"7","kind":"site","scope_type":"site","endpoint_version":"v1","status":"response_received","raw":{"private":"value"}},
            {"scope":"8","kind":"group","scope_type":"site","endpoint_version":"v1","status":"response_received"},
            {"scope":"9","kind":"group","scope_type":"device-groups","endpoint_version":"v1","status":"response_received"},
            {"scope":"9","kind":"group","scope_type":"device-groups","endpoint_version":"v1alpha1","status":"response_received"}]}}
        lookup = hierarchy_read_context(bundle)
        self.assertEqual(lookup("group","7")["state"],"request_rejected")
        self.assertEqual(lookup("group","7")["http_error"],400)
        self.assertEqual(lookup("site","7")["indices"],[1])
        self.assertEqual(lookup("collection","7")["state"],"not_collected")
        self.assertEqual(lookup("group","8")["state"],"selector_unqualified")
        self.assertEqual(lookup("group","9")["state"],"multiple_observations")
        self.assertEqual(lookup("group","9")["indices"],[3,4])
        self.assertNotIn("private",str(lookup("site","7")))


    def test_documented_function_alias_evidence_is_distinct_from_literal_match(self):
        from aruba_central.membership_review import persona_mapping_observation, DOCUMENTED_FUNCTION_PERSONAS
        from copy import deepcopy
        for label, persona in DOCUMENTED_FUNCTION_PERSONAS.items():
            raw={"deviceType":"TYPE","deviceFunction":persona}
            body={"device-type":"TYPE","supported-persona":[{"value":label}]}
            bundle={"results":{persona:{"modules":{"device-persona-mapping":{
                "scope_results":[{"scope":"3","effective_view":{"status":"list_parsed",
                "profiles":{"TYPE":body}}}]}}}}}
            with self.subTest(persona=persona):
                def state():
                    return persona_mapping_observation(bundle,persona,"3",raw)
                self.assertEqual(state(),"documented_function_alias_collection_observed")
                keyed={"status":"identity_observed","profile":deepcopy(body)}
                bundle["keyed_profile_details"]={"profiles":{persona:{"3":{
                    "device-persona-mapping":{"TYPE":{"effective":keyed}}}}}}
                self.assertEqual(state(),"documented_function_alias_keyed_body_agrees")
                keyed["profile"]["supported-persona"][0]["value"]=persona
                self.assertEqual(state(),"collection_individual_conflict")
                keyed["status"]="not_collected"
                body["supported-persona"]=[{"value":persona}]
                self.assertEqual(state(),"exact_function_collection_observed")
                body["supported-persona"].append({"value":label})
                self.assertEqual(state(),"ambiguous_supported_persona_values")
                body["supported-persona"]=[{"value":label.lower()}]
                self.assertEqual(state(),"function_not_listed_in_observed_body")
                body["supported-persona"]=[{"value":persona}]
                raw["deviceFunction"]=label
                self.assertEqual(state(),"documented_function_alias_collection_observed")
                raw["deviceType"]="OTHER"
                self.assertEqual(state(),"exact_device_type_not_observed")

    def test_inventory_identity_review_checks_scope_serial_function_and_metadata(self):
        from aruba_central.membership_review import inventory_input_qualification
        bundle = {"inventory": [{"inventory": {"scopeId": str(i), "serialNumber": "PRIVATE-" + str(i),
                   "deviceFunction": "ACCESS_SWITCH", "model": "PRIVATE-MODEL", "siteId": 2}}
                  for i in range(1, 5)],
                  "results": {"ACCESS_SWITCH": {"scopes": [
                      {"id": "1", "kind": "device", "metadata": {"serialNumber": "PRIVATE-1", "siteId": 2}},
                      {"id": "2", "kind": "device", "metadata": {"serialNumber": "PRIVATE-OTHER"}},
                      {"id": "3", "kind": "device", "metadata": {"serialNumber": "PRIVATE-3", "siteId": 3}}]}}}
        report = inventory_input_qualification(bundle)
        self.assertEqual(report["identity_states"], {"exact_inventory_scope_identity": 1,
            "serial_unqualified_or_conflicting": 1, "metadata_conflict": 1,
            "not_in_captured_configuration": 1})
        self.assertEqual(report["literal_field_observations"]["model"], 4)
        self.assertFalse(report["configuration_authority_verified"])
        self.assertNotIn("PRIVATE", json.dumps(report))


    def test_collection_parent_null_is_distinct_from_missing_without_proving_absence(self):
        site = {"id": "10", "kind": "site", "metadata": {"id": 20, "collectionId": None}}
        bundle = {"inventory": [{"inventory": {"scopeId": "1", "serialNumber": "PRIVATE-1", "siteId": 20}}],
                  "results": {"ACCESS_SWITCH": {"scopes": [site]}}}
        report = anonymous_membership_review(bundle)
        self.assertEqual(report["collection_membership_evidence"], {"parent_field_null": 1})
        self.assertEqual(report["unknown_membership_by_kind"]["collection"], 1)
        self.assertFalse(report["complete"])
        self.assertFalse(report["safe_to_apply"])
        self.assertNotIn("PRIVATE", json.dumps(report))
        del site["metadata"]["collectionId"]
        self.assertEqual(anonymous_membership_review(bundle)["collection_membership_evidence"],
                         {"parent_field_missing": 1})
        bundle["results"]["CAMPUS_AP"] = {"scopes": [
            {"id": "10", "kind": "site", "metadata": {"id": 20, "collectionId": None}}]}
        self.assertEqual(anonymous_membership_review(bundle)["collection_membership_evidence"],
                         {"site_unresolved": 1})


    def test_collection_parent_evidence_visible_in_workbench(self):
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        bundle = self.fixture()
        site = next(s for s in bundle["results"]["ACCESS_SWITCH"]["scopes"] if s["kind"] == "site")
        site.setdefault("metadata", {})["collectionId"] = None
        for record in bundle["inventory"]:
            record["inventory"]["siteId"] = site["metadata"].get("id", site["id"])
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            html = Workspace(directory).scopes({"snapshot": name, "mode": "membership"})
            self.assertIn("Site collection parent evidence", html)
            self.assertIn("Explicit null parent field", html)
            self.assertIn("not authoritative proof of absence", html)


    def test_invalid_scope_duplicate_serial_cannot_qualify_membership(self):
        bundle = self.fixture()
        bundle["inventory"].append({"inventory": {"serialNumber": "PRIVATE-1"}})
        report = membership_review(bundle)
        self.assertEqual(report["unqualified_inventory_records"], 2)
        row = next(r for r in report["rows"] if r["scope"] == "6")
        self.assertEqual(row["observed"], 1)

    def test_duplicate_shared_scope_within_persona_is_not_merged(self):
        bundle = self.fixture()
        scopes = bundle["results"]["ACCESS_SWITCH"]["scopes"]
        group = next(s for s in scopes if s["kind"] == "group")
        scopes.append(dict(group))
        report = membership_review(bundle)
        row = next(r for r in report["rows"] if r["scope"] == group["id"])
        self.assertEqual(row["state"], "scope_identity_conflict")
        self.assertIsNone(row["observed"])


    def test_exact_identity_provisioning_is_not_classic_or_new_authority(self):
        from aruba_central.membership_review import inventory_input_qualification
        values = [{"isProvisioned":"Yes"}, {"isProvisioned":"No"}, {},
                  {"isProvisioned":None}, {"isProvisioned":True},
                  {"isProvisioned":"PRIVATE-UNKNOWN"}, {"isProvisioned":"Yes"}]
        records = [{"scopeId":str(i), "serialNumber":f"EXAMPLE-{i}",
                    "deviceFunction":"ACCESS_SWITCH", **value}
                   for i,value in enumerate(values,1)]
        scopes = [{"id":row["scopeId"],"kind":"device","metadata":dict(row)} for row in records]
        scopes[-1]["metadata"]["isProvisioned"] = "No"
        bundle = {"inventory":[{"inventory":r} for r in records],
                  "results":{"ACCESS_SWITCH":{"scopes":scopes}}}
        report = inventory_input_qualification(bundle)
        self.assertEqual(report["identity_states"],{"exact_inventory_scope_identity":7})
        self.assertEqual(report["exact_identity_provisioning_observations"],{
            "new_central_provisioned_observed":1,"not_provisioned_reported":1,
            "missing":1,"null":1,"unqualified_value":2,"conflicting_observations":1})
        self.assertFalse(report["configuration_authority_verified"])
        self.assertNotIn("PRIVATE",json.dumps(report))
        scopes[0]["metadata"]["serialNumber"]="OTHER"
        report = inventory_input_qualification(bundle)
        self.assertNotIn("new_central_provisioned_observed",report["exact_identity_provisioning_observations"])


    def test_exact_device_persona_mapping_observations_preserve_body_conflicts(self):
        from aruba_central.membership_review import inventory_input_qualification
        from copy import deepcopy
        raw={"scopeId":"3","serialNumber":"PRIVATE-DEVICE","deviceType":"SWITCH",
             "deviceFunction":"ACCESS_SWITCH","model":"PRIVATE-MODEL","firmwareVersion":"10.16.1000"}
        body={"device-type":"SWITCH","supported-persona":[
            {"value":"ACCESS_SWITCH","name":"example","label":"PRIVATE-LABEL","sub-type":[]}]}
        bundle={"inventory":[{"inventory":raw}],
                "results":{"ACCESS_SWITCH":{"scopes":[{"id":"3","kind":"device","metadata":dict(raw)}],
                 "modules":{"device-persona-mapping":{"scope_results":[{"scope":"3","effective_view":{
                     "status":"list_parsed","profiles":{"SWITCH":body}}}]}}}},
                "keyed_profile_details":{"profiles":{"ACCESS_SWITCH":{"3":{"device-persona-mapping":{
                    "SWITCH":{"effective":{"status":"identity_observed","profile":deepcopy(body)}}}}}}}}
        def counts():
            result=inventory_input_qualification(bundle)
            self.assertFalse(result["configuration_authority_verified"])
            self.assertNotIn("PRIVATE",json.dumps(result))
            return result["exact_identity_persona_mapping_observations"]
        self.assertEqual(counts(),{"exact_function_keyed_body_agrees":1})
        keyed=bundle["keyed_profile_details"]["profiles"]["ACCESS_SWITCH"]["3"]["device-persona-mapping"]["SWITCH"]["effective"]
        keyed["profile"]["supported-persona"][0]["value"]="OTHER"
        self.assertEqual(counts(),{"collection_individual_conflict":1})
        keyed["status"]="not_collected"
        self.assertEqual(counts(),{"exact_function_collection_observed":1})
        body["supported-persona"][0]["value"]="OTHER"
        self.assertEqual(counts(),{"function_not_listed_in_observed_body":1})
        body["supported-persona"].append(dict(body["supported-persona"][0]))
        self.assertEqual(counts(),{"ambiguous_supported_persona_values":1})
        body["supported-persona"]=[{"name":"ACCESS_SWITCH"}]
        self.assertEqual(counts(),{"supported_persona_shape_unqualified":1})
        raw["deviceType"]="unknown"
        self.assertEqual(counts(),{})
        bundle["results"]["ACCESS_SWITCH"]["scopes"][0]["metadata"]["deviceType"]="unknown"
        self.assertEqual(counts(),{"exact_device_type_not_observed":1})

    def test_inventory_platform_metadata_conflict_blocks_mapping_qualification(self):
        from aruba_central.membership_review import inventory_input_qualification
        raw={"scopeId":"3","serialNumber":"PRIVATE","deviceType":"SWITCH",
             "deviceFunction":"ACCESS_SWITCH","model":"123","firmwareVersion":"None"}
        metadata=dict(raw)
        bundle={"inventory":[{"inventory":raw}],
                "results":{"ACCESS_SWITCH":{"scopes":[{"id":"3","kind":"device",
                    "metadata":metadata}]}}}
        for field,value in (("deviceType","OTHER"),("deviceFunction","CAMPUS_AP"),
                            ("model",123),("firmwareVersion",None)):
            with self.subTest(field=field):
                metadata[field]=value
                report=inventory_input_qualification(bundle)
                self.assertEqual(report["identity_states"],{"metadata_conflict":1})
                self.assertEqual(report["exact_identity_persona_mapping_observations"],{})
                self.assertNotIn("PRIVATE",json.dumps(report))
                metadata[field]=raw[field]
        self.assertEqual(inventory_input_qualification(bundle)["identity_states"],
                         {"exact_inventory_scope_identity":1})
