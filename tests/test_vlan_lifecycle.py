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
