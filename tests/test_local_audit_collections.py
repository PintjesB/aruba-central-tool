import unittest,tempfile
from copy import deepcopy
from pathlib import Path
from aruba_central.local_audit_collections import save_collection,read_collection,list_collections,delete_collection
from aruba_central.audit_rule_collection_view import EXAMPLE

class LocalAuditCollectionsTests(unittest.TestCase):
    def test_save_reuse_and_reject_invalid_or_outside_paths(self):
        with tempfile.TemporaryDirectory() as d:
            doc=deepcopy(EXAMPLE)
            identity=save_collection(d,doc)
            self.assertEqual(read_collection(d,identity),doc)
            self.assertEqual(list_collections(d),[{"id":identity,"name":doc["name"],"rules":1}])
            with self.assertRaises(ValueError):read_collection(d,"../outside")
            doc["rules"][0]["operator"]="exec"
            with self.assertRaises(ValueError):save_collection(d,doc)
            delete_collection(d,identity)
            self.assertEqual(list_collections(d),[])
