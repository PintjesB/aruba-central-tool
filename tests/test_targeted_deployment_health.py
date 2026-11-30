import unittest
from unittest.mock import Mock
from aruba_central.targeted_deployment_health import active_issue_review

class TargetedDeploymentHealthTests(unittest.TestCase):
    def test_exact_identity_only_and_no_deployment_inference(self):
        c=Mock()
        old={"serialNumber":"S","issues":[]}
        b={"configuration_health":{"active_issues":{"S":{"status":"response_received","raw":old}}}}
        c.get.return_value=old
        result=active_issue_review(c,b,{"serialNumber":"S"})
        self.assertEqual(result["comparison"],"literal_response_unchanged")
        self.assertFalse(result["deployment_verified"])
        c.get.assert_called_once_with("/network-config/v1alpha1/config-health/active-issue",serial="S")
        c.get.return_value={"serialNumber":"other"}
        self.assertEqual(active_issue_review(c,b,{"serialNumber":"S"})["status"],"response_identity_conflict")
        c.get.return_value={}
        self.assertEqual(active_issue_review(c,b,{"serialNumber":"S"})["comparison"],"unqualified")
        c.change.assert_not_called()


    def test_conflicting_response_serials_are_not_treated_as_missing(self):
        c=Mock()
        c.get.return_value={"serial":"S","serialNumber":"OTHER"}
        result=active_issue_review(c,{},{"serialNumber":"S"})
        self.assertEqual(result["status"],"response_identity_conflict")
        c.get.return_value={"issues":[]}
        result=active_issue_review(c,{},{"serialNumber":"S"})
        self.assertTrue(result["request_device_scoped"])
        self.assertEqual(result["identity_evidence"],"request_scope_only")
        self.assertFalse(result["response_identity_verified"])
        self.assertFalse(result["deployment_verified"])
