import unittest
from aruba_central.advanced_review import library_usage, preferred_duplicate

class LibraryUsageScopeQualificationTests(unittest.TestCase):
    def test_duplicate_scope_is_one_unqualified_observation(self):
        body={"name":"one","@":{"aruba-annotation:object_type":"SHARED"}}
        view={"status":"list_parsed","count_confirmed":True,"profiles":{"one":body}}
        entry={"scopes":[{"id":"1","kind":"device","name":"A"},{"id":"1","kind":"device","name":"B"}],
               "modules":{"roles":{"scope_results":[{"scope":"1","effective_view":view}]}}}
        bundle={"results":{"ACCESS_SWITCH":entry},"library":{"modules":{"roles":view},"assignments":{"status":"response_received","rows":[]}}}
        usage=library_usage(bundle,"roles",["one"],[])["one"]
        self.assertEqual(usage["compared_devices"],0)
        self.assertFalse(usage["shared_devices"])
        self.assertEqual(len(usage["unknown_devices"]),1)
        self.assertEqual(usage["unknown_devices"][0]["visibility_reason"],"ambiguous_scope")
        self.assertFalse(usage["unknown_devices"][0]["count_confirmed"])
        self.assertIsNone(preferred_duplicate({"one":usage,"two":{**usage,"identity":"two","assignment_count":1}}))
