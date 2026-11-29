import unittest
import json
from aruba_central.library_object_qualification import anonymous_library_object_qualification
from aruba_central.assessment_review import explicit_predicate_counts

class LibraryObjectQualificationTests(unittest.TestCase):
    def test_private_values_never_leave_library_qualification(self):
        def view(profiles):
            return {"status":"list_parsed","profiles":profiles,"count_confirmed":True}
        def body(address):
            return {"netdestination-type":"IPV4_IPV6_MIXED","items":[{"index":1,"type":"HOST","address":address}]}
        bundle={"library":{"modules":{"net-services":view({"private-a":{"protocol":47},"private-b":{"protocol":47}}),
            "net-groups":view({"private-c":body("192.0.2.1"),"private-d":body("192.0.2.1")})}}}
        report=anonymous_library_object_qualification(bundle)
        self.assertEqual(report["services"]["protocol_relationships"],1)
        self.assertEqual(report["network_groups"]["mixed_partition_relationships"],{"equal_family_partition":1})
        self.assertNotIn("private",json.dumps(report))
        self.assertNotIn("192.0.2",json.dumps(report))
        self.assertFalse(report["safe_to_apply"])

    def test_sequence_coverage_captures_and_previews_are_separate(self):
        preview={"references":[],"combined_cross_policy_coverage":{"findings":[{"private":"private"}],"truncated":True}}
        report=explicit_predicate_counts([], [{"references":[],"library_preview":preview}])
        self.assertEqual(report["captured_sequence"]["combined_coverage_candidates"],0)
        self.assertEqual(report["library_sequence_preview"]["combined_coverage_candidates"],1)
        self.assertEqual(report["library_sequence_preview"]["combined_coverage_truncated_captures"],1)
        self.assertNotIn("private",json.dumps(report))
