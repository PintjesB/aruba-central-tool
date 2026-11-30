import unittest,json
from aruba_central.live_workflow_acceptance import anonymous_target,anonymous_client
class WorkflowAcceptanceTests(unittest.TestCase):
    def test_private_values_are_not_exported(self):
        r={"records":[{"module":"roles","local":{"after_status":"list_parsed","count_confirmed":True,"observed_profiles":1,"fresh_profiles":{"PRIVATE":"PRIVATE"}},
             "effective":{"after_status":"list_parsed","count_confirmed":True,"observed_profiles":1}}],
             "switch_monitoring":{"interfaces":{"state":"observed","rows":[{"name":"PRIVATE"}]},"lags":{"state":"schema_unqualified","rows":[]},
                                  "correlation":[{"state":"exact_literal_identity","interface":"PRIVATE"}]},
             "deployment_issue_evidence":{"status":"response_received","raw":{"issue":"PRIVATE"},"response_identity_verified":True,"comparison":"literal_response_changed"},
             "budget_exhausted":False}
        self.assertNotIn("PRIVATE",json.dumps(anonymous_target(r)))
        self.assertEqual(anonymous_target(r)["deployment_health"]["comparison"],"literal_response_changed")
        c={"monitoring":{"status":"exact_client_observed","fields":{"role":"PRIVATE","vlanId":100}},
           "captured_device_context":{"scope":"PRIVATE"},"registrations":[{"id":"PRIVATE"}],"matching_policy_attributes":[{"policy":"PRIVATE"}],
           "events":{"rows":[{"eventId":"PRIVATE"}]}}
        result=anonymous_client(c)
        self.assertNotIn("PRIVATE",json.dumps(result))
        self.assertTrue(result["role_returned"])
        self.assertFalse(result["authorization_decision_verified"])
