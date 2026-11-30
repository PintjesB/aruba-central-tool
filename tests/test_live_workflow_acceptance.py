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


    def test_client_only_omits_already_qualified_switch_and_preserves_http_status(self):
        from unittest.mock import Mock,patch
        from aruba_central.live_workflow_acceptance import qualification
        client=Mock(base="https://example")
        monitor={"monitoring":{"status":"request_rejected","fields":{},"attempts":[{"encoding":"literal_colons","http_status":403}],"raw":"PRIVATE"}}
        with patch("aruba_central.live_workflow_acceptance.qualified_scopes",return_value={}),patch("aruba_central.live_workflow_acceptance.targeted_review") as switch,patch("aruba_central.live_workflow_acceptance.investigate_client",return_value=monitor):
            report=qualification(client,{},persona=None,scope=None,mac="001122334455",client_only=True)
        switch.assert_not_called()
        self.assertEqual(report["targeted_device"]["status"],"not_requested")
        self.assertEqual(report["client"]["http_attempts"],[{"encoding":"literal_colons","http_status":403}])
        self.assertNotIn("PRIVATE",json.dumps(report))


    def test_anonymous_scoped_lookup_contains_counts_not_client_records(self):
        result=anonymous_client({"monitoring":{"status":"exact_client_observed","fields":{}},
            "scoped_lookup":{"status":"exact_client_observed","http_status":200,"pages":1,"rows_examined":2,"raw":"PRIVATE"}})
        self.assertEqual(result["scoped_lookup"]["rows_examined"],2)
        self.assertNotIn("PRIVATE",json.dumps(result))


    def test_picker_failure_retains_anonymous_shape_counts(self):
        result=anonymous_client({"monitoring":{"status":"scoped_no_selectable_clients","fields":{}},
            "scoped_lookup":{"status":"scoped_no_selectable_clients","http_status":200,"pages":1,"rows_examined":11,
                             "mac_field_rows":0,"valid_mac_rows":0,"selectable_clients":0,"raw":"PRIVATE"}})
        self.assertEqual(result["scoped_lookup"]["rows_examined"],11)
        self.assertEqual(result["scoped_lookup"]["valid_mac_rows"],0)
        self.assertNotIn("PRIVATE",json.dumps(result))


    def test_policy_coverage_and_fresh_context_states_are_anonymous(self):
        result=anonymous_client({"monitoring":{"status":"exact_client_observed","fields":{}},
            "policy_attribute_evidence":{"status":"enforcement_coverage_incomplete","capture_status":"list_parsed",
                "policy_count_confirmed":True,"counts":{"unqualified_occurrences":3,"PRIVATE":12},"raw":"PRIVATE"},
            "fresh_device_context":{"role":{"state":"definition_observed","body":{"name":"PRIVATE"}},
                "vlan":{"state":"count_confirmed_absence"}}})
        self.assertEqual(result["policy_attribute_evidence"]["counts"]["unqualified_occurrences"],3)
        self.assertEqual(result["fresh_context_states"]["role"],"definition_observed")
        self.assertEqual(result["fresh_context_states"]["vlan"],"count_confirmed_absence")
        self.assertNotIn("PRIVATE",json.dumps(result))


    def test_event_status_preserves_rejection_without_raw_event_data(self):
        result=anonymous_client({"monitoring":{"status":"exact_client_observed","fields":{}},
            "events":{"status":"request_rejected","http_error":403,"rows":[],"raw":"PRIVATE"}})
        self.assertEqual(result["event_evidence"]["http_status"],403)
        self.assertEqual(result["event_evidence"]["status"],"request_rejected")
        self.assertNotIn("PRIVATE",json.dumps(result))

    def test_event_shape_export_is_fixed_and_never_claims_identity(self):
        result=anonymous_client({"monitoring":{"status":"exact_client_observed","fields":{}},
            "events":{"status":"PRIVATE","http_error":"PRIVATE","response_event_identity_verified":True,
                "response_shape":{"object":True,"list_field":"PRIVATE","cursor_state":"PRIVATE",
                    "row_count":3,"event_id_rows":2,"distinct_event_ids":1,"timestamp_rows":"PRIVATE","raw":"PRIVATE"}}})
        evidence=result["event_evidence"]
        self.assertEqual(evidence["status"],"other")
        self.assertIsNone(evidence["http_status"])
        self.assertEqual(evidence["response_shape"]["distinct_event_ids"],1)
        self.assertEqual(evidence["response_shape"]["timestamp_rows"],0)
        self.assertFalse(evidence["response_event_identity_verified"])
        self.assertNotIn("PRIVATE",json.dumps(result))

    def test_event_extra_attribute_report_never_exports_names_or_values(self):
        result=anonymous_client({"monitoring":{"status":"exact_client_observed","fields":{}},
            "events":{"extra_attributes":{"eligible_events":2,"attempts":1,"qualified_envelopes":1,
                    "http_status_counts":{"403":1,"PRIVATE":1},"raw":{"PRIVATE":"SECRET"},
                    "authorization_decision_verified":True}}})
        extra=result["event_evidence"]["extra_attributes"]
        self.assertEqual(extra["attempts"],1)
        self.assertEqual(extra["http_status_counts"],{"403":1})
        self.assertFalse(extra["authorization_decision_verified"])
        self.assertNotIn("PRIVATE",json.dumps(result))
        self.assertNotIn("SECRET",json.dumps(result))

    def test_focused_event_qualification_skips_only_already_accepted_config_refresh(self):
        from unittest.mock import Mock,patch
        from aruba_central.live_workflow_acceptance import qualification
        monitor={"monitoring":{"status":"exact_client_observed","fields":{}},
                 "events":{"status":"client_scoped_request_observations","window_hours":24,"rows":[]}}
        with patch("aruba_central.live_workflow_acceptance.qualified_scopes",return_value={}),patch("aruba_central.live_workflow_acceptance.targeted_review") as switch,patch("aruba_central.live_workflow_acceptance.investigate_client",return_value=monitor) as review:
            result=qualification(Mock(base="https://example"),{},persona=None,scope=None,mac="001122334455",
                                 client_only=True,auto_events=True,event_hours=24,skip_fresh_config=True)
            switch.assert_not_called()
            self.assertFalse(review.call_args.kwargs["fresh_config"])
            self.assertEqual(review.call_args.kwargs["hours"],24)
            self.assertTrue(review.call_args.kwargs["auto_events"])
            self.assertFalse(result["client"]["fresh_device_context_requested"])
            self.assertEqual(result["client"]["event_evidence"]["window_hours"],24)

    def test_skip_requires_focused_client_event_mode(self):
        from unittest.mock import Mock,patch
        from aruba_central.live_workflow_acceptance import qualification
        with patch("aruba_central.live_workflow_acceptance.qualified_scopes") as discover:
            for options in ({"client_only":True,"skip_fresh_config":True},
                            {"auto_events":True,"skip_fresh_config":True},
                            {"event_hours":25}):
                with self.assertRaises(ValueError):
                    qualification(Mock(),{},persona=None,scope=None,mac="001122334455",**options)
            discover.assert_not_called()


    def test_selected_detail_is_independent_and_private(self):
        result=anonymous_client({"monitoring":{"status":"exact_client_observed","fields":{"role":"PRIVATE"}},
            "selected_detail":{"status":"request_rejected","fields":{"role":"PRIVATE"},
                "attempts":[{"encoding":"literal_colons","http_status":404}]},
            "detail_comparison":{"matching_fields":0,"different_fields":0,"device_identity_matches":False}})
        self.assertEqual(result["monitoring_state"],"exact_client_observed")
        self.assertEqual(result["selected_detail"]["status"],"request_rejected")
        self.assertEqual(result["selected_detail"]["http_attempts"],[{"encoding":"literal_colons","http_status":404}])
        self.assertNotIn("PRIVATE",json.dumps(result))
        self.assertFalse(result["authorization_decision_verified"])

    def test_focused_detail_skips_switch_and_configuration_and_event_reads(self):
        from unittest.mock import Mock,patch
        from aruba_central.live_workflow_acceptance import qualification
        monitor={"monitoring":{"status":"exact_client_observed","fields":{}}}
        with patch("aruba_central.live_workflow_acceptance.qualified_scopes",return_value={}),patch("aruba_central.live_workflow_acceptance.targeted_review") as switch,patch("aruba_central.live_workflow_acceptance.investigate_client",return_value=monitor) as review:
            qualification(Mock(base="https://example"),{},persona="ACCESS_SWITCH",scope="3",
                client_only=True,scoped_client_lookup=True,choose_client=Mock(),probe_selected_detail=True)
            switch.assert_not_called()
            self.assertFalse(review.call_args.kwargs["fresh_config"])
            self.assertTrue(review.call_args.kwargs["probe_selected_detail"])
            self.assertFalse(review.call_args.kwargs["auto_events"])


    def test_combined_detail_and_operational_gap_probe_skips_normal_target_refresh(self):
        from unittest.mock import Mock,patch
        from aruba_central.live_workflow_acceptance import qualification
        monitor={"monitoring":{"status":"exact_client_observed","fields":{}}}
        with patch("aruba_central.live_workflow_acceptance.qualified_scopes",return_value={}),patch("aruba_central.live_workflow_acceptance.targeted_review") as switch,patch("aruba_central.live_workflow_acceptance.investigate_client",return_value=monitor),patch("aruba_central.operational_gap_qualification.operational_gap_probe",return_value={"status":"observations_collected"}) as ops:
            report=qualification(Mock(base="https://example"),{},persona="ACCESS_SWITCH",scope="3",
                client_only=True,scoped_client_lookup=True,choose_client=Mock(),probe_selected_detail=True,probe_operational_gaps=True)
            switch.assert_not_called()
            ops.assert_called_once()
            self.assertEqual(report["operational_gaps"]["status"],"observations_collected")


    def test_combined_saved_gap_mode_preserves_independent_outcomes(self):
        from unittest.mock import Mock,patch
        from aruba_central.live_workflow_acceptance import qualification
        monitor={"monitoring":{"status":"exact_client_observed","fields":{}}}
        with patch("aruba_central.live_workflow_acceptance.qualified_scopes",return_value={}),patch("aruba_central.live_workflow_acceptance.targeted_review") as target,patch("aruba_central.live_workflow_acceptance.investigate_client",return_value=monitor),patch("aruba_central.operational_gap_qualification.operational_gap_probe",return_value={"status":"observations_collected"}),patch("aruba_central.remaining_gap_qualification.saved_gap_evidence",side_effect=ValueError("private")),patch("aruba_central.remaining_gap_qualification.local_empty_followup",return_value={"rows":[]}) as local:
            result=qualification(Mock(base="https://example"),{},persona="ACCESS_SWITCH",scope="3",
                client_only=True,scoped_client_lookup=True,choose_client=Mock(),probe_selected_detail=True,
                probe_operational_gaps=True,probe_saved_gaps=True)
            target.assert_not_called()
            local.assert_called_once()
            self.assertEqual(result["saved_gaps"],{"status":"qualification_blocked"})
            self.assertEqual(result["local_empty_followup"],{"rows":[]})
            self.assertEqual(result["central_mutations"],0)
