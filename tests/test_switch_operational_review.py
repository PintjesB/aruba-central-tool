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


    def test_interface_pagination_recovers_short_page_only_with_explicit_total(self):
        client=Mock()
        client.get.side_effect=[
            {"interfaces":[{"name":"1/1/1"}],"count":1,"total":2,"offset":0},
            {"interfaces":[{"name":"1/1/2"}],"count":1,"total":2,"offset":1},
            {"lags":[],"count":0}]
        report=monitor_switch(client,{"serialNumber":"ABC"})
        self.assertTrue(report["interfaces"]["count_confirmed"])
        self.assertEqual(report["interfaces"]["pages"],2)
        self.assertEqual(client.get.call_args_list[1].kwargs["offset"],1)
        self.assertEqual(report["interfaces"]["returned_count_state"],"matches_returned_rows")
        self.assertFalse(report["lags"]["count_confirmed"])
        self.assertFalse(report["response_device_identity_verified"])

    def test_interface_count_conflict_does_not_promote_or_merge_bad_page(self):
        for changes in ({"count":True},{"count":0},{"offset":True},{"offset":2},{"total":None},{"total":3}):
            client=Mock()
            client.get.side_effect=[
                {"interfaces":[{"name":"1/1/1"}],"total":2,"count":1,"offset":0},
                {"interfaces":[{"name":"1/1/2"}],"total":2,"count":1,"offset":1,**changes},
                {"lags":[]}]
            report=monitor_switch(client,{"serialNumber":"ABC"})
            self.assertEqual(report["interfaces"]["state"],"count_conflict")
            self.assertFalse(report["interfaces"]["count_confirmed"])
            self.assertEqual([r["name"] for r in report["interfaces"]["rows"]],["1/1/1"])
        for budget in (False,0,21):
            with self.assertRaises(ValueError):monitor_switch(Mock(),{"serialNumber":"ABC"},max_pages=budget)

    def test_explicit_response_identity_conflict_blocks_monitoring_correlation(self):
        for identity in ({"serialNumber":"OTHER"}, {"serial":"ABC","serialNumber":"OTHER"},
                         {"serialNumber":None}):
            client=Mock()
            client.get.side_effect=[
                {"interfaces":[{"name":"1/1/1"}],"total":2,"serialNumber":"ABC"},
                {"interfaces":[{"name":"1/1/2"}],"total":2,**identity},
                {"lags":[{"name":"lag1"}],"total":1,**identity}]
            report=monitor_switch(client,{"serialNumber":"ABC"})
            self.assertEqual(report["interfaces"]["state"],"response_identity_conflict")
            self.assertFalse(report["interfaces"]["count_confirmed"])
            self.assertEqual([r["name"] for r in report["interfaces"]["rows"]],["1/1/1"])
            self.assertEqual(report["lags"]["state"],"response_identity_conflict")
            self.assertFalse(report["lags"]["count_confirmed"])
            self.assertEqual(report["lags"]["rows"],[])
            self.assertFalse(report["response_device_identity_verified"])
        client=Mock()
        client.get.side_effect=[{"interfaces":[],"total":0,"serialNumber":"ABC"},
                                {"lags":[{"name":"lag1"}],"total":1,"serial":"ABC"}]
        report=monitor_switch(client,{"serialNumber":"ABC"})
        self.assertTrue(report["interfaces"]["count_confirmed"])
        self.assertTrue(report["lags"]["count_confirmed"])

    def test_string_offset_and_anonymous_rejected_page_evidence(self):
        from aruba_central.switch_operational_review import interface_summary
        import json
        read=Mock(side_effect=[
            {"items":[{"name":"PRIVATE","serialNumber":"PRIVATE"}],"count":1,"total":2,"offset":"0"},
            {"items":[{"name":"OTHER","serialNumber":"PRIVATE"}],"count":1,"total":2,"offset":"1"}])
        result=interface_summary(read,"PRIVATE")
        self.assertTrue(result["count_confirmed"])
        self.assertEqual(result["page_evidence"][0]["fields"]["offset"]["kind"],"decimal_string")
        self.assertEqual(result["page_evidence"][1]["row_identity"],{"matches_selector":1})
        for offset in ("00","1","PRIVATE",False,None):
            result=interface_summary(Mock(return_value={"items":[{"name":"PRIVATE"}],
                         "count":1,"total":1,"offset":offset}),"PRIVATE")
            self.assertEqual(result["state"],"count_conflict")
            self.assertFalse(result["count_confirmed"])
            self.assertNotIn("PRIVATE",json.dumps(result["page_evidence"]))
        result=interface_summary(Mock(return_value={"items":[{"name":"PRIVATE"}],
                     "count":2,"total":1,"offset":"0"}),"PRIVATE")
        self.assertEqual(result["state"],"count_conflict")
        self.assertEqual(result["page_evidence"][0]["returned_rows"],1)
        self.assertEqual(result["page_evidence"][0]["fields"]["count"]["integer_value"],2)
        self.assertFalse(result["page_evidence"][0]["fields"]["count"]["matches_returned_rows"])

    def test_terminal_opaque_offset_retains_scoped_positive_observations(self):
        from aruba_central.switch_operational_review import interface_summary
        import json
        rows=[{"name":"PRIVATE-PORT","serialNumber":"PRIVATE"}]
        for offset in ("","opaque-cursor",None):
            read=Mock(return_value={"items":rows,"count":1,"total":1,"offset":offset})
            result=interface_summary(read,"PRIVATE")
            self.assertEqual(result["state"],"observed_offset_unqualified")
            self.assertEqual(result["rows"],rows)
            self.assertTrue(result["terminal_count_reconciled"])
            self.assertFalse(result["count_confirmed"])
            self.assertEqual(result["response_offset_state"],"unqualified")
            read.assert_called_once()
            self.assertNotIn("PRIVATE",json.dumps(result["page_evidence"]))

    def test_terminal_offset_exception_does_not_promote_conflicting_or_partial_pages(self):
        from aruba_central.switch_operational_review import interface_summary
        good={"items":[{"name":"p","serialNumber":"S"}],"count":1,"total":1,"offset":None}
        for change in ({"offset":"01"},{"offset":1},{"offset":True},{"offset":{}},
                       {"items":[],"count":0,"total":0},
                       {"items":[{"name":"p","serialNumber":"OTHER"}]},
                       {"items":[{"name":"p"}]},
                       {"count":2},{"total":2},{"total":None}):
            with self.subTest(change=change):
                result=interface_summary(Mock(return_value={**good,**change}),"S")
                self.assertFalse(result["terminal_count_reconciled"])
                self.assertFalse(result["count_confirmed"])
                self.assertEqual(result["rows"],[])
        result=interface_summary(Mock(side_effect=[
            {"items":[{"name":"first","serialNumber":"S"}],"count":1,"total":2,"offset":0},
            {"items":[{"name":"second","serialNumber":"S"}],"count":1,"total":2,"offset":None}]),"S")
        self.assertEqual(result["state"],"count_conflict")
        self.assertFalse(result["terminal_count_reconciled"])
        self.assertEqual([r["name"] for r in result["rows"]],["first"])

