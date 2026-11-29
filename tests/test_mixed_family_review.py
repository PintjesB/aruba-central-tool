import unittest
from aruba_central.mixed_family_review import mixed_family_relationships

class MixedFamilyReviewTests(unittest.TestCase):
    def test_family_partition_equality_does_not_claim_whole_group_equality(self):
        def body(*addresses):
            return {"netdestination-type":"IPV4_IPV6_MIXED","items":[{"index":i,"type":"HOST","address":a} for i,a in enumerate(addresses)]}
        definitions={"a":body("192.0.2.1","::1"),"b":body("192.0.2.1","::2"),"c":body("0.0.0.1")}
        report=mixed_family_relationships(definitions)
        self.assertEqual([(r["left"],r["right"],r["family"],r["relationship"]) for r in report["pairs"]],
                         [("a","b",4,"equal_family_partition")])
        self.assertFalse(report["whole_group_equivalence_verified"])
        self.assertTrue(mixed_family_relationships(definitions,limit=0)["truncated"])
        definitions["b"]["items"].append({"index":2,"type":"UNKNOWN"})
        self.assertFalse(mixed_family_relationships(definitions)["pairs"])
