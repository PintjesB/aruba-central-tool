import copy
import unittest
from unittest.mock import patch

from aruba_central.advanced_review import advanced_analysis, effective_views


class EngineeringViewIndexTests(unittest.TestCase):
    def test_one_view_index_per_persona(self):
        bundle = {"results": {
            "ACCESS_SWITCH": {"scopes": [], "modules": {}},
            "CORE_SWITCH": {"scopes": [], "modules": {}},
        }, "keyed_profile_details": {"profiles": {"ACCESS_SWITCH": {}, "CORE_SWITCH": {}}}}
        before = copy.deepcopy(bundle)
        with patch("aruba_central.advanced_review.effective_views", wraps=effective_views) as index:
            result = advanced_analysis(bundle)
            self.assertEqual(index.call_count, 2)
        self.assertEqual(result["references"], [])
        self.assertEqual(bundle, before)
        self.assertFalse(result["safe_to_apply"])

    def test_task_catalog_covers_every_workbench_exactly_once(self):
        from collections import Counter
        from aruba_central.workspace_catalog import WORKBENCHES, QUICK_WORKBENCHES, TOOL_GROUPS
        expected = Counter(entry[1] for entry in (*WORKBENCHES,*QUICK_WORKBENCHES))
        actual = Counter(label for _, labels in TOOL_GROUPS for label in labels)
        self.assertEqual(actual, expected)
        self.assertTrue(all(n == 1 for n in actual.values()))

    def test_scope_precedence_conflict_view_does_not_depend_on_policy_sequence(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            workspace=Workspace(directory)
            data={"references":[],"shadowed":[],"port_groups":[],"library_duplicates":[],
                  "precedence_conflicts":[{"device":"Switch A","module":"roles","identity":"test",
                    "conflicting_scope_name":"Global","persona":"ACCESS_SWITCH","scope":"2"}]}
            with patch.object(workspace,"advanced_snapshot",return_value=data), \
                 patch.object(workspace,"policy_snapshot",return_value=[]):
                html=workspace.advanced({"snapshot":name,"workflow":"shadow"})
            self.assertIn("Contradictory scope evidence",html)
            self.assertIn("Trace source",html)
            self.assertNotIn("Distinct Library-only policy candidates",html)

