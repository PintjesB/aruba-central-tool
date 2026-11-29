import json
import unittest
from aruba_central.access_routing_qualification import aggregate_access_routing
from aruba_central.advanced_review import advanced_analysis
from test_routing_review import fixture as routing_fixture
from test_wireless_review import fixture as wireless_fixture


class AccessRoutingQualificationTests(unittest.TestCase):
    def test_aggregate_contains_only_fixed_categories_and_counts(self):
        bundle = routing_fixture()
        bundle["results"].update(wireless_fixture()["results"])
        bundle["results"]["ACCESS_SWITCH"]["scopes"][0]["name"] = "PRIVATE-DEVICE"
        bundle["results"]["ACCESS_SWITCH"]["modules"]["ospfv2"] = {"scope_results": [
            {"scope": "1", "effective_view": {"status": "PRIVATE-STATE"}}]}
        result = aggregate_access_routing(bundle, advanced_analysis(bundle)["references"])
        self.assertEqual(result["routing"]["devices_reviewed"], 1)
        self.assertEqual(result["wireless"]["devices_reviewed"], 2)
        self.assertTrue(any(r["state"] == "count_confirmed_absent" for r in result["routing"]["vlan_associations"]))
        self.assertTrue(any(r["state"] == "other" for r in result["routing"]["collection_observations"]))
        self.assertTrue(result["wireless"]["reference_observations"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertNotIn("Office", json.dumps(result))
        self.assertNotIn("employee", json.dumps(result))
        self.assertFalse(result["routing"]["operational_behavior_verified"])
        self.assertFalse(result["wireless"]["safe_to_apply"])
