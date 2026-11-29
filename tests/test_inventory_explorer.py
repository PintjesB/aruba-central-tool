import copy
import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.inventory_explorer import inventory_rows
from test_consolidation import fixture


class InventoryExplorerTests(unittest.TestCase):
    def test_scope_and_read_qualification_distinguish_gaps(self):
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        entry["scopes"][2]["metadata"]={"siteId":"2"}
        rows=entry["modules"]["layer2-vlan"]["scope_results"]
        for side in ("local_view","effective_view"):
            rows[2][side]["count_confirmed"]=True
        rows[2]["effective_view"]["pagination_status"]="request_failed"
        rows.append(copy.deepcopy(rows[3]))
        entry["scopes"].append({"id":"6","kind":"device","name":"No reads"})
        result={r["scope"]:r for r in inventory_rows(data)}
        self.assertEqual(result["3"]["membership"]["site"]["scope"],"2")
        self.assertEqual(result["3"]["evidence"],"reviewable_not_counted")
        self.assertEqual(result["3"]["counted_pairs"],0)
        self.assertEqual(result["4"]["evidence"],"ambiguous")
        self.assertEqual(result["4"]["ambiguous_pairs"],1)
        self.assertEqual(result["5"]["evidence"],"review_gaps")
        self.assertEqual(result["6"]["evidence"],"not_collected")
        self.assertIsNone(result["6"]["membership"]["site"])

    def test_filtered_inventory_keeps_snapshot_and_exact_workbench_links(self):
        data=fixture()
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(data))
            w=Workspace(directory)
            html=w.scopes({"snapshot":name,"persona":"ACCESS_SWITCH","kind":"device","inventory_evidence":"review_gaps"})
            self.assertIn("Captured inventory",html)
            self.assertIn("Count-qualified pairs",html)
            self.assertIn('value="device" selected',html)
            self.assertIn("Review device groups",html)
            self.assertIn("device=5",html)
            self.assertNotIn("device=3",html)
            with self.assertRaises(ValueError):
                w.scopes({"snapshot":name,"inventory_evidence":"invalid"})
