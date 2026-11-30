import unittest
from unittest.mock import Mock,patch
from copy import deepcopy
from aruba_central.targeted_device_review import targeted_review,ReadBudget
from test_consolidation import fixture

class TargetedReviewTests(unittest.TestCase):
    def test_exact_device_refresh_keeps_missing_evidence_separate(self):
        bundle=fixture()
        bundle["region"]="https://de2.api.central.arubanetworks.com"
        scope=bundle["results"]["ACCESS_SWITCH"]["scopes"][2]
        scope["metadata"]={"serialNumber":"PRIVATE-A"}
        client=Mock(base=bundle["region"])
        current=deepcopy(bundle["results"])
        discover=Mock(return_value=current)
        fresh={"status":"list_parsed","count_confirmed":True,"profiles":{"20":{"vlan":20,"name":"Different"}}}
        with patch("aruba_central.targeted_device_review.read_module_view",side_effect=[fresh,fresh]) as read,patch("aruba_central.targeted_device_review.recover_local_view",return_value=fresh):
            result=targeted_review(client,bundle,"ACCESS_SWITCH","3",["layer2-vlan"],discover=discover)
            self.assertEqual(read.call_count,2)
            self.assertEqual(result["records"][0]["effective"]["counts"]["changed"],1)
            self.assertFalse(result["complete_snapshot"])
            self.assertEqual(result["central_mutations"],0)
            client.change.assert_not_called()
            current["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"serialNumber":"PRIVATE-B"}
            with self.assertRaises(ValueError):targeted_review(client,bundle,"ACCESS_SWITCH","3",["layer2-vlan"],discover=discover)
            self.assertEqual(read.call_count,2)

    def test_budget_prevents_additional_gets(self):
        client=Mock(base="https://example")
        reader=ReadBudget(client,1)
        reader.get("/one")
        with self.assertRaises(RuntimeError):reader.get("/two")
        self.assertTrue(reader.exhausted)
        client.get.assert_called_once_with("/one")


    def test_wireless_refresh_accepts_applicable_wlan_family(self):
        from aruba_central.targeted_device_review import MODULES
        from aruba_central.central_tool import CONFIG_MODULES
        self.assertIn("wlan-ssids",MODULES)
        self.assertIn("CAMPUS_AP",CONFIG_MODULES["wlan-ssids"][1])
        self.assertIn("server-groups",MODULES)
