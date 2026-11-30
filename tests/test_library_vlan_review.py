import unittest
from aruba_central.library_vlan_review import library_source_review
from test_vlan_change import state,BODY
class LibrarySourceReviewTests(unittest.TestCase):
    def test_existing_library_never_authorizes_source_cleanup(self):
        s=state("promote")
        s["library"]["100"]=BODY.copy()
        report=library_source_review(s,["3","4"],BODY,reuse=True)
        self.assertEqual(report["status"],"baseline_qualified_lab_required")
        self.assertFalse(report["safe_to_apply"])
        self.assertFalse(report["coexistence_verified"])
        s["assignments"].append(["3","ACCESS_SWITCH","layer2-vlan","100"])
        self.assertEqual(library_source_review(s,["3","4"],BODY,reuse=True)["sources"][0]["reasons"],["existing_direct_assignment"])
    def test_dangling_cross_function_assignment_blocks_creation(self):
        s=state("promote")
        s["assignments"].append(["99","AGG_SWITCH","layer2-vlan","100"])
        result=library_source_review(s,["3","4"],BODY,reuse=False)
        self.assertIn("dangling_assignment_observed",result["reasons"])
        self.assertEqual(result["status"],"review_required")
