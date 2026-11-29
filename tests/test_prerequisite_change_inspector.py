import unittest
from aruba_central.plan_verification_view import prerequisite_change_detail

class PrerequisiteChangeInspectorTests(unittest.TestCase):
    def test_context_and_reference_changes_visible_independently(self):
        diff={"total":1,"rows":[{"persona":"ACCESS_SWITCH","scope":"1","target_module":"layer2-vlan",
            "target":None,"path":["switchport","allowed-vlans"],"before_status":"set_members_require_review",
            "after_status":"set_members_require_review (evidence changed)","before":[{"target_member_ranges":[[1,10]]}],"after":[]}],
            "context_total":1,"context_changes":[{"persona":"ACCESS_SWITCH","scope":"2","before":None,
            "after":{"roles":["uncertain_recipient"],"membership_known":False}}],
            "truncated":False,"context_truncated":True}
        html=prerequisite_change_detail(diff)
        for expected in ("switchport / allowed-vlans","1–10","1 changed context observations","Membership unverified","Review limit reached"):
            self.assertIn(expected,html)
