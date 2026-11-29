import unittest
from copy import deepcopy
from aruba_central.destination_review import destination_changes
from aruba_central.plan_verification_view import prerequisite_change_detail

class TransitiveDestinationDriftTests(unittest.TestCase):
    def test_unchanged_direct_targets_do_not_hide_downstream_body_drift(self):
        edge={"persona":"ACCESS_SWITCH","scope":"1","source_module":"net-groups","source":"outer",
              "target_module":"net-groups","target":"inner","path":["exclude"],"depth":2,
              "status":"definition_observed","target_evidence":{"body":{"name":"inner","description":"before"}}}
        a={"references":[],"truncated":False,"transitive_prerequisites":{"rows":[edge]}}
        b=deepcopy(a)
        b["transitive_prerequisites"]["rows"][0]["target_evidence"]["body"]["description"]="after"
        diff=destination_changes(a,b)
        self.assertEqual(diff["total"],0)
        self.assertEqual(diff["downstream_total"],1)
        self.assertEqual(diff["downstream_changes"][0]["after_status"],"definition_observed (evidence changed)")
        html=prerequisite_change_detail(diff)
        self.assertIn("Downstream prerequisite changes",html)
        self.assertIn("net-groups / outer",html)
        self.assertIn("exclude",html)
        self.assertTrue(destination_changes(a,b,limit=0)["downstream_truncated"])
