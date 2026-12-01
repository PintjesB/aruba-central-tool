import unittest
from test_consolidation import fixture
from aruba_central.vlan_lifecycle import vlan_lifecycle

class VLANLifecycleTests(unittest.TestCase):
    def test_svi_and_consumers_prevent_retirement_inference(self):
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][2]["effective_view"]["profiles"]["20"]["is-l3-vlan"]=True
        refs=[{"persona":"ACCESS_SWITCH","scope":"4","source_view":"effective","target_module":"layer2-vlan","target":"20"}]
        report=vlan_lifecycle(data,refs,"ACCESS_SWITCH","20")
        rows={r["scope"]:r for r in report["rows"]}
        self.assertEqual(rows["3"]["status"],"protected_svi")
        self.assertEqual(rows["4"]["status"],"references_observed")
        self.assertFalse(report["retirement_verified"])
        self.assertFalse(report["safe_to_apply"])

    def test_default_vlan_remains_protected(self):
        report=vlan_lifecycle(fixture(),[],"ACCESS_SWITCH","1")
        self.assertTrue(report["rows"])
        self.assertTrue(all(row["status"]=="protected_default_vlan" for row in report["rows"]))
        self.assertFalse(report["retirement_verified"])

    def test_scope_cohort_excludes_uncertain_membership(self):
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        report=vlan_lifecycle(data,[],"ACCESS_SWITCH","20",cohort="2")
        self.assertEqual([r["scope"] for r in report["rows"]],["3"])
        self.assertEqual(report["uncertain_membership"],2)
        self.assertFalse(report["retirement_verified"])


    def test_target_name_review_does_not_infer_provisioning_safety(self):
        from aruba_central.vlan_lifecycle import vlan_target_review
        lifecycle={"rows":[{"scope":"a","definition":{"state":"definition_observed","body":{"name":"Guest"}},"status":"protected_svi"},{"scope":"b","definition":{"state":"definition_observed","body":{"name":"Guest"}},"status":"references_observed"},{"scope":"c","definition":{"state":"count_confirmed_absence"},"status":"unqualified_usage"},{"scope":"d","definition":{"state":"unqualified"},"status":"unqualified_usage"}],"library":{"state":"definition_observed","body":{"name":"Other"}},"uncertain_membership":2}
        report=vlan_target_review(lifecycle,"20","Guest")
        self.assertEqual(report["counts"],{"protected_vlan_review":1,"literal_name_match":1,"definition_not_observed":1,"definition_unqualified":1})
        self.assertEqual(report["library_state"],"literal_name_difference")
        self.assertEqual(report["uncertain_membership"],2)
        self.assertFalse(report["safe_to_apply"])
        self.assertEqual(vlan_target_review(lifecycle,"1","Guest")["counts"],{"protected_vlan_review":4})

    def test_lifecycle_view_names_devices_and_prioritizes_protected_contexts(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        entry["modules"]["layer2-vlan"]["scope_results"][3]["effective_view"]["profiles"]["20"]["is-l3-vlan"]=True
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(data))
            html=Workspace(directory).scopes({"snapshot":name,"mode":"vlan-lifecycle","persona":"ACCESS_SWITCH","identity":"20"})
            self.assertIn("Protected SVI",html)
            self.assertIn("protected",html)
            self.assertIn("Scope ID",html)
            self.assertIn("Review a proposed VLAN name",html)
            self.assertIn("<strong>Switch B</strong>",html)
            self.assertIn("<strong>Switch A</strong>",html)
            self.assertLess(html.index("<strong>Switch B</strong>"),html.index("<strong>Switch A</strong>"))
            self.assertIn("<summary>Review shared definition</summary>",html)

