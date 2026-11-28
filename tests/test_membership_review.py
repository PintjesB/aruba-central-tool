import json
import unittest
from aruba_central.membership_review import membership_review, anonymous_membership_review
from test_group_review import group_fixture


class MembershipReviewTests(unittest.TestCase):
    def fixture(self):
        bundle = group_fixture()
        groups = [s for s in bundle["results"]["ACCESS_SWITCH"]["scopes"] if s["kind"] == "group"]
        groups[0]["metadata"]["deviceCount"] = 2
        groups[1]["metadata"]["deviceCount"] = 3
        bundle["inventory"] = [{"inventory": {"scopeId": sid, "serialNumber": serial, "deviceGroupId": group}}
                               for sid, serial, group in [("3", "PRIVATE-1", 60), ("4", "PRIVATE-2", 70),
                                                          ("100", "PRIVATE-3", 60), ("5", "PRIVATE-4", 999)]]
        return bundle

    def test_counts_include_uncollected_functions_without_claiming_complete(self):
        bundle = self.fixture()
        review = membership_review(bundle)
        rows = {r["scope"]: r for r in review["rows"] if r["kind"] == "group"}
        self.assertEqual(rows["6"]["state"], "observed_count_matches")
        self.assertEqual(rows["6"]["observed"], 2)
        self.assertEqual(rows["6"]["captured_configuration_members"], 1)
        self.assertEqual(rows["7"]["state"], "observed_below_reported")
        self.assertEqual(rows["7"]["unknown_inventory_membership"], 1)
        self.assertFalse(review["complete"])
        self.assertFalse(review["safe_to_apply"])
        self.assertNotIn("PRIVATE", json.dumps(anonymous_membership_review(bundle)))

    def test_conflicting_and_duplicate_inventory_records_do_not_qualify(self):
        bundle = self.fixture()
        bundle["inventory"].append(bundle["inventory"][0])
        review = membership_review(bundle)
        self.assertEqual(review["unqualified_inventory_records"], 2)
        row = next(r for r in review["rows"] if r["scope"] == "6")
        self.assertEqual(row["observed"], 1)
        self.assertEqual(row["state"], "observed_below_reported")
        bundle["results"]["CAMPUS_AP"] = {"scopes": [
            {"id": "6", "kind": "group", "metadata": {"id": 61, "deviceCount": 2}}]}
        row = next(r for r in membership_review(bundle)["rows"] if r["scope"] == "6")
        self.assertEqual(row["state"], "scope_identity_conflict")
        self.assertIsNone(row["observed"])

    def test_missing_inventory_is_not_zero(self):
        bundle = self.fixture()
        del bundle["inventory"]
        review = membership_review(bundle)
        self.assertFalse(review["inventory_available"])
        self.assertTrue(all(row["observed"] is None for row in review["rows"]))
