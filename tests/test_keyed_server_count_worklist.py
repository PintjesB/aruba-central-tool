import unittest
import json
import tempfile
from pathlib import Path
from aruba_central.central_tool import field_differences
from aruba_central.keyed_evidence_view import keyed_observations,server_count_category
from aruba_central.config_app import Workspace
from test_consolidation import fixture


class KeyedServerCountWorklistTests(unittest.TestCase):
    def test_exact_sole_difference_categories(self):
        def read(count,body):
            return {"status":"identity_observed","profile":body,
                    "differences":field_differences({**body,"servers-count":count},body)}
        for invalid_count in (-1, 4294967296, True):
            self.assertIsNone(server_count_category(read(invalid_count, {"servers": []})))
        data=fixture()
        reads={"consistent":read(1,{"servers":[{"name":"server"}]}),
               "unavailable":read(0,{}),"mismatch":read(2,{"servers":[]})}
        data["keyed_profile_details"]={"profiles":{"Library":{"":{"server-groups":{
            key:{"library":value} for key,value in reads.items()}}}}}
        from aruba_central.keyed_evidence_view import server_count_summary
        self.assertEqual(server_count_summary(data), {
            "server_count_consistent_omission": 1, "server_count_list_unavailable": 1,
            "server_count_mismatch": 1})
        categories={r["identity"]:r["category"] for r in keyed_observations(data)}
        self.assertEqual(categories,{"consistent":"server_count_consistent_omission",
            "unavailable":"server_count_list_unavailable","mismatch":"server_count_mismatch"})
        self.assertIsNone(server_count_category({**reads["consistent"],"differences":
            reads["consistent"]["differences"]+field_differences({"name":"a"},{"name":"b"})}))
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-test.json"
            (Path(directory)/name).write_text(json.dumps(data))
            workspace=Workspace(directory)
            base={"snapshot":name,"mode":"keyed"}
            self.assertIn("3 matching observations",workspace.assessment(base))
            self.assertIn("3 matching observations",workspace.assessment({**base,"category":"different"}))
            html=workspace.assessment({**base,"category":"server_count_consistent_omission"})
            self.assertIn("1 matching observations",html)
            self.assertIn("Count-consistent server-group omission",html)
            overview=workspace.assessment({"snapshot":name})
            self.assertIn("Server-group individual API discrepancies",overview)
            self.assertIn("module=server-groups",overview)
            self.assertIn("category=server_count_consistent_omission",overview)
            self.assertIn("category=server_count_list_unavailable",overview)
            self.assertIn("category=server_count_mismatch",overview)
