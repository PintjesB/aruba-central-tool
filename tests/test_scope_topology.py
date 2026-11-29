import unittest,json,tempfile
from pathlib import Path
from test_consolidation import fixture
from aruba_central.scope_topology import scope_topology
from aruba_central.config_app import Workspace

class ScopeTopologyTests(unittest.TestCase):
    def test_scope_focus_retains_known_and_unknown_membership(self):
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        entry["scopes"][2]["metadata"]={"siteId":2}
        result=scope_topology(data,"ACCESS_SWITCH",selected="3")
        self.assertEqual({n["id"] for n in result["nodes"]},{"1","2","3"})
        self.assertEqual(result["counts"],{"observed_membership":2,"unverified":2})
        entry["scopes"].append({"id":"2","kind":"site","name":"Duplicate"})
        result=scope_topology(data,"ACCESS_SWITCH",selected="3")
        self.assertIsNone(next(r for r in result["edges"] if r["kind"]=="site")["target"])
        with tempfile.TemporaryDirectory() as d:
            name="config-audit-test.json"
            (Path(d)/name).write_text(json.dumps(data))
            html=Workspace(d).scopes({"snapshot":name,"mode":"topology","persona":"ACCESS_SWITCH"})
            self.assertIn("Configuration topology",html)
            self.assertIn("Membership evidence",html)

    def test_focused_ancestor_reports_uncertain_recipients(self):
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        result=scope_topology(data,"ACCESS_SWITCH",selected="2")
        self.assertEqual([d["id"] for d in result["cohort"]["known"]],["3"])
        self.assertEqual(len(result["cohort"]["uncertain"]),2)
        self.assertFalse(result["safe_to_apply"])
