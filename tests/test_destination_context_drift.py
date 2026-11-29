import unittest
from aruba_central.destination_review import destination_prerequisite_review,destination_changes

class DestinationContextDriftTests(unittest.TestCase):
    def test_no_reference_body_still_retains_exact_context_changes(self):
        bundle={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"device"},{"id":"2","kind":"device"}],"modules":{}}}}
        finding={"module":"roles","identity":"r","persona":"ACCESS_SWITCH","local":{"name":"r"}}
        a=destination_prerequisite_review(bundle,finding,None,{"known":[{"scope":"1"}],"unknown":[]})
        b=destination_prerequisite_review(bundle,finding,None,{"known":[],"unknown":[{"scope":"2"}]})
        self.assertEqual(a["references"],[])
        self.assertEqual(b["references"],[])
        self.assertEqual(a["contexts"],b["contexts"])
        changes=destination_changes(a,b,limit=1)
        self.assertEqual(changes["total"],0)
        self.assertEqual(changes["context_total"],2)
        self.assertTrue(changes["context_truncated"])
        self.assertEqual(changes["context_changes"][0]["before"]["roles"],["source_recipient"])
