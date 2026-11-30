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
