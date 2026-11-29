import unittest
from test_consolidation import fixture
from aruba_central.consolidation import profile_recommendations
from aruba_central.placement_optimizer import placement_optimizer

class PlacementOptimizerTests(unittest.TestCase):
    def test_review_choices_do_not_authorize_or_combine_changes(self):
        data=fixture()
        result=placement_optimizer(data,profile_recommendations(data))
        row=next(r for r in result["rows"] if r["identity"]=="20")
        self.assertTrue(row["options"])
        self.assertTrue(any(o["kind"]=="library" for o in row["options"]))
        self.assertEqual(row["options"][0]["conditional_reduction"],1)
        self.assertFalse(result["safe_to_apply"])
        with self.assertRaises(ValueError):placement_optimizer(data,[],objective="unknown")
