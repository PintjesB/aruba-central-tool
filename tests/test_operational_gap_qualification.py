import json
import unittest
from unittest.mock import Mock
from aruba_central.operational_gap_qualification import operational_gap_probe,envelope_shape


class OperationalGapQualificationTests(unittest.TestCase):
    def fixture(self):
        return {"region":"https://example","results":{"ACCESS_SWITCH":{"scopes":[
            {"id":"3","kind":"device","metadata":{"serialNumber":"PRIVATE"}}]}},
            "configuration_health":{"active_issues":{"PRIVATE":{"status":"response_received","raw":{"items":[]}}}}}

    def test_two_reads_only_fixed_structural_evidence(self):
        bundle=self.fixture()
        client=Mock(base=bundle["region"])
        client.get.side_effect=[{"lags":[{"name":"PRIVATE-LAG"}],"metadata":{"total":1},"PRIVATE-KEY":[1]},
                                {"serialNumber":"PRIVATE","issues":[],"count":0,"detail":"PRIVATE"}]
        report=operational_gap_probe(client,bundle,bundle["results"],"ACCESS_SWITCH","3")
        self.assertEqual(client.get.call_count,2)
        self.assertEqual(report["lags"]["shape"]["count_fields"]["metadata.total"]["value"],1)
        self.assertFalse(report["lags"]["count_confirmed"])
        self.assertEqual(report["lags"]["shape"]["other_list_fields"],1)
        self.assertTrue(report["deployment_health"]["response_identity_verified"])
        self.assertFalse(report["deployment_verified"])
        self.assertNotIn("PRIVATE",json.dumps(report))
        client.change.assert_not_called()

    def test_conflicting_identity_and_invalid_count_not_qualified(self):
        result=envelope_shape({"serial":"S","serialNumber":None,"total":True,"metadata":{"count":"private"}}, "S", list_fields=("issues",))
        self.assertEqual(result["identity_state"],"identity_unqualified")
        self.assertFalse(result["count_fields"]["top.total"]["valid_integer"])
        self.assertIsNone(result["count_fields"]["metadata.count"]["value"])

    def test_changed_device_rejected_before_get(self):
        bundle=self.fixture()
        client=Mock(base=bundle["region"])
        with self.assertRaises(ValueError):
            operational_gap_probe(client,bundle,{"ACCESS_SWITCH":{"scopes":[{"id":"3","kind":"device","metadata":{"serialNumber":"OTHER"}}]}},"ACCESS_SWITCH","3")
        client.get.assert_not_called()


    def test_vendor_issue_categories_retained_as_structural_observations(self):
        bundle=self.fixture()
        client=Mock(base=bundle["region"])
        client.get.side_effect=[{"lags":[]},{"configPullFailures":[],
            "configPushFailures":[{"issue":"PRIVATE"}],"filteredConfig":[],
            "invalidConfig":[{"id":"PRIVATE"}],"unknownPrivateList":[]}]
        report=operational_gap_probe(client,bundle,bundle["results"],"ACCESS_SWITCH","3")
        health=report["deployment_health"]
        shape=health["fresh_shape"]
        self.assertEqual(shape["lists"]["configPushFailures"]["object_rows"],1)
        self.assertEqual(shape["lists"]["configPullFailures"]["rows"],0)
        self.assertEqual(shape["lists"]["invalidConfig"]["rows"],1)
        self.assertEqual(shape["lists"]["filteredConfig"]["rows"],0)
        self.assertEqual(shape["other_list_fields"],1)
        self.assertFalse(health["response_identity_verified"])
        self.assertFalse(report["deployment_verified"])
        self.assertNotIn("PRIVATE",json.dumps(report))
        self.assertNotIn("unknownPrivateList",json.dumps(report))

    def test_lag_identity_conflict_remains_structural_evidence_only(self):
        bundle=self.fixture()
        client=Mock(base=bundle["region"])
        client.get.side_effect=[{"lags":[{"name":"PRIVATE-LAG"}],"total":1,
                                 "serialNumber":"OTHER-PRIVATE"},{"issues":[]}]
        report=operational_gap_probe(client,bundle,bundle["results"],"ACCESS_SWITCH","3")
        self.assertEqual(report["lags"]["state"],"response_identity_conflict")
        self.assertEqual(report["lags"]["rows"],0)
        self.assertFalse(report["lags"]["count_confirmed"])
        self.assertEqual(report["lags"]["shape"]["identity_state"],"identity_unqualified")
        self.assertNotIn("PRIVATE",json.dumps(report))
