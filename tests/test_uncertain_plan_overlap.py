import json
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
from aruba_central.config_app import Workspace
from aruba_central.review_dispositions import snapshot_binding
from aruba_central.review_manifest import reconstruct_selection
from test_consolidation import fixture

class UncertainPlanOverlapTests(unittest.TestCase):
    def test_uncertain_touches_retained_as_separate_non_authorizing_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            bundle=w.reviewed_snapshot(name)
            first=deepcopy(next(f for f in w.consolidation_snapshot(bundle) if f["action"]=="promote_local"))
            second=deepcopy(first)
            first.update(action="reuse_library",sources=[{"scope":"unknown","kind":"group","name":"Unknown"}],fallbacks=[])
            second.update(id="second",action="reuse_library",sources=[{"scope":"3","kind":"device","name":"3"}],fallbacks=[])
            manifest={"schema":1,"kind":"consolidation_selection","snapshot":name,"snapshot_binding":snapshot_binding(w,name,bundle),
                      "selections":[{"id":f["id"],"destination":None} for f in (first,second)]}
            with patch.object(w,"consolidation_snapshot",return_value=[first,second]),patch.object(w,"advanced_snapshot",return_value={"references":[]}):
                plan=reconstruct_selection(w,manifest)
                self.assertEqual(plan["validation"]["possible_recipient_overlap_pairs"],1)
                self.assertEqual(plan["possible_recipient_overlap_pairs"],[sorted([first["id"],second["id"]])])
                self.assertFalse(plan["safe_to_apply"])
