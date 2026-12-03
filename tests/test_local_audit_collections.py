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


    def test_symlinks_and_oversized_utf8_documents_are_rejected(self):
        from aruba_central.local_audit_collections import path_for
        with tempfile.TemporaryDirectory() as d:
            identity="a"*32
            target=Path(d)/"outside"
            target.write_text("{}")
            try:path_for(d,identity).symlink_to(target)
            except OSError:self.skipTest("Symlinks unavailable")
            with self.assertRaises(ValueError):read_collection(d,identity)
            with self.assertRaises(ValueError):delete_collection(d,identity)
            self.assertTrue(target.exists())
            doc=deepcopy(EXAMPLE)
            doc["rules"]=[{**doc["rules"][0],"name":"Rule"+str(i),"expected":"é"*600} for i in range(20)]
            with self.assertRaises(ValueError):save_collection(d,doc)


    def test_saved_definition_can_be_exported_without_result_rows(self):
        import json
        from test_consolidation import fixture
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(fixture()))
            identity=save_collection(d,deepcopy(EXAMPLE))
            html=Workspace(d).assessment({"snapshot":name,"mode":"audit-collections","collection_id":identity})
            self.assertIn("private-audit-rule-collection",html)
            self.assertIn("Edit a copy",html)
            editor=Workspace(d).assessment({"snapshot":name,"mode":"audit-collections","collection_id":identity,"collection_task":"edit"})
            self.assertIn('id="audit-collection-file"',editor)
            self.assertNotIn('id="audit-rule-results"',editor)
            self.assertIn("private-audit-collection-result",html)
