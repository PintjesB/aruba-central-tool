import unittest
from unittest.mock import Mock
from aruba_central.switch_operational_review import monitor_switch,correlate_switch

class SwitchOperationalTests(unittest.TestCase):
    def test_explicit_monitoring_identity_and_bounded_reads(self):
        client=Mock()
        client.get.side_effect=[{"interfaces":[{"name":"1/1/1","operStatus":"UP","lag":"lag1"}],"total":1},{"lags":[{"name":"lag1","status":"UP"}]}]
        report=monitor_switch(client,{"serialNumber":"ABC"})
        self.assertTrue(report["interfaces"]["count_confirmed"])
        self.assertEqual(report["lags"]["rows"][0]["name"],"lag1")
        self.assertEqual(client.get.call_count,2)
        rows=correlate_switch([{"module":"ethernet-interfaces","effective":{"fresh_profiles":{"1/1/1":{"name":"1/1/1"}}}}],report)
        self.assertEqual(rows[0]["state"],"exact_literal_identity")
        self.assertFalse(report["forwarding_verified"])
    def test_unknown_envelope_not_absence(self):
        client=Mock()
        client.get.side_effect=[{},{}]
        report=monitor_switch(client,{"serialNumber":"ABC"})
        self.assertFalse(report["interfaces"]["count_confirmed"])
        self.assertFalse(report["lags"]["count_confirmed"])


    def test_lag_count_requires_explicit_total_and_unique_names(self):
        client=Mock()
        client.get.side_effect=[{"interfaces":[],"total":0},{"lags":[{"name":"lag1"}],"total":1}]
        report=monitor_switch(client,{"serialNumber":"ABC"})
        self.assertTrue(report["lags"]["count_confirmed"])
        client.get.side_effect=[{"interfaces":[],"total":0},{"lags":[{"name":"lag1"},{"name":"lag1"}],"total":2}]
        report=monitor_switch(client,{"serialNumber":"ABC"})
        self.assertEqual(report["lags"]["state"],"identity_unqualified")
        self.assertFalse(report["lags"]["count_confirmed"])


    def test_lag_returned_count_is_not_total_and_conflicts_block_qualification(self):
        from aruba_central.switch_operational_review import lag_summary
        payload={"items":[{"name":"lag1"}],"count":1}
        report=lag_summary(payload)
        self.assertEqual(report["returned_count_state"],"matches_returned_rows")
        self.assertFalse(report["count_confirmed"])
        self.assertTrue(lag_summary({**payload,"total":1})["count_confirmed"])
        for count in (0,True,None,"1"):
            report=lag_summary({**payload,"total":1,"count":count})
            self.assertEqual(report["state"],"count_conflict")
            self.assertFalse(report["count_confirmed"])
        self.assertFalse(lag_summary({**payload,"total":None})["count_confirmed"])
        self.assertEqual(lag_summary({"items":[{"name":" "}],"count":1,"total":1})["state"],"identity_unqualified")
