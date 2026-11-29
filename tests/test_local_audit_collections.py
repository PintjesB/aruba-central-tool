import tempfile,unittest
from pathlib import Path
from aruba_central.local_audit_collections import save_collection,read_collection,list_collections,delete_collection
from aruba_central.audit_rule_collection_view import EXAMPLE

class LocalAuditCollectionsTests(unittest.TestCase):
    def test_roundtrip_is_private_and_reusable(self):
        with tempfile.TemporaryDirectory() as d:
            identity=save_collection(d,EXAMPLE)
            self.assertEqual(read_collection(d,identity),EXAMPLE)
            self.assertEqual(list_collections(d),[{"id":identity,"name":EXAMPLE["name"],"rules":1}])
            with self.assertRaises(ValueError):read_collection(d,"../elsewhere")
            with self.assertRaises(ValueError):save_collection(d,{"schema":1})
            delete_collection(d,identity)
            self.assertEqual(list_collections(d),[])
    def test_symlinks_are_not_opened(self):
        with tempfile.TemporaryDirectory() as d:
            identity="a"*32
            target=Path(d)/"other"
            target.write_text("{}")
            try:(Path(d)/("audit-rules-"+identity+".json")).symlink_to(target)
            except OSError:self.skipTest("Symlinks unavailable")
            with self.assertRaises(ValueError):read_collection(d,identity)
            with self.assertRaises(ValueError):delete_collection(d,identity)
            self.assertTrue(target.exists())
