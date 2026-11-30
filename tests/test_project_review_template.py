import unittest
from unittest.mock import Mock,patch
from aruba_central.project_review_template import project_template,rebind_project_template

class PortableProjectReviewTests(unittest.TestCase):
    def test_template_removes_customer_ids_and_rebinds_only_explicit_review_intent(self):
        def proposal(identity):
            return {"id":identity,"identity":"PRIVATE-PROFILE","persona":"ACCESS_SWITCH","module":"layer2-vlan",
                    "action":"promote_local","selected_destination":{"kind":"site","scope":"PRIVATE-SCOPE"},
                    "local":{"name":"PRIVATE-BODY"}}
        workspace=Mock()
        original={"recommendations":[proposal("PRIVATE-ORIGINAL")]}
        with patch("aruba_central.project_review_template.reconstruct_selection",return_value=original):
            template=project_template(workspace,{})
        self.assertNotIn("PRIVATE",str(template))
        manifest={"schema":1,"kind":"consolidation_selection","snapshot":"target",
                  "snapshot_binding":"new-binding","selections":[{"id":"new","destination":"3"}]}
        plan={"recommendations":[proposal("new")],"selection_manifest":manifest,"validation":{"review_export_gates_passed":True}}
        mapping=[{"slot":1,"id":"new","destination":"3"}]
        with patch("aruba_central.project_review_template.snapshot_binding",return_value="new-binding"),patch("aruba_central.project_review_template.reconstruct_selection",return_value=plan) as reconstruct:
            result=rebind_project_template(workspace,"target",template,mapping)
            self.assertEqual(result["selection_manifest"],manifest)
            reconstruct.assert_called_once_with(workspace,manifest)
            self.assertFalse(result["configuration_equivalence_verified"])
            self.assertFalse(result["safe_to_apply"])
            with self.assertRaises(ValueError):rebind_project_template(workspace,"target",template,[])
            with self.assertRaises(ValueError):rebind_project_template(workspace,"target",template,mapping,expected_binding="stale")
            plan["recommendations"][0]["selected_destination"]["kind"]="global"
            with self.assertRaises(ValueError):rebind_project_template(workspace,"target",template,mapping)

    def test_candidate_options_require_matching_action_and_placement(self):
        from aruba_central.project_review_template import template_candidate_options
        template={"schema":1,"kind":"portable_review_template","slots":[{"slot":1,"persona":"ACCESS_SWITCH",
            "module":"layer2-vlan","action":"promote_local","placement":"site"}]}
        f={"id":"a","identity":"20","persona":"ACCESS_SWITCH","module":"layer2-vlan","action":"promote_local",
           "preview_selectable":True,"placement_options":[{"scope":"2","kind":"site","name":"Site"},{"scope":"1","kind":"global"}]}
        result=template_candidate_options(template,[f,{**f,"id":"blocked","preview_selectable":False},
             {**f,"id":"conflict","blocked_destinations":[{"destination":"2"}]}])
        self.assertEqual([(o["id"],o["destination"]) for o in result[0]["options"]],[("a","2")])
        self.assertFalse(result[0]["truncated"])

    def test_browser_mapping_preview_and_save_are_separate(self):
        from aruba_central.engineering_projects_view import portable_template_view
        template={"schema":1,"kind":"portable_review_template","slots":[{"slot":1,"persona":"ACCESS_SWITCH",
            "module":"layer2-vlan","action":"promote_local","placement":"site"}]}
        f={"id":"a","identity":"20","persona":"ACCESS_SWITCH","module":"layer2-vlan","action":"promote_local",
           "preview_selectable":True,"placement_options":[{"scope":"2","kind":"site","name":"Site"}]}
        workspace=Mock(token="test",csrf="token")
        workspace.nav.return_value=""
        workspace.consolidation_snapshot.return_value=[f]
        with patch("aruba_central.review_dispositions.snapshot_binding",return_value="binding"):
            html=portable_template_view(workspace,"target",template)
        self.assertIn('name="binding" value="binding"',html)
        self.assertIn('name="slot_1"',html)
        self.assertIn("Validate mapped selection",html)
        self.assertNotIn("Save separate target project",html)
        mapping=[{"slot":1,"id":"a","destination":"2"}]
        report={"selection_manifest":{"snapshot":"target"},"validation":{"review_export_gates_passed":True}}
        with patch("aruba_central.project_review_template.rebind_project_template",return_value=report) as rebind:
            html=portable_template_view(workspace,"target",template,mappings=mapping,expected_binding="binding")
            rebind.assert_called_once_with(workspace,"target",template,mapping,expected_binding="binding")
            self.assertIn("Save separate target project",html)
            self.assertIn('/test/save-project',html)
