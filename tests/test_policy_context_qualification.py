import unittest
from aruba_central.policy_rule_review import policy_rule_groups
from aruba_central.policy_service_review import service_evidence

BODY={"type":"POLICY_TYPE_SECURITY","security-policy":{"type":"SECURITY_POLICY_TYPE_DEFAULT","policy-rule":[{"position":1,"condition":{"services":{"net-service":"dns"}},"action":{"type":"ALLOW"}}]}}
def view(profiles,**kwargs):
    return {"status":"list_parsed","profiles":profiles,"count_confirmed":True,**kwargs}
def row(profiles):
    return {"scope":"1","effective_view":view(profiles)}
def bundle(policies,services):
    return {"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"device","name":"Test"}],"modules":{
        "policies":{"scope_results":policies},"net-services":{"scope_results":services}}}},"library":{"modules":{}}}

class PolicyContextQualificationTests(unittest.TestCase):
    def test_duplicate_service_collection_is_not_a_qualified_service(self):
        result=policy_rule_groups(bundle([row({"p":BODY})],[row({"dns":{"protocol":"IP_TCP","ports":[53]}}),row({"dns":{"protocol":"IP_UDP","ports":[53]}})]))
        self.assertEqual(result[0]["service_definition_evidence"][0]["references"][0]["status"],"service_view_unqualified")
    def test_duplicate_policy_collection_never_produces_rule_findings(self):
        result=policy_rule_groups(bundle([row({"p":BODY}),row({"p":BODY})],[]))
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["status"],"ambiguous_collection")
        self.assertEqual(result[0]["findings"],[])
    def test_partial_pagination_does_not_establish_service_absence(self):
        result=service_evidence({"results":{}},"Library","",BODY,view({},pagination_status="request_failed"))
        self.assertEqual(result[0]["status"],"service_collection_incomplete")
