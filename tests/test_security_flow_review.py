import unittest
from aruba_central.security_flow_review import flow_review,service_membership
from test_policy_predicate_review import rule,policy

class FlowTests(unittest.TestCase):
    def test_flow_and_services_are_separate_evidence(self):
        service=rule(20)
        service["condition"]["services"]={"net-service":"https"}
        body=policy([rule(10,destination=(443,443)),service,rule(30,destination=(22,22))])
        def module(profiles):
            return {"scope_results":[{"scope":"3","effective_view":{"status":"list_parsed","profiles":profiles}}]}
        bundle={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"3","kind":"device"}],"modules":{
            "policies":module({"p":body}),"net-services":module({"https":{"name":"https","protocol":"IP_TCP","ports":[443]}})}}}}
        result=flow_review(bundle,"ACCESS_SWITCH","3","p",source_role="Guest",destination_role="Staff",
                           protocol="IP_TCP",source_port=1234,destination_port=443,established=False)
        self.assertEqual([r["state"] for r in result["rows"]],["literal_candidate_match","predicate_unqualified","literal_transport_criteria_differ"])
        self.assertEqual(result["rows"][1]["references"][0]["destination_port_membership"],"literal_service_port_match")
        self.assertFalse(result["resultant_action_verified"])
        self.assertFalse(result["attachment_verified"])

    def test_service_guards(self):
        self.assertEqual(service_membership({"protocol":6,"ports":[443]},"IP_TCP",443),"literal_service_port_match")
        self.assertEqual(service_membership({"protocol":6,"ports":[443],"alg-service":"x"},"IP_TCP",443),"unqualified_service_shape")
        self.assertEqual(service_membership({"protocol":6,"ports":[443],"port-range":{}},"IP_TCP",443),"unqualified_service_ports")
