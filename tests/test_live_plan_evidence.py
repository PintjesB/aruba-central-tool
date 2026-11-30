import unittest
from aruba_central.live_plan_evidence import compare_read,selected_families,scope_signature

class LivePlanEvidenceTests(unittest.TestCase):
    def test_count_and_annotation_drift_are_independent(self):
        a={"status":"list_parsed","count_confirmed":True,"profiles":{"x":{"name":"x","@":{"aruba-annotation:inherited":True}}}}
        b={"status":"list_parsed","count_confirmed":True,"profiles":{"x":{"name":"x","@":{"aruba-annotation:inherited":False}}}}
        self.assertEqual(compare_read(a,a),"observed_unchanged")
        self.assertEqual(compare_read(a,b),"observed_drift")
        self.assertEqual(compare_read(a,{**a,"count_confirmed":False}),"collection_unqualified")
    def test_selected_families_include_supported_prerequisites(self):
        plan={"recommendations":[{"persona":"ACCESS_SWITCH","module":"roles","destination_prerequisites":{"references":[{"target_module":"layer2-vlan"},{"target_module":"unadapted"}]}}]}
        self.assertEqual(selected_families(plan),[("ACCESS_SWITCH","layer2-vlan"),("ACCESS_SWITCH","roles")])
    def test_duplicate_serials_block(self):
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"device","metadata":{"serialNumber":"S"}},{"id":"3","kind":"device","metadata":{"serialNumber":"S"}}]
        with self.assertRaises(ValueError):scope_signature(scopes)


    def test_postchange_reuses_existing_override_verifier_without_old_body_fallback(self):
        from aruba_central.live_plan_evidence import postchange_review,normalized_view
        from test_consolidation import fixture
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"serialNumber":"A"}
        data["results"]["ACCESS_SWITCH"]["scopes"][3]["metadata"]={"serialNumber":"B"}
        data["results"]["ACCESS_SWITCH"]["scopes"][4]["metadata"]={"serialNumber":"C"}
        body={"vlan":20,"name":"Local repeat"}
        candidate={"id":"x","action":"remove_override","persona":"ACCESS_SWITCH","module":"layer2-vlan","identity":"20",
            "sources":[{"kind":"device","scope":"3","name":"A"}],"local":body,
            "selected_destination":None,"recipient_evidence":{"known":[{"scope":"3"}],"unknown":[]},
            "destination_prerequisites":{"references":[],"context_observations":[],"truncated":False}}
        plan={"selection_manifest":{},"recommendations":[candidate]}
        def view(profiles):
            return normalized_view({"status":"list_parsed","count_confirmed":True,"profiles":profiles})
        records=[{"persona":"ACCESS_SWITCH","module":"layer2-vlan","scope":"3","side":"local","fresh":view({})},
                 {"persona":"ACCESS_SWITCH","module":"layer2-vlan","scope":"3","side":"effective","fresh":view({"20":{**body,"@":{"aruba-annotation:inherited":True}}})}]
        report={"selection_manifest":{},"scope_signatures":{"ACCESS_SWITCH":scope_signature(data["results"]["ACCESS_SWITCH"]["scopes"])},
                "observations":records,"fresh_assignments":[],"fresh_assignment_qualified":True,"budget_exhausted":False}
        result=postchange_review(data,plan,report)
        row=result["reports"][0]["report"]["rows"][0]
        self.assertEqual(row["after_local"]["state"],"absent")
        self.assertTrue(row["after_effective"]["annotations"]["aruba-annotation:inherited"])
        self.assertFalse(result["safe_to_apply"])
        records.pop()
        result=postchange_review(data,plan,report)
        self.assertEqual(result["reports"][0]["report"]["rows"][0]["status"],"verification_required")


    def test_exact_reverse_dependencies_refresh_consumer_families(self):
        plan={"recommendations":[{"persona":"ACCESS_SWITCH","module":"layer2-vlan","identity":"20",
              "destination_prerequisites":{"references":[]},"dependency_review":{"consumers":[
              {"persona":"ACCESS_SWITCH","source_module":"ethernet-interfaces","source_view":"effective","status":"definition_observed","target_module":"layer2-vlan","target":"20"},
              {"persona":"ACCESS_SWITCH","source_module":"portchannels","source_view":"effective","status":"definition_observed","target_module":"layer2-vlan","target":"30"},
              {"persona":"ACCESS_SWITCH","source_module":"roles","source_view":"local","status":"definition_observed","target_module":"layer2-vlan","target":"20"}]}}]}
        self.assertEqual(selected_families(plan),[("ACCESS_SWITCH","ethernet-interfaces"),("ACCESS_SWITCH","layer2-vlan")])


    def test_real_dependency_index_drives_preflight_family_selection(self):
        from aruba_central.optimization_dependencies import attach_dependency_review
        proposal={"persona":"ACCESS_SWITCH","module":"layer2-vlan","identity":"20",
                  "destination_prerequisites":{"references":[]}}
        refs=[{"persona":"ACCESS_SWITCH","scope":"3","source_module":"ethernet-interfaces","source":"1/1/1",
               "source_view":"effective","source_scope_kind":"device","target_module":"layer2-vlan","target":"20","status":"observed"},
              {"persona":"ACCESS_SWITCH","scope":"3","source_module":"portchannels","source":"1",
               "source_view":"effective","source_scope_kind":"device","target_module":"layer2-vlan","target":None,
               "target_member_ranges":[[10,30]],"status":"unqualified"}]
        attach_dependency_review([proposal],refs)
        self.assertEqual(len(proposal["dependency_review"]["consumers"]),2)
        self.assertEqual(selected_families({"recommendations":[proposal]}),
                         [("ACCESS_SWITCH","ethernet-interfaces"),("ACCESS_SWITCH","layer2-vlan"),("ACCESS_SWITCH","portchannels")])

    def test_default_annotation_drift_is_not_ignored(self):
        a={"status":"list_parsed","count_confirmed":True,"profiles":{"x":{"name":"x","@":{"aruba-annotation:is_default":True}}}}
        b={"status":"list_parsed","count_confirmed":True,"profiles":{"x":{"name":"x","@":{"aruba-annotation:is_default":False}}}}
        self.assertEqual(compare_read(a,b),"observed_drift")


    def test_anonymous_migration_acceptance_never_exports_selections_or_bodies(self):
        import json
        from aruba_central.live_plan_evidence import anonymous_preflight
        report={"status":"review_required","counts":{"observed_drift":1},"assignment_state":"collection_unqualified",
                "get_attempts":12,"budget_exhausted":False,"selection_manifest":{"id":"PRIVATE"},
                "observations":[{"persona":"PRIVATE","scope":"PRIVATE","module":"PRIVATE","fresh":{"profiles":{"PRIVATE":{}}}}]}
        result=anonymous_preflight(report)
        self.assertEqual(result["counts"]["observed_drift"],1)
        self.assertEqual(result["configuration_families"],1)
        self.assertEqual(result["scope_pairs"],1)
        self.assertFalse(result["safe_to_apply"])
        self.assertNotIn("PRIVATE",json.dumps(result))

    def test_blocked_preflight_exports_only_fixed_categories(self):
        import json
        from aruba_central.live_plan_evidence import anonymous_blocked,PreflightBlocked
        from aruba_central.central_tool import APIError
        from types import SimpleNamespace
        result=anonymous_blocked("live_preflight",PreflightBlocked("scope_membership_or_identity_changed",SimpleNamespace(attempted=4,exhausted=False)))
        self.assertEqual(result["reason"],"scope_membership_or_identity_changed")
        self.assertEqual(result["get_attempts"],4)
        self.assertFalse(result["safe_to_apply"])
        result=anonymous_blocked("central_connection",APIError("PRIVATE",403))
        self.assertEqual(result["http_status"],403)
        self.assertNotIn("PRIVATE",json.dumps(result))
        result=anonymous_blocked("PRIVATE",ValueError("PRIVATE"))
        self.assertEqual(result["stage"],"unqualified")
        self.assertNotIn("PRIVATE",json.dumps(result))

    def test_invalid_selection_writes_anonymous_blocked_report(self):
        import json,sys,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from aruba_central.live_plan_evidence import main
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/"anonymous.json"
            args=["preflight","--directory",directory,"--preview",str(Path(directory)/"missing.json"),"--anonymous","--output",str(output)]
            with patch.object(sys,"argv",args):
                self.assertEqual(main(),1)
            report=json.loads(output.read_text())
            self.assertEqual(report["stage"],"selection_load")
            self.assertEqual(report["status"],"blocked")
            self.assertNotIn(directory,json.dumps(report))

    def test_automatic_vlan_selection_reconstructs_exact_saved_review_candidate(self):
        from unittest.mock import Mock,patch
        from types import SimpleNamespace
        from aruba_central.live_plan_evidence import automatic_vlan_preflight_selection
        workspace=Mock()
        bundle={"region":"https://example","results":{"ACCESS_SWITCH":{}}}
        workspace.reviewed_snapshot.return_value=bundle
        workspace.consolidation_snapshot.return_value=[{"id":"private-proposal","module":"layer2-vlan",
            "persona":"ACCESS_SWITCH","action":"reuse_library","preview_selectable":True,
            "local":{"unsupported-for-write":"private"}}]
        plan={"recommendations":[{"persona":"ACCESS_SWITCH","module":"layer2-vlan",
            "destination_prerequisites":{"references":[]}}],"validation":{"uncertain_recipient_pairs":0}}
        with patch("aruba_central.config_app.Workspace",return_value=workspace),patch("aruba_central.config_app.audit_files",return_value=[SimpleNamespace(name="private-snapshot")]),patch("aruba_central.live_plan_evidence.reconstruct_selection",return_value=plan) as reconstruct,patch("aruba_central.live_plan_evidence.snapshot_binding",return_value="binding"):
            result=automatic_vlan_preflight_selection("directory")
            self.assertEqual(result,(workspace,"private-snapshot",bundle,"binding",plan))
            self.assertEqual(reconstruct.call_args.args[1]["selections"],[{"id":"private-proposal","destination":None}])

    def test_automatic_selection_without_candidate_stops_before_credentials(self):
        import json,sys,tempfile
        from pathlib import Path
        from unittest.mock import patch,Mock
        from types import SimpleNamespace
        from aruba_central.live_plan_evidence import main
        workspace=Mock()
        workspace.reviewed_snapshot.return_value={}
        workspace.consolidation_snapshot.return_value=[{"id":"PRIVATE","module":"layer2-vlan",
            "persona":"ACCESS_SWITCH","action":"unsupported","preview_selectable":True}]
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/"anonymous.json"
            args=["preflight","--directory",directory,"--auto-vlan","--anonymous","--output",str(output)]
            with patch.object(sys,"argv",args),patch("aruba_central.config_app.Workspace",return_value=workspace),patch("aruba_central.config_app.audit_files",return_value=[SimpleNamespace(name="private")]),patch("aruba_central.live_plan_evidence.snapshot_binding",return_value="binding"),patch("aruba_central.live_plan_evidence.Central") as central,patch("aruba_central.live_plan_evidence.getpass.getpass") as prompt:
                self.assertEqual(main(),1)
            central.assert_not_called()
            prompt.assert_not_called()
            report=json.loads(output.read_text())
            self.assertEqual(report["stage"],"automatic_selection")
            self.assertEqual(report["reason"],"no_supported_saved_candidate")
            self.assertEqual(report["get_attempts"],0)
            self.assertEqual(report["selection_counts"]["unsupported_action"],1)
            self.assertNotIn("PRIVATE",json.dumps(report))

    def test_automatic_selection_requires_anonymous_preflight(self):
        import sys
        from unittest.mock import patch
        from aruba_central.live_plan_evidence import main
        args=["preflight","--directory","unused","--auto-vlan","--output","unused.json"]
        with patch.object(sys,"argv",args),self.assertRaises(SystemExit):
            main()

    def test_general_selection_can_use_non_vlan_supported_family(self):
        from unittest.mock import Mock,patch
        from types import SimpleNamespace
        from aruba_central.live_plan_evidence import automatic_vlan_preflight_selection,PreflightBlocked
        workspace=Mock()
        bundle={"region":"https://example","results":{"ACCESS_SWITCH":{}}}
        workspace.reviewed_snapshot.return_value=bundle
        workspace.consolidation_snapshot.return_value=[
            {"id":"vlan","module":"layer2-vlan","persona":"ACCESS_SWITCH","action":"conflict","preview_selectable":False},
            {"id":"role","module":"roles","persona":"ACCESS_SWITCH","action":"reuse_library","preview_selectable":True}]
        plan={"recommendations":[{"persona":"ACCESS_SWITCH","module":"roles",
            "destination_prerequisites":{"references":[]}}],"validation":{"uncertain_recipient_pairs":0}}
        with patch("aruba_central.config_app.Workspace",return_value=workspace),patch("aruba_central.config_app.audit_files",return_value=[SimpleNamespace(name="snapshot")]),patch("aruba_central.live_plan_evidence.reconstruct_selection",return_value=plan) as reconstruct,patch("aruba_central.live_plan_evidence.snapshot_binding",return_value="binding"):
            with self.assertRaises(PreflightBlocked) as blocked:
                automatic_vlan_preflight_selection("directory")
            self.assertEqual(blocked.exception.selection_counts["action_conflict"],1)
            reconstruct.assert_not_called()
            self.assertEqual(automatic_vlan_preflight_selection("directory",any_family=True)[-1],plan)
            self.assertEqual(reconstruct.call_args.args[1]["selections"],[{"id":"role","destination":None}])

    def test_collection_states_distinguish_count_absence_and_pagination(self):
        from aruba_central.live_plan_evidence import collection_state,assignment_collection_state
        self.assertEqual(collection_state({"status":"empty_object"}),"empty_object")
        self.assertEqual(collection_state({"status":"list_parsed","count_confirmed":False}),"count_unconfirmed")
        self.assertEqual(collection_state({"status":"list_parsed","count_confirmed":True,"pagination_status":"request_failed"}),"pagination_unqualified")
        counted={"status":"response_received","collection_count_verified":True,"rows":[{"profile-type":"roles"}]}
        self.assertEqual(assignment_collection_state(counted),"count_qualified")
        self.assertEqual(assignment_collection_state({**counted,"additional_assignments":1}),"merged_scope_observations")
        self.assertEqual(assignment_collection_state({**counted,"rows":[{}]}),"schema_unresolved")
        self.assertEqual(assignment_collection_state({**counted,"collection_count_verified":False}),"count_unconfirmed")

    def test_anonymous_preflight_counts_baseline_and_fresh_by_side_without_private_data(self):
        import json
        from aruba_central.live_plan_evidence import anonymous_preflight
        report={"status":"review_required","counts":{"collection_unqualified":2},
                "assignment_state":"collection_unqualified",
                "assignment_collection_states":{"baseline":"merged_scope_observations","fresh":"count_unconfirmed","PRIVATE":"PRIVATE"},
                "get_attempts":27,"budget_exhausted":False,
                "observations":[{"persona":"PRIVATE","scope":"PRIVATE","module":"PRIVATE","side":"local",
                    "baseline_collection_state":"empty_object","fresh_collection_state":"count_qualified"},
                    {"persona":"PRIVATE","scope":"PRIVATE","module":"PRIVATE","side":"effective",
                    "baseline_collection_state":"count_qualified","fresh_collection_state":"PRIVATE"}]}
        result=anonymous_preflight(report)
        self.assertEqual(result["collection_coverage"]["local"]["baseline"],{"empty_object":1})
        self.assertEqual(result["collection_coverage"]["effective"]["fresh"],{"other":1})
        self.assertEqual(result["assignment_collection_states"]["baseline"],"merged_scope_observations")
        self.assertNotIn("PRIVATE",json.dumps(result))
        self.assertFalse(result["safe_to_apply"])

    def test_positive_profile_comparison_never_infers_absence_or_complete_equality(self):
        from aruba_central.live_plan_evidence import positive_profile_comparison
        a={"status":"list_parsed","count_confirmed":False,"profiles":{
            "same":{"name":"same"},"changed":{"name":"changed","enable":True},
            "annotation":{"name":"annotation","@":{"aruba-annotation:inherited":True}},
            "old-only":{"name":"old-only"}}}
        b={"status":"list_parsed","count_confirmed":False,"profiles":{
            "same":{"name":"same"},"changed":{"name":"changed","enable":False},
            "annotation":{"name":"annotation","@":{"aruba-annotation:inherited":False}},
            "new-only":{"name":"new-only"}}}
        self.assertEqual(positive_profile_comparison(a,b),{"shared_identities":3,"equal_observations":1,
            "different_observations":2,"invalid_observations":0,"baseline_only_observations":1,"fresh_only_observations":1})
        self.assertEqual(compare_read(a,b),"collection_unqualified")
        self.assertEqual(positive_profile_comparison(a,{"status":"empty_object"})["shared_identities"],0)

    def test_partial_positive_profile_counts_are_anonymous_and_separate(self):
        import json
        from aruba_central.live_plan_evidence import anonymous_preflight
        report={"status":"review_required","counts":{"collection_unqualified":1},
                "assignment_state":"collection_unqualified","get_attempts":27,"budget_exhausted":False,
                "observations":[{"persona":"PRIVATE","module":"PRIVATE","scope":"PRIVATE","side":"effective",
                    "status":"collection_unqualified","positive_profile_comparison":{
                        "shared_identities":3,"equal_observations":2,"different_observations":1,"PRIVATE":999}},
                    {"persona":"PRIVATE","module":"PRIVATE","scope":"PRIVATE","side":"effective",
                    "status":"observed_unchanged","positive_profile_comparison":{"shared_identities":999}}]}
        result=anonymous_preflight(report)
        counts=result["partial_collection_positive_observations"]["effective"]
        self.assertEqual(counts["shared_identities"],3)
        self.assertEqual(counts["different_observations"],1)
        self.assertEqual(result["counts"]["collection_unqualified"],1)
        self.assertNotIn("PRIVATE",json.dumps(result))
        self.assertFalse(result["safe_to_apply"])

    def test_matching_empty_objects_are_a_persistent_gap_not_collection_equality(self):
        from aruba_central.live_plan_evidence import collection_gap_reason
        empty={"status":"empty_object","count_confirmed":False,"profiles":{}}
        full={"status":"list_parsed","count_confirmed":True,"profiles":{}}
        self.assertEqual(collection_gap_reason(empty,empty),"both_empty_uncounted")
        self.assertEqual(collection_gap_reason(empty,full),"baseline_only_unqualified")
        self.assertEqual(collection_gap_reason(full,empty),"fresh_only_unqualified")
        self.assertEqual(compare_read(empty,empty),"collection_unqualified")

    def test_gap_reasons_are_fixed_and_do_not_include_qualified_rows(self):
        import json
        from aruba_central.live_plan_evidence import anonymous_preflight
        report={"status":"review_required","counts":{"collection_unqualified":2},
                "assignment_state":"collection_unqualified","get_attempts":27,"budget_exhausted":False,
                "observations":[{"persona":"PRIVATE","module":"PRIVATE","scope":"PRIVATE",
                    "status":"collection_unqualified","collection_gap_reason":"both_empty_uncounted"},
                    {"persona":"PRIVATE","module":"PRIVATE","scope":"PRIVATE",
                    "status":"collection_unqualified","collection_gap_reason":"PRIVATE"},
                    {"persona":"PRIVATE","module":"PRIVATE","scope":"PRIVATE",
                    "status":"observed_unchanged","collection_gap_reason":"none"}]}
        result=anonymous_preflight(report)
        self.assertEqual(result["collection_gap_reasons"],{"both_empty_uncounted":1,"other":1})
        self.assertNotIn("PRIVATE",json.dumps(result))
        self.assertFalse(result["safe_to_apply"])

    def test_bounded_keyed_assignment_review_only_uses_observed_exact_selected_identities(self):
        from unittest.mock import Mock,patch
        from aruba_central.live_plan_evidence import bounded_keyed_assignment_evidence
        base={"profile-type":"roles","profile-instance":"Guest","device-function":"ACCESS_SWITCH","scope-id":"1"}
        rows=[base,dict(base),{**base,"scope-id":"2","extra":"a"},{**base,"scope-id":"2","extra":"b"},
              {**base,"scope-id":"3","profile-instance":"Different"}]
        plan={"recommendations":[{"persona":"ACCESS_SWITCH","module":"roles","identity":"Guest"}]}
        reader=Mock(limit=20,attempted=19)
        def capture(r,assignments,workers):
            self.assertEqual(assignments["rows"],[base])
            r.attempted+=1
            return {"records":[{"status":"identity_observed","body_matches_inventory":True}]}
        with patch("aruba_central.scope_evidence.keyed_assignment_capture",side_effect=capture):
            result=bounded_keyed_assignment_evidence(reader,{"rows":rows},plan,20)
        self.assertEqual(result["eligible"],1)
        self.assertEqual(result["conflicting_baseline_identities"],1)
        self.assertEqual(result["attempted"],1)
        self.assertEqual(result["outcomes"],{"body_equal":1})

    def test_keyed_profile_verification_reads_only_observed_source_contexts(self):
        from unittest.mock import Mock,patch
        from aruba_central.live_plan_evidence import bounded_keyed_profile_evidence
        body={"name":"Guest"}
        view={"status":"list_parsed","profiles":{"Guest":body}}
        bundle={"results":{"ACCESS_SWITCH":{"modules":{"roles":{"scope_results":[
            {"scope":"1","local_view":view,"effective_view":view},
            {"scope":"2","local_view":view,"effective_view":view}]}}}}}
        plan={"recommendations":[{"persona":"ACCESS_SWITCH","module":"roles","identity":"Guest","sources":[{"scope":"1"}]}]}
        reader=Mock(limit=20,attempted=19)
        def read(r,module,key,identity,params,collection_profile):
            self.assertEqual(params["scope-id"],"1")
            self.assertEqual(identity,"Guest")
            r.attempted+=1
            return {"status":"identity_observed","profile":body}
        with patch("aruba_central.central_tool.keyed_profile_contracts",return_value={"roles":"name"}),patch("aruba_central.central_tool.keyed_profile_read",side_effect=read):
            report=bounded_keyed_profile_evidence(reader,bundle,plan,20)
        self.assertEqual(report["eligible"],2)
        self.assertEqual(report["attempted"],1)
        self.assertEqual(report["outcomes"],{"body_equal":1})

    def test_operator_selects_second_reconstructed_candidate_and_can_cancel(self):
        from unittest.mock import Mock,patch
        from types import SimpleNamespace
        from aruba_central.live_plan_evidence import automatic_vlan_preflight_selection,PreflightBlocked,anonymous_blocked
        workspace=Mock()
        bundle={"results":{"ACCESS_SWITCH":{}}}
        workspace.reviewed_snapshot.return_value=bundle
        workspace.consolidation_snapshot.return_value=[
            {"id":name,"module":"roles","persona":"ACCESS_SWITCH","action":"reuse_library","preview_selectable":True}
            for name in ("a","b")]
        def reconstruct(w,manifest):
            return {"recommendations":[{"persona":"ACCESS_SWITCH","module":"roles","identity":manifest["selections"][0]["id"],
                "destination_prerequisites":{"references":[]}}],"validation":{"uncertain_recipient_pairs":0}}
        with patch("aruba_central.config_app.Workspace",return_value=workspace),patch("aruba_central.config_app.audit_files",return_value=[SimpleNamespace(name="snapshot")]),patch("aruba_central.live_plan_evidence.reconstruct_selection",side_effect=reconstruct),patch("aruba_central.live_plan_evidence.snapshot_binding",return_value="binding"):
            chosen=automatic_vlan_preflight_selection("directory",any_family=True,choose=lambda plans:1)[-1]
            self.assertEqual(chosen["recommendations"][0]["identity"],"b")
            with self.assertRaises(PreflightBlocked) as blocked:
                automatic_vlan_preflight_selection("directory",any_family=True,choose=lambda plans:None)
            report=anonymous_blocked("operator_selection",blocked.exception)
            self.assertEqual(report["reason"],"operator_selection_cancelled")
            self.assertEqual(report["get_attempts"],0)
            self.assertEqual(report["selection_counts"]["eligible_candidates"],2)

    def test_partial_assignment_comparison_does_not_infer_absence_or_resolve_conflicts(self):
        import json
        from aruba_central.live_plan_evidence import positive_assignment_comparison,anonymous_preflight
        def row(i,body):
            return {"scope-id":"PRIVATE","device-function":"ACCESS_SWITCH","profile-type":"roles",
                    "profile-instance":i,"body":body}
        a=row("a",1);b=row("b",1);c=row("c",1);d=row("d",1)
        result=positive_assignment_comparison({"rows":[a,b,c,d, row("d",2),{}]},
            {"rows":[a,row("b",2),d,row("e",1)]},{("ACCESS_SWITCH","roles")})
        self.assertEqual(result["shared_identities"],3)
        self.assertEqual(result["equal_bodies"],1)
        self.assertEqual(result["different_bodies"],1)
        self.assertEqual(result["conflicting_baseline_identities"],1)
        self.assertEqual(result["baseline_only_observations"],1)
        self.assertEqual(result["fresh_only_observations"],1)
        self.assertEqual(result["invalid_baseline_records"],1)
        self.assertFalse(result["absence_verified"])
        report=anonymous_preflight({"status":"review_required","assignment_state":"collection_unqualified",
            "get_attempts":1,"budget_exhausted":False,"positive_assignment_comparison":{**result,"private":"PRIVATE"}})
        self.assertEqual(report["positive_assignment_comparison"]["different_bodies"],1)
        self.assertNotIn("PRIVATE",json.dumps(report))


    def test_literal_scope_metadata_changes_are_not_hidden_by_unresolved_membership(self):
        from copy import deepcopy
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"device","metadata":{"serialNumber":"S","model":"6100"}}]
        for field,value in (("collectionId",None),("firmwareVersion","new"),("model","6200")):
            after=deepcopy(scopes)
            after[1]["metadata"][field]=value
            self.assertNotEqual(scope_signature(scopes),scope_signature(after))

    def test_malformed_counted_collection_does_not_qualify(self):
        for profiles in ([],{"a":None},{"":{}},{1:{}}):
            view={"status":"list_parsed","count_confirmed":True,"profiles":profiles}
            self.assertEqual(compare_read(view,view),"collection_unqualified")
            from aruba_central.live_plan_evidence import collection_state
            self.assertEqual(collection_state(view),"schema_unresolved")

    def test_duplicate_and_unbound_fresh_observations_rejected(self):
        from aruba_central.live_plan_evidence import postchange_review,normalized_view
        from test_consolidation import fixture
        bundle=fixture()
        scopes=bundle["results"]["ACCESS_SWITCH"]["scopes"]
        for scope in scopes:
            if scope["kind"]=="device":
                scope["metadata"]={"serialNumber":scope["id"]}
        row={"persona":"ACCESS_SWITCH","scope":"3","module":"layer2-vlan","side":"local",
             "fresh":normalized_view({"status":"list_parsed","count_confirmed":True,"profiles":{}})}
        report={"selection_manifest":{},"scope_signatures":{"ACCESS_SWITCH":scope_signature(scopes)},
                "observations":[row,dict(row)],"fresh_assignments":[],"fresh_assignment_qualified":True,
                "budget_exhausted":False}
        with self.assertRaisesRegex(ValueError,"Duplicate fresh"):
            postchange_review(bundle,{"selection_manifest":{},"recommendations":[]},report)
        report["observations"]=[{**row,"scope":"999"}]
        with self.assertRaisesRegex(ValueError,"Unbound fresh"):
            postchange_review(bundle,{"selection_manifest":{},"recommendations":[]},report)
