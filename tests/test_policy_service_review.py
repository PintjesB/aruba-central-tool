import unittest
from aruba_central.policy_service_review import literal_service,service_evidence
from aruba_central.policy_rule_review import policy_rule_groups


class ServiceReviewTests(unittest.TestCase):
    def test_literal_service_boundaries(self):
        self.assertEqual(literal_service({"protocol":"IP_TCP","ports":[443,80,81,443]}),
                         {"protocol":"tcp","port_ranges":[[80,81],[443,443]]})
        self.assertEqual(literal_service({"protocol":17,"port-range":{"operator":"COMPARISON_RANGE","min":100,"max":110}}),
                         {"protocol":"udp","port_ranges":[[100,110]]})
        self.assertEqual(literal_service({"protocol":6,"port-range":{"operator":"COMPARISON_EQ","min":53}}),
                         {"protocol":"tcp","port_ranges":[[53,53]]})
        for body in ({"protocol":6,"ports":[True]},{"protocol":6,"ports":[65536]},
                     {"protocol":6,"ports":[443],"alg-service":"FTP"},{"protocol":6,"ports":[443],"http-proxy":True},
                     {"protocol":6,"ports":[443],"port-range":{"operator":"COMPARISON_EQ","min":443}},
                     {"protocol":6},{"protocol":6,"port-range":{"operator":"COMPARISON_RANGE","min":100,"max":1}},
                     {"protocol":"6","ports":[80]}):
            self.assertIsNone(literal_service(body))

    def test_service_evidence_keeps_scope_and_missing_policy_type(self):
        policy={"name":"p","security-policy":{"type":"SECURITY_POLICY_TYPE_DEFAULT","policy-rule":[
                {"position":1,"condition":{"services":{"net-service":"svc"}}},
                {"position":2,"condition":{"services":{"unknown":"x"}}}]}}
        def view(profiles):
            return {"status":"list_parsed","profiles":profiles,"count_confirmed":True}
        def module(mapping):
            return {"scope_results":[{"scope":sid,"effective_view":v} for sid,v in mapping.items()]}
        bundle={"results":{"CAMPUS_AP":{"scopes":[{"id":"1","kind":"device"},{"id":"2","kind":"device"}],"modules":{
            "policies":module({"1":view({"p":policy}),"2":view({"p":policy})}),
            "net-services":module({"1":view({"svc":{"protocol":6,"ports":[443]}}),"2":view({})})}}},
            "library":{"modules":{"net-services":view({"svc":{"protocol":17,"ports":[53]}})}}}
        group=policy_rule_groups(bundle)[0]
        self.assertEqual(group["status"],"rule_schema_unqualified")
        self.assertFalse(group["findings"])
        evidence={row["location"]["scope"]:row["references"] for row in group["service_definition_evidence"]}
        self.assertEqual(evidence["1"][0]["status"],"literal_service_observed")
        self.assertEqual(evidence["1"][0]["literal_service"]["protocol"],"tcp")
        self.assertEqual(evidence["2"][0]["status"],"service_not_observed")
        self.assertNotIn("literal_service",evidence["2"][0])
        self.assertEqual(evidence["1"][1]["status"],"service_reference_shape_unqualified")
        self.assertFalse(evidence["1"][0]["safe_to_apply"])

    def test_documented_eq_ignores_unused_max_but_retains_schema_boundaries(self):
        self.assertEqual(literal_service({"protocol":6,"port-range":{"operator":"COMPARISON_EQ","min":443,"max":0}}),
                         {"protocol":"tcp","port_ranges":[[443,443]]})
        self.assertIsNone(literal_service({"protocol":6,"port-range":{"operator":"COMPARISON_EQ","min":443,"max":"private"}}))
        from aruba_central.policy_service_review import service_shape
        self.assertEqual(service_shape({"protocol":6,"alg-service":"private"}),"alg_configuration")
        self.assertEqual(service_shape({"protocol":6,"private-field":True}),"additional_fields")

    def test_partial_components_preserve_unknown_semantics_and_group_exact_evidence(self):
        from aruba_central.policy_service_review import service_components,grouped_service_evidence
        body={"protocol":47,"alg-service":"SVP","port-range":{"min":10,"max":20}}
        components=service_components(body)
        self.assertEqual(components["ip_protocol_number"],47)
        self.assertEqual(components["documented_alg"],"SVP")
        self.assertEqual(components["captured_port_fields"],{"min":10,"max":20,"operator_present":False})
        self.assertIsNone(literal_service(body))
        self.assertNotIn("ip_protocol_number",service_components({"alg-service":"ICMP"}))
        self.assertEqual(service_components({"protocol":True}),{})
        refs=[{"status":"service_schema_unqualified","definition":body}]
        grouped=grouped_service_evidence([{"location":{"scope":"1"},"references":refs},
            {"location":{"scope":"2"},"references":refs},
            {"location":{"scope":"3"},"references":[{"status":"service_schema_unqualified","definition":{"protocol":48}}]}])
        self.assertEqual(len(grouped),2)
        self.assertEqual(grouped[0]["locations"],[{"scope":"1"},{"scope":"2"}])
        self.assertEqual(grouped[0]["references"],refs)

    def test_protocol_only_and_minimum_only_shapes_are_distinct(self):
        from aruba_central.policy_service_review import protocol_only_service,conditional_service_port,service_shape
        for protocol in (1,47,58,119,50):
            self.assertEqual(protocol_only_service({"name":"svc","protocol":protocol}),{"ip_protocol_number":protocol})
        for body in ({"protocol":6},{"protocol":True},{"protocol":256},{"protocol":47,"ports":[1]},
                     {"protocol":1,"alg-service":"ICMP"},{"protocol":47,"unexpected":True}):
            self.assertIsNone(protocol_only_service(body))
        body={"protocol":"IP_TCP","port-range":{"min":443}}
        self.assertIsNone(literal_service(body))
        self.assertEqual(service_shape(body),"missing_operator")
        preview=conditional_service_port(body)
        self.assertEqual(preview["port_ranges"],[[443,443]])
        self.assertFalse(preview["qualified"])
        for invalid in ({**body,"alg-service":"SIPS"},{**body,"port-range":{"min":443,"operator":None}},
                        {**body,"port-range":{"min":443,"max":443}},{**body,"port-range":{"min":True}}):
            self.assertIsNone(conditional_service_port(invalid))


class ServiceComponentRelationshipTests(unittest.TestCase):
    def test_compare_ports_without_inferring_rule_shadowing(self):
        from aruba_central.policy_service_review import service_component_relationships
        def ref(i,service,protocol,ports,status="literal_service_observed"):
            return {"rule_index":i,"position":10,"service":service,"status":status,
                    "literal_service":{"protocol":protocol,"port_ranges":ports}}
        references=[ref(0,"range","tcp",[[80,90]]),ref(1,"specific","tcp",[[85,85]]),
                    ref(2,"udp","udp",[[85,85]]),ref(3,"partial","tcp",[[89,99]]),
                    ref(4,"conflict","tcp",[[85,85]],"service_individual_conflict")]
        report=service_component_relationships(references)
        self.assertEqual(report["qualified_references"],4)
        self.assertEqual([(r["left_index"],r["right_index"],r["relationship"]) for r in report["pairs"]],
                         [(0,1,"left_contains_right"),(0,3,"partial_overlap")])
        self.assertEqual(report["pairs"][1]["intersection"],[[89,90]])
        self.assertTrue(all(not row["complete_rule_match_verified"] for row in report["pairs"]))
        self.assertTrue(service_component_relationships(references,limit=1)["truncated"])
        self.assertFalse(report["safe_to_apply"])


    def test_protocol_only_reference_equality_retains_rule_occurrences(self):
        from aruba_central.policy_service_review import protocol_reference_relationships
        def ref(i,number,status="protocol_only_observed"):
            return {"rule_index":i,"position":10,"service":str(i),"status":status,
                    "protocol_only":{"ip_protocol_number":number}}
        refs=[ref(0,47),ref(1,47),ref(2,50),ref(3,47,"service_individual_conflict")]
        result=protocol_reference_relationships(refs)
        self.assertEqual([(r["left_index"],r["right_index"],r["ip_protocol_number"]) for r in result["pairs"]],[(0,1,47)])
        self.assertFalse(result["pairs"][0]["complete_rule_match_verified"])
        self.assertTrue(protocol_reference_relationships(refs,limit=0)["truncated"])
        self.assertFalse(result["safe_to_apply"])
