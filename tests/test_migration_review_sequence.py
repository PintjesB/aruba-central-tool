import unittest
from aruba_central.migration_review_sequence import migration_review_sequence

class MigrationReviewSequenceTests(unittest.TestCase):
    def test_preparation_then_reverse_cleanup_and_blocked_unknowns(self):
        def proposal(i):
            return {"id":i,"persona":"ACCESS_SWITCH","module":"roles","identity":i,"action":"promote_local",
                    "selected_destination":{"kind":"global","scope":"1"},"sources":[{"scope":"3","kind":"device"}],
                    "local":{"name":i},"recipient_evidence":{"known":[{"scope":"3"}],"unknown":[]},
                    "destination_prerequisites":{"truncated":False,"references":[]}}
        a,b=proposal("a"),proposal("b")
        plan={"selection_manifest":{},"recommendations":[a,b],"review_order":["a","b"],"cleanup_review_order":["b","a"],
              "validation":{"uncertain_recipient_pairs":0,"possible_recipient_overlap_pairs":0}}
        live={"selection_manifest":{},"status":"selected_collections_unchanged","budget_exhausted":False}
        result=migration_review_sequence(plan,live)
        self.assertEqual([s["proposal"] for s in result["stages"]],["a","b","b","a"])
        self.assertEqual(result["stages"][0]["state"],"operator_review_required")
        self.assertTrue(all(s["state"].startswith("blocked") for s in result["stages"][2:]))
        b["selected_destination"]["additional_devices"]=[{"scope":"4"}]
        self.assertIn("additional_recipients_require_review",migration_review_sequence(plan,live)["stages"][1]["reasons"])
        self.assertFalse(result["execution_authorized"])
        live["status"]="review_required"
        self.assertEqual(migration_review_sequence(plan,live)["stages"][0]["state"],"blocked")
