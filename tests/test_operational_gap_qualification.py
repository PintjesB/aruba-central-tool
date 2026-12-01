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

    def test_independent_lag_filter_reconciles_counted_member_set(self):
        from aruba_central.operational_gap_qualification import lag_membership_corroboration
        client=Mock()
        rows=[{"name":"PRIVATE-PORT","lag":"PRIVATE-LAG"},
              {"name":"PRIVATE-OTHER","lag":""}]
        client.get.side_effect=[
            {"items":rows,"total":2},
            {"lags":[{"name":"PRIVATE-LAG","members":["PRIVATE-PORT"]}],"count":1},
            {"items":rows[:1],"total":1}]
        report=lag_membership_corroboration(client,{"serialNumber":"PRIVATE"})
        self.assertEqual(report["state"],"sampled_filters_reconciled")
        self.assertEqual(report["observations"][0]["summary_member_state"],"literal_members_match")
        self.assertFalse(report["lag_count_confirmed"])
        self.assertFalse(report["complete_lag_enumeration_verified"])
        self.assertEqual(client.get.call_args_list[2].kwargs["filter"],"lag eq 'PRIVATE-LAG'")
        self.assertNotIn("PRIVATE",json.dumps(report))

    def test_lag_filter_does_not_promote_ignored_filter_or_uncounted_rows(self):
        from aruba_central.operational_gap_qualification import lag_membership_corroboration
        for filtered in ({"items":[{"name":"p","lag":"l"}],"count":1},
                         {"items":[{"name":"p","lag":"wrong"}],"total":1},
                         {"items":[{"name":"other","lag":"l"}],"total":1},
                         {"items":[{"name":"p","lag":"l"}],"total":1,"serial":"OTHER"}):
            with self.subTest(filtered=filtered):
                client=Mock()
                client.get.side_effect=[{"items":[{"name":"p","lag":"l"}],"total":1},
                    {"items":[{"name":"l"}],"count":1},filtered]
                report=lag_membership_corroboration(client,{"serialNumber":"S"})
                self.assertEqual(report["state"],"sampled_filters_incomplete_or_unqualified")
                self.assertFalse(report["complete_lag_enumeration_verified"])
        client=Mock()
        client.get.side_effect=[{"items":[{"name":"p","lag":"l"}],"count":1},
                                {"items":[{"name":"l"}],"count":1}]
        report=lag_membership_corroboration(client,{"serialNumber":"S"})
        self.assertEqual(report["state"],"baseline_unqualified")
        self.assertEqual(client.get.call_count,2)

    def test_documented_ports_enable_independent_filter_when_baseline_is_unqualified(self):
        from aruba_central.operational_gap_qualification import lag_membership_corroboration
        rows=[{"name":"PRIVATE-PORT","lag":"PRIVATE-LAG","serialNumber":"PRIVATE"}]
        client=Mock()
        client.get.side_effect=[
            {"items":rows,"count":2,"total":1,"offset":"0"},
            {"items":[{"name":"PRIVATE-LAG","ports":["PRIVATE-PORT"],"count":1}],"count":1},
            {"items":rows,"count":1,"total":1,"offset":"0"}]
        report=lag_membership_corroboration(client,{"serialNumber":"PRIVATE"})
        self.assertEqual(report["state"],"sampled_summary_filters_reconciled")
        self.assertFalse(report["interface_count_confirmed"])
        self.assertFalse(report["complete_lag_enumeration_verified"])
        self.assertEqual(report["observations"][0]["state"],"counted_summary_filter_reconciled")
        self.assertTrue(report["observations"][0]["exact_summary_port_set_match"])
        self.assertFalse(report["observations"][0]["exact_interface_identity_set_match"])
        self.assertEqual(report["interface_page_evidence"][0]["fields"]["count"]["integer_value"],2)
        self.assertNotIn("PRIVATE",json.dumps(report))

    def test_invalid_summary_count_or_conflicting_members_cannot_select_new_filter(self):
        from aruba_central.operational_gap_qualification import lag_membership_corroboration
        for changes in ({"count":2},{"count":True},{"members":["OTHER"]},{"ports":["p","p"],"count":2}):
            client=Mock()
            client.get.side_effect=[{"items":[{"name":"p","lag":"l"}],"count":2,"total":1},
                {"items":[{"name":"l","ports":["p"],"count":1,**changes}],"count":1}]
            report=lag_membership_corroboration(client,{"serialNumber":"S"})
            self.assertEqual(report["state"],"baseline_unqualified")
            self.assertEqual(client.get.call_count,2)

    def test_three_way_positive_port_set_agreement_with_opaque_offset(self):
        from aruba_central.operational_gap_qualification import lag_membership_corroboration
        rows=[{"name":f"PRIVATE-{i}","lag":"PRIVATE-LAG","serialNumber":"PRIVATE"} for i in range(3)]
        all_rows=rows+[{"name":f"OTHER-{i}","serialNumber":"PRIVATE"} for i in range(49)]
        client=Mock()
        client.get.side_effect=[
            {"items":all_rows,"count":52,"total":52,"offset":None},
            {"items":[{"name":"PRIVATE-LAG","ports":[r["name"] for r in rows],"count":3}],"count":1},
            {"items":rows,"count":3,"total":3,"offset":None}]
        report=lag_membership_corroboration(client,{"serialNumber":"PRIVATE"})
        self.assertEqual(report["state"],"sampled_port_sets_agree_offset_unqualified")
        self.assertEqual(report["interface_rows"],52)
        self.assertTrue(report["interface_terminal_count_reconciled"])
        self.assertFalse(report["interface_count_confirmed"])
        observation=report["observations"][0]
        self.assertTrue(observation["filtered_terminal_count_reconciled"])
        self.assertEqual(observation["filtered_member_rows"],3)
        self.assertTrue(observation["exact_interface_identity_set_match"])
        self.assertTrue(observation["exact_summary_port_set_match"])
        self.assertFalse(observation["filtered_count_confirmed"])
        self.assertFalse(report["complete_lag_enumeration_verified"])
        self.assertNotIn("PRIVATE",json.dumps(report))
        self.assertEqual(client.get.call_count,3)

    def test_empty_or_wrong_port_set_cannot_agree(self):
        from aruba_central.operational_gap_qualification import lag_membership_corroboration
        for rows in ([],[{"name":"different","lag":"l","serialNumber":"S"}]):
            client=Mock()
            client.get.side_effect=[
                {"items":[{"name":"p","lag":"l","serialNumber":"S"}],"count":1,"total":1,"offset":None},
                {"items":[{"name":"l","ports":["p"],"count":1}],"count":1},
                {"items":rows,"count":len(rows),"total":len(rows),"offset":None}]
            report=lag_membership_corroboration(client,{"serialNumber":"S"})
            self.assertEqual(report["state"],"sampled_filters_incomplete_or_unqualified")
            self.assertFalse(report["observations"][0]["exact_summary_port_set_match"])
            if not rows:
                self.assertFalse(report["observations"][0]["filtered_labels_match"])

    def test_summary_filter_agreement_cannot_hide_conflicting_positive_baseline(self):
        from aruba_central.operational_gap_qualification import lag_membership_corroboration
        for offset in (0,None):
            for filtered_offset in (0,None):
                client=Mock()
                client.get.side_effect=[
                    {"items":[{"name":"p","lag":"another","serialNumber":"S"}],"count":1,"total":1,"offset":offset},
                    {"items":[{"name":"l","ports":["p"],"count":1}],"count":1},
                    {"items":[{"name":"p","lag":"l","serialNumber":"S"}],"count":1,"total":1,"offset":filtered_offset}]
                report=lag_membership_corroboration(client,{"serialNumber":"S"})
                self.assertEqual(report["state"],"sampled_filters_incomplete_or_unqualified")
                self.assertTrue(report["observations"][0]["exact_summary_port_set_match"])
                self.assertFalse(report["observations"][0]["exact_interface_identity_set_match"])

