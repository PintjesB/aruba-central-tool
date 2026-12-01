import unittest
from unittest.mock import Mock
from copy import deepcopy
from datetime import datetime,timezone
from aruba_central.client_authorization_review import investigate_client,client_events,observed_client
from test_consolidation import fixture

class ClientAuthorizationTests(unittest.TestCase):
    def test_single_client_only_and_exact_identity(self):
        bundle=fixture()
        bundle["region"]="https://de2.api.central.arubanetworks.com"
        bundle["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"serialNumber":"PRIVATE-A"}
        bundle["nac_registrations"]={"rows":[{"id":"reg","macAddress":"00:11:22:33:44:55","enable":True,"staticTags":[]},
            {"id":"unrelated","macAddress":"00:11:22:33:44:66","enable":True}]}
        client=Mock(base=bundle["region"])
        client.get.return_value={"macAddress":"00:11:22:33:44:55","role":"Guest","vlanId":20,"connectedDeviceSerial":"PRIVATE-A","status":"Connected","unrelated":"never retain"}
        result=investigate_client(client,bundle,"001122334455",discover=Mock(return_value=deepcopy(bundle["results"])))
        self.assertEqual(result["monitoring"]["status"],"exact_client_observed")
        self.assertEqual(result["captured_device_context"],{"persona":"ACCESS_SWITCH","scope":"3"})
        self.assertEqual(result["captured_visibility"]["layer2-vlan"]["state"],"definition_observed")
        self.assertEqual([r["id"] for r in result["registrations"]],["reg"])
        self.assertNotIn("unrelated",result["monitoring"]["fields"])
        self.assertFalse(result["authorization_decision_verified"])
        client.get.assert_called_once_with("/network-monitoring/v1/clients/00:11:22:33:44:55")
        client.change.assert_not_called()
        self.assertEqual(observed_client({"macAddress":"001122334466","role":"private"},"001122334455")["fields"],{})

    def test_events_are_single_context_and_never_claim_complete(self):
        client=Mock()
        client.get.return_value={"items":[{"eventId":"1","category":"Client","description":"private"}],"next":"2"}
        result=client_events(client,"00:11:22:33:44:55","2","Wired",4,now=datetime(2026,11,30,tzinfo=timezone.utc))
        self.assertEqual(result["rows"],[{"eventId":"1","category":"Client"}])
        self.assertTrue(result["cursor_present"])
        self.assertFalse(result["complete"])
        self.assertFalse(result["response_event_identity_verified"])
        self.assertEqual(client.get.call_args.kwargs["context-type"],"WIRED_CLIENT")
        self.assertEqual(client.get.call_args.kwargs["limit"],100)
        client.change.assert_not_called()


    def test_opt_in_fresh_context_keeps_reported_and_configured_state_distinct(self):
        from unittest.mock import patch
        from aruba_central.client_authorization_review import fresh_client_context
        def record(module,profiles):
            return {"module":module,"effective":{"after_status":"list_parsed","count_confirmed":True,"fresh_profiles":profiles}}
        records=[record("roles",{"Guest":{"name":"Guest"}}),record("layer2-vlan",{}),
                 record("ethernet-interfaces",{"1/1/1":{"name":"1/1/1"}})]
        with patch("aruba_central.targeted_device_review.targeted_review",return_value={"records":records}) as refresh:
            report=fresh_client_context(Mock(),{}, {}, {"persona":"ACCESS_SWITCH","scope":"3"},
                {"clientConnectionType":"Wired","role":"Guest","port":"1/1/1"},"20")
            self.assertEqual(report["role"]["state"],"definition_observed")
            self.assertEqual(report["vlan"]["state"],"count_confirmed_absence")
            self.assertEqual(report["port"]["state"],"definition_observed")
            self.assertFalse(report["authorization_decision_verified"])
            self.assertIn("aaa-profile",refresh.call_args.args[4])


    def test_literal_mac_then_encoded_only_on_selector_rejection(self):
        from aruba_central.client_authorization_review import read_client_details
        from aruba_central.central_tool import APIError
        client=Mock()
        client.get.side_effect=[APIError("client",400),{"macAddress":"00:11:22:33:44:55","role":"Guest"}]
        result=read_client_details(client,"001122334455")
        self.assertEqual(result["status"],"exact_client_observed")
        self.assertEqual(result["attempts"],[{"encoding":"literal_colons","http_status":400},{"encoding":"encoded_colons","http_status":200}])
        self.assertEqual(client.get.call_args.args[0],"/network-monitoring/v1/clients/00%3A11%3A22%3A33%3A44%3A55")
        for status in (401,403,429,500):
            client.reset_mock()
            client.get.side_effect=APIError("client",status)
            result=read_client_details(client,"001122334455")
            self.assertEqual(result["http_error"],status)
            client.get.assert_called_once()


    def test_scoped_lookup_is_bounded_and_retains_only_exact_mac(self):
        from aruba_central.client_authorization_review import scoped_client_lookup
        client=Mock()
        client.get.return_value={"items":[{"macAddress":"00:11:22:33:44:55","role":"Guest"},{"macAddress":"00:11:22:33:44:66","role":"PRIVATE"}]}
        result=scoped_client_lookup(client,"001122334455",serial="S")
        self.assertEqual(result["status"],"exact_client_observed")
        self.assertEqual(result["fields"],{"role":"Guest"})
        self.assertEqual(client.get.call_args.kwargs["serial-number"],"S")
        self.assertFalse(result["complete"])
        self.assertNotIn("PRIVATE",str(result))
        with self.assertRaises(ValueError):scoped_client_lookup(client,"001122334455")
        client.get.return_value={"items":[],"next":"2"}
        self.assertEqual(scoped_client_lookup(client,"001122334455",serial="S",max_pages=1)["status"],"scoped_lookup_page_limit")


    def test_scoped_lookup_rejects_conflicting_returned_device(self):
        from aruba_central.client_authorization_review import scoped_client_lookup
        client=Mock()
        client.get.return_value={"items":[{"macAddress":"00:11:22:33:44:55","connectedDeviceSerial":"OTHER","role":"Guest"}]}
        result=scoped_client_lookup(client,"001122334455",serial="S")
        self.assertEqual(result["status"],"scoped_lookup_device_conflict")
        self.assertEqual(result["fields"],{})
        with self.assertRaises(ValueError):
            scoped_client_lookup(client,"001122334455",serial="bad/selector")


    def test_scoped_fallback_uses_full_detail_rejection_sequence(self):
        from aruba_central.central_tool import APIError
        bundle=fixture()
        bundle["region"]="https://de2.api.central.arubanetworks.com"
        bundle["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"serialNumber":"PRIVATE-A"}
        for first,second in ((404,400),(400,404),(404,404)):
            with self.subTest(first=first,second=second):
                client=Mock(base=bundle["region"])
                client.get.side_effect=[APIError("client",first),APIError("client",second),
                    {"items":[{"macAddress":"00:11:22:33:44:55","connectedDeviceSerial":"PRIVATE-A","role":"Guest"}]}]
                result=investigate_client(client,bundle,"001122334455",
                    discover=Mock(return_value=deepcopy(bundle["results"])),lookup_scope=("ACCESS_SWITCH","3"))
                self.assertEqual(result["monitoring"]["status"],"exact_client_observed")
                self.assertEqual(result["scoped_lookup"]["status"],"exact_client_observed")
                self.assertEqual(client.get.call_count,3)
                self.assertEqual(client.get.call_args.kwargs["serial-number"],"PRIVATE-A")
                client.change.assert_not_called()
        for first,second in ((400,400),(404,401),(404,403),(404,429),(404,500)):
            with self.subTest(first=first,second=second):
                client=Mock(base=bundle["region"])
                client.get.side_effect=[APIError("client",first),APIError("client",second)]
                result=investigate_client(client,bundle,"001122334455",
                    discover=Mock(return_value=deepcopy(bundle["results"])),lookup_scope=("ACCESS_SWITCH","3"))
                self.assertEqual(result["scoped_lookup"]["status"],"detail_failure_not_eligible")
                self.assertEqual(client.get.call_count,2)
                client.change.assert_not_called()


    def test_select_client_from_actual_scoped_list(self):
        bundle=fixture()
        bundle["region"]="https://de2.api.central.arubanetworks.com"
        bundle["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"serialNumber":"PRIVATE-A"}
        client=Mock(base=bundle["region"])
        client.get.return_value={"items":[
            {"macAddress":"00:11:22:33:44:55","connectedDeviceSerial":"PRIVATE-A","role":"Guest","clientName":"chosen"},
            {"macAddress":"00:11:22:33:44:66","connectedDeviceSerial":"PRIVATE-A","role":"UNRELATED","clientName":"unrelated"},
            {"macAddress":"00:11:22:33:44:77","connectedDeviceSerial":"OTHER"},
            {"name":"missing MAC"}]}
        picker=Mock(return_value=0)
        result=investigate_client(client,bundle,None,discover=Mock(return_value=deepcopy(bundle["results"])),
            lookup_scope=("ACCESS_SWITCH","3"),choose_client=picker)
        self.assertEqual(result["monitoring"]["status"],"exact_client_observed")
        self.assertEqual(result["monitoring"]["fields"]["role"],"Guest")
        self.assertEqual(result["scoped_lookup"]["valid_mac_rows"],3)
        self.assertEqual(result["scoped_lookup"]["selectable_clients"],2)
        self.assertNotIn("UNRELATED",str(result))
        self.assertEqual(client.get.call_count,1)
        self.assertEqual(len(picker.call_args.args[0]),2)
        client.change.assert_not_called()
        picker.return_value=None
        cancelled=investigate_client(client,bundle,None,discover=Mock(return_value=deepcopy(bundle["results"])),
            lookup_scope=("ACCESS_SWITCH","3"),choose_client=picker)
        self.assertEqual(cancelled["scoped_lookup"]["status"],"scoped_selection_cancelled")
        self.assertEqual(cancelled["monitoring"]["fields"],{})


    def test_no_literal_candidate_distinguishes_missing_capture_and_unqualified_enforcement(self):
        from aruba_central.client_authorization_review import policy_attribute_evidence
        from unittest.mock import patch
        base={"policy_capture_status":"list_parsed","policy_count_confirmed":False,"policies":[]}
        with patch("aruba_central.client_authorization_review.policy_review",return_value=base):
            self.assertEqual(policy_attribute_evidence({}, "Guest", "20")["status"],"policy_capture_unqualified")
        base["policy_count_confirmed"]=True
        policy={"id":"p","enabled":True,"rules_observed":True,"default_attributes":[],"default_gaps":["unsupported"],"rules":[]}
        base["policies"]=[policy]
        with patch("aruba_central.client_authorization_review.policy_review",return_value=base):
            self.assertEqual(policy_attribute_evidence({}, "Guest", "20")["status"],"enforcement_coverage_incomplete")
            policy["default_gaps"]=[]
            self.assertEqual(policy_attribute_evidence({}, "Guest", "20")["status"],"no_literal_candidate_in_captured_attributes")
            policy["default_attributes"]=[{"kind":"custom-attr","name":"Aruba-User-Role","value":"Guest"}]
            result=policy_attribute_evidence({}, "Guest", "20")
            self.assertEqual(result["status"],"literal_candidates_observed")
            self.assertEqual(result["counts"]["role_attribute_occurrences"],1)
            self.assertFalse(result["authorization_decision_verified"])


    def test_correlated_event_site_requires_stable_entity_not_scope_id(self):
        from aruba_central.client_authorization_review import correlated_client_site
        bundle=fixture()
        scopes=bundle["results"]["ACCESS_SWITCH"]["scopes"]
        scopes[1]["metadata"]={"id":55}
        scopes[2]["metadata"]={"serialNumber":"PRIVATE-A","siteId":55}
        current=deepcopy(bundle["results"])
        context={"persona":"ACCESS_SWITCH","scope":"3"}
        self.assertEqual(correlated_client_site(bundle,current,context),"55")
        current["ACCESS_SWITCH"]["scopes"][2]["metadata"]["siteId"]=56
        self.assertIsNone(correlated_client_site(bundle,current,context))
        current=deepcopy(bundle["results"])
        current["ACCESS_SWITCH"]["scopes"][1]["metadata"]={}
        self.assertIsNone(correlated_client_site(bundle,current,context))

    def test_event_shape_reports_duplicates_and_malformed_envelopes(self):
        client=Mock()
        client.get.return_value={"events":[{"eventId":"PRIVATE","timeAt":"2026-11-30T01:00:00Z","category":"Client"},{"eventId":"PRIVATE"}],"next":"PRIVATE"}
        report=client_events(client,"00:11:22:33:44:55","2","Wired",4)
        self.assertEqual(report["response_shape"]["event_id_rows"],2)
        self.assertEqual(report["response_shape"]["distinct_event_ids"],1)
        self.assertEqual(report["response_shape"]["timestamp_rows"],1)
        self.assertFalse(report["response_event_identity_verified"])
        client.get.return_value={"items":[{},"malformed"]}
        report=client_events(client,"00:11:22:33:44:55","2","Wired",4)
        self.assertEqual(report["status"],"unqualified")
        self.assertEqual(report["response_shape"]["object_rows"],1)
        self.assertEqual(report["rows"],[])
        with self.assertRaises(ValueError):
            client_events(client,"not-a-mac","2","Wired",4)

    def test_event_site_ambiguity_does_not_raise(self):
        from aruba_central.client_authorization_review import correlated_client_site
        bundle=fixture()
        current=deepcopy(bundle["results"])
        self.assertIsNone(correlated_client_site(bundle,current,{"persona":"ACCESS_SWITCH","scope":"missing"}))

    def test_extra_attributes_only_use_unique_event_identifiers_with_exact_client(self):
        from aruba_central.client_event_attributes import extra_attribute_probe
        client=Mock()
        client.get.return_value={"eventExtraAttributes":[{"label":"PRIVATE","value":"SECRET"}]}
        row={"eventIdentifier":"unique","timeAt":"2026-11-30T01:00:00.000Z","clientMacAddress":"00:11:22:33:44:55","eventId":"55"}
        rows=[row,{**row,"eventIdentifier":"duplicate"},{**row,"eventIdentifier":"duplicate"},
              {**row,"eventIdentifier":"other","clientMacAddress":"00:11:22:33:44:66"},
              {**row,"eventIdentifier":"bad-time","timeAt":"invalid"},
              {**row,"eventIdentifier":"another"},{"eventId":"55"}]
        result=extra_attribute_probe(client,rows,"001122334455","2")
        self.assertEqual(result["attempts"],2)
        self.assertEqual(result["qualified_envelopes"],2)
        self.assertEqual(result["label_value_rows"],2)
        self.assertEqual(client.get.call_args_list[0].kwargs,{"event-identifier":"unique","site-id":"2","time-at":"2026-11-30T01:00:00.000Z"})
        self.assertFalse(result["authorization_decision_verified"])
        self.assertNotIn("PRIVATE",str(result))
        self.assertNotIn("SECRET",str(result))
        self.assertNotIn("unique",str(result))

    def test_event_probe_tracks_identifier_and_client_match_separately_from_type(self):
        client=Mock()
        row={"eventIdentifier":"a","eventId":"55","timeAt":"2026-11-30T01:00:00.000Z","clientMacAddress":"00:11:22:33:44:55"}
        client.get.side_effect=[{"events":[row,{**row,"eventIdentifier":"b","clientMacAddress":"00:11:22:33:44:66"}]},
                                {"eventExtraAttributes":[]}]
        result=client_events(client,"00:11:22:33:44:55","2","Wired",4,probe_extra=True,
                             now=datetime(2026,11,30,2,tzinfo=timezone.utc))
        self.assertEqual(result["response_shape"]["distinct_event_ids"],1)
        self.assertEqual(result["response_shape"]["distinct_event_identifiers"],2)
        self.assertEqual(result["response_shape"]["client_mac_match_rows"],1)
        self.assertEqual(result["response_shape"]["client_mac_conflict_rows"],1)
        self.assertEqual(result["extra_attributes"]["attempts"],1)
        self.assertEqual(client.get.call_count,2)

    def test_explicit_event_site_requires_same_verified_monitoring_entity(self):
        from unittest.mock import patch
        bundle=fixture()
        bundle["region"]="https://de2.api.central.arubanetworks.com"
        scopes=bundle["results"]["ACCESS_SWITCH"]["scopes"]
        scopes[1]["metadata"]={"id":55}
        scopes[2]["metadata"]={"serialNumber":"PRIVATE-A","siteId":55}
        client=Mock(base=bundle["region"])
        client.get.return_value={"macAddress":"00:11:22:33:44:55","connectedDeviceSerial":"PRIVATE-A",
                                 "clientConnectionType":"Wired","role":"Guest"}
        discover=Mock(return_value=deepcopy(bundle["results"]))
        with patch("aruba_central.client_authorization_review.client_events",return_value={"status":"client_scoped_request_observations","rows":[]}) as events:
            report=investigate_client(client,bundle,"001122334455",site=str(scopes[1]["id"]),discover=discover)
            self.assertEqual(report["monitoring"]["status"],"exact_client_observed")
            self.assertEqual(report["events"]["status"],"site_identity_unqualified")
            events.assert_not_called()
            report=investigate_client(client,bundle,"001122334455",site="55",discover=discover)
            self.assertEqual(report["events"]["status"],"client_scoped_request_observations")
            self.assertEqual(events.call_args.args[2],"55")

    def test_defined_role_literal_candidates_never_infer_policy_decision(self):
        from aruba_central.client_authorization_review import policy_attribute_evidence
        bundle={"nac_configuration":{"authz-policies":{"status":"list_parsed","count_confirmed":True,"profiles":{
            "p":{"position":1,"enable":True,"default-enf-profile":[{"radius-profile":{
                "defined-attr":[{"attr-name":"ATTR_ARUBA_ROLE","value":"Guest"}]}}],"rule":[]}}}}}
        result=policy_attribute_evidence(bundle,"Guest",None)
        self.assertEqual(result["counts"]["role_attribute_occurrences"],1)
        self.assertEqual(result["status"],"literal_candidates_observed")
        self.assertFalse(result["authorization_decision_verified"])

    def test_partial_rule_attributes_are_observations_not_qualified_matches(self):
        from aruba_central.client_authorization_review import policy_attribute_evidence
        bundle={"nac_configuration":{"authz-policies":{"status":"list_parsed","count_confirmed":False,"profiles":{
            "p":{"position":1,"enable":True,"rule":[{"enf-profile":[{"profile-id":"x","type":"RADIUS",
                "unknown-field":"x","radius-profile":{"defined-attr":[{"attr-name":"ATTR_VLAN_ID","value":"20"}]}}]}]}}}}}
        result=policy_attribute_evidence(bundle,None,"20")
        self.assertEqual(result["status"],"partial_literal_candidates_observed")
        self.assertEqual(result["counts"]["qualified_occurrences"],0)
        self.assertEqual(result["counts"]["partial_attribute_occurrences"],1)
        self.assertEqual(result["counts"]["partial_literal_matches"],1)
        self.assertFalse(result["candidates"][0]["enforcement_qualified"])
        self.assertFalse(result["authorization_decision_verified"])


    def test_selected_connected_client_direct_detail_remains_separate_from_list(self):
        from aruba_central.central_tool import APIError
        bundle=fixture()
        bundle["region"]="https://de2.api.central.arubanetworks.com"
        bundle["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"serialNumber":"PRIVATE-A"}
        listed={"macAddress":"00:11:22:33:44:55","connectedDeviceSerial":"PRIVATE-A","role":"Guest"}
        for details in ([{**listed,"role":"Other"}],
                        [APIError("client",404),APIError("client",400)],
                        [{**listed,"macAddress":"00:11:22:33:44:66"}]):
            client=Mock(base=bundle["region"])
            client.get.side_effect=[{"items":[listed]},*details]
            result=investigate_client(client,bundle,None,discover=Mock(return_value=deepcopy(bundle["results"])),
                lookup_scope=("ACCESS_SWITCH","3"),choose_client=Mock(return_value=0),probe_selected_detail=True)
            self.assertEqual(result["monitoring"]["fields"]["role"],"Guest")
            self.assertEqual(result["monitoring"]["source"],"scoped_list")
            self.assertEqual(client.get.call_count,1+len(details))
            self.assertFalse(result["authorization_decision_verified"])
            self.assertNotIn("fresh_device_context",result)
            self.assertNotIn("events",result)
            if len(details)==2:
                self.assertEqual(result["selected_detail"]["status"],"request_rejected")
            elif details[0]["macAddress"]!=listed["macAddress"]:
                self.assertEqual(result["selected_detail"]["status"],"response_identity_unqualified")
            else:
                self.assertEqual(result["detail_comparison"]["different_fields"],1)
                self.assertTrue(result["detail_comparison"]["device_identity_matches"])
            client.change.assert_not_called()


    def test_event_details_respect_requested_interval_and_duplicate_identity(self):
        from datetime import timedelta
        client=Mock()
        row={"eventIdentifier":"inside","eventId":"55","timeAt":"2026-11-30T01:00:00.000Z",
             "clientMacAddress":"00:11:22:33:44:55"}
        client.get.side_effect=[{"events":[row,
            {**row,"eventIdentifier":"old","timeAt":"2026-11-29T20:00:00.000Z"},
            {**row,"eventIdentifier":"future","timeAt":"2026-11-30T02:00:00.000Z"},
            {**row,"eventIdentifier":"duplicate"},
            {**row,"eventIdentifier":"duplicate","timeAt":"2026-11-29T20:00:00.000Z"},
            {**row,"eventIdentifier":"bad","timeAt":"invalid"}]},
            {"eventExtraAttributes":[]}]
        result=client_events(client,"00:11:22:33:44:55","2","Wired",4,probe_extra=True,
            now=datetime(2026,11,30,3,tzinfo=timezone(timedelta(hours=1))))
        self.assertEqual(result["response_shape"]["row_count"],6)
        self.assertEqual(result["extra_attributes"]["eligible_events"],1)
        self.assertEqual(client.get.call_count,2)
        self.assertEqual(client.get.call_args_list[0].kwargs["start-at"],"2026-11-29T21:59:59.000Z")
        self.assertEqual(client.get.call_args_list[0].kwargs["end-at"],"2026-11-30T01:59:59.000Z")
        self.assertEqual(client.get.call_args_list[1].kwargs["event-identifier"],"inside")
        self.assertFalse(result["extra_attributes"]["authorization_decision_verified"])
        with self.assertRaises(ValueError):
            client_events(client,"00:11:22:33:44:55","2","Wired",4,now=datetime(2026,11,30,2))
        self.assertEqual(client.get.call_count,2)
