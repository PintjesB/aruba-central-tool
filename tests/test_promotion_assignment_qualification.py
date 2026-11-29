import unittest
from aruba_central.promotion_verification import assignment_observation

class PromotionAssignmentQualificationTests(unittest.TestCase):
    def test_observed_inventory_does_not_override_contradictory_read(self):
        persona,scope,module,identity="ACCESS_SWITCH","3","roles","r"
        selector={"scope-id":scope,"device-function":persona,"profile-type":module,"profile-instance":identity}
        view={"status":"response_received"}
        assignments={(persona,scope)}
        def check(bundle,view):
            return assignment_observation(bundle,view,assignments,persona,scope,module,identity)
        self.assertTrue(check({},view)["observed"])
        bundle={"keyed_assignment_details":{"records":[{"selector":selector,"status":"identity_observed","body_matches_inventory":False}]}}
        row=check(bundle,view)
        self.assertTrue(row["inventory_observed"])
        self.assertFalse(row["observed"])
        self.assertEqual(row["qualification"],"contradictory_read")
        self.assertFalse(check({},{"status":"response_received","scope_reads":{persona:{scope:{"status":"tenant_scope_disagreement"}}}})["observed"])
