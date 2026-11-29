import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.network_group_workbench import network_group_workbench
from aruba_central.config_app import Workspace
from test_consolidation import fixture

class NetworkGroupWorkbenchTests(unittest.TestCase):
    def test_unreferenced_definitions_and_literal_exclusions(self):
        bundle=fixture()
        flags={"netdestination-type":"IPV4_ONLY","invert":False,"preemptive-failover":False}
        profiles={"outer":{**flags,"exclude":"inner","items":[{"index":1,"type":"NETWORK","prefix":"192.0.2.0/24"}]},
                  "inner":{**flags,"items":[{"index":1,"type":"HOST","address":"192.0.2.1"}]}}
        bundle["library"]["modules"]["net-groups"]={"status":"list_parsed","count_confirmed":True,"profiles":profiles}
        report=network_group_workbench(bundle)
        self.assertEqual(len(report["definitions"]),2)
        self.assertEqual(len(report["unions"]["pairs"]),1)
        self.assertEqual(report["exclusions"]["rows"][0]["remaining_address_count"],"255")
        self.assertFalse(report["safe_to_apply"])
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            workspace=Workspace(directory)
            self.assertIn("Review address group relationships",workspace.library({"snapshot":name,"module":"net-groups"}))
            html=workspace.library({"snapshot":name,"mode":"network-groups"})
            self.assertIn("Literal address union relationships",html)
            self.assertIn("Trace consumers",html)
        bundle["keyed_profile_details"]={"profiles":{"Library":{"":{"net-groups":{"inner":{"library":{"status":"identity_observed","profile":{"name":"Contradictory"}}}}}}}}
        report=network_group_workbench(bundle)
        self.assertFalse(report["unions"]["pairs"])
        self.assertFalse(report["exclusions"]["rows"])


    def test_nested_chains_and_boundaries_remain_unqualified(self):
        bundle=fixture()
        profiles={"a":{"exclude":"b"},"b":{"exclude":"c"},"c":{"exclude":"a"},"missing":{"exclude":"absent"}}
        bundle["library"]["modules"]["net-groups"]={"status":"list_parsed","count_confirmed":True,"profiles":profiles}
        result=network_group_workbench(bundle)
        rows={r["identity"]:r["exclusion_chain"] for r in result["definitions"]}
        self.assertEqual(rows["a"],{"status":"exclusion_cycle","identities":["a","b","c"],"boundary":"a"})
        self.assertEqual(rows["missing"]["status"],"target_not_observed")
        self.assertFalse(result["exclusions"]["rows"])
        bundle["library"]["modules"]["net-groups"]["count_confirmed"]=False
        rows={r["identity"]:r["exclusion_chain"] for r in network_group_workbench(bundle)["definitions"]}
        self.assertEqual(rows["missing"]["status"],"target_unqualified")
