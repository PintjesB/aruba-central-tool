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
        self.assertEqual([r["status"] for r in result["rows"]],["literal_candidate_match","predicate_unqualified","literal_criteria_differ"])
        self.assertEqual(result["rows"][1]["references"][0]["destination_port_membership"],"literal_service_port_match")
        self.assertFalse(result["resultant_action_verified"])
        self.assertFalse(result["attachment_verified"])

    def test_service_guards(self):
        self.assertEqual(service_membership({"protocol":6,"ports":[443]},"IP_TCP",443),"literal_service_port_match")
        self.assertEqual(service_membership({"protocol":6,"ports":[443],"alg-service":"x"},"IP_TCP",443),"unqualified_service_shape")
        self.assertEqual(service_membership({"protocol":6,"ports":[443],"port-range":{}},"IP_TCP",443),"unqualified_service_shape")


    def test_address_group_membership_respects_exclusions_and_unknown_settings(self):
        from aruba_central.policy_flow_review import group_membership
        from aruba_central.destination_review import DestinationEvidence
        def group(prefix):
            return {"netdestination-type":"IPV4_ONLY","invert":False,"preemptive-failover":False,
                    "items":[{"index":1,"type":"NETWORK","prefix":prefix}]}
        root={**group("192.0.2.0/24"),"exclude":"excluded"}
        profiles={"root":root,"excluded":group("192.0.2.0/25")}
        bundle={"results":{},"library":{"modules":{"net-groups":{"status":"list_parsed","profiles":profiles}}}}
        idx=DestinationEvidence(bundle)
        self.assertEqual(group_membership(idx,"Library","","root","192.0.2.50"),"literal_group_nonmember")
        self.assertEqual(group_membership(idx,"Library","","root","192.0.2.200"),"literal_group_member")
        profiles["excluded"]["exclude"]="root"
        self.assertEqual(group_membership(DestinationEvidence(bundle),"Library","","root","192.0.2.200"),"exclusion_unqualified")
        root.pop("invert")
        self.assertEqual(group_membership(DestinationEvidence(bundle),"Library","","root","192.0.2.200"),"group_settings_unqualified")


    def test_captured_inbound_policy_attachment_is_not_runtime_binding(self):
        from aruba_central.policy_flow_review import inbound_attachments
        from aruba_central.destination_review import DestinationEvidence
        profiles={"20":{"id":"20","ip-access-group-in":"p"},"30":{"id":"30","ip-access-group-in":"other"}}
        bundle={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"3","kind":"device"}],"modules":{
            "vlan-interfaces":{"scope_results":[{"scope":"3","effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":profiles}}]}}}}}
        result=inbound_attachments(DestinationEvidence(bundle),"ACCESS_SWITCH","3","p")
        self.assertEqual([r["identity"] for r in result["rows"]],["20"])
        self.assertTrue(result["collection_count_confirmed"])
        self.assertFalse(result["operational_attachment_verified"])


    def test_fresh_flow_never_falls_back_to_saved_policy(self):
        from unittest.mock import Mock,patch
        from aruba_central.security_flow_review import fresh_flow_review
        saved={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"3","kind":"device","metadata":{"serialNumber":"S"}}],
                "modules":{"policies":{"scope_results":[{"scope":"3","effective_view":{"status":"list_parsed",
                "profiles":{"p":policy([rule(10,destination=(443,443))])}}}]}}}}}
        fresh={"records":[{"module":"policies","effective":{"after_status":"read_failed","count_confirmed":False,"fresh_profiles":{}}}],
               "logical_get_attempts":4,"budget_exhausted":False,"started_at":"start","finished_at":"end"}
        with patch("aruba_central.targeted_device_review.targeted_review",return_value=fresh):
            result=fresh_flow_review(Mock(),saved,"ACCESS_SWITCH","3","p",source_role="Guest",destination_role="Staff",
                protocol="IP_TCP",source_port=1234,destination_port=443,established=False)
        self.assertNotEqual(result["definition_state"],"definition_observed")
        self.assertEqual(result["rows"],[])
        self.assertFalse(result["resultant_action_verified"])
