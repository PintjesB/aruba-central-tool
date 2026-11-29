import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.access_fleet_view import fleet_rows
from aruba_central.config_app import Workspace
from test_routing_review import fixture as routing_fixture
from test_wireless_review import fixture as wireless_fixture


class AccessFleetTests(unittest.TestCase):
    def test_wireless_fleet_counts_missing_collection_without_claiming_fault(self):
        bundle = wireless_fixture()
        bundle["results"]["CAMPUS_AP"]["scopes"].append({"id":"3","kind":"device","name":"AP3"})
        rows = {r["device"]:r for r in fleet_rows(bundle,"CAMPUS_AP","wireless")}
        self.assertEqual(len(rows),3)
        self.assertEqual(rows["1"]["profiles"],1)
        self.assertEqual(rows["3"]["profiles"],0)
        self.assertEqual(rows["3"]["profile_gaps"],0)
        self.assertEqual(rows["3"]["collection_gaps"],1)

    def test_routing_fleet_respects_profile_family(self):
        rows = fleet_rows(routing_fixture(),"ACCESS_SWITCH","routing","bgp")
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["differences"],1)
        self.assertEqual(rows[0]["profiles"],1)
        self.assertEqual(rows[0]["collection_total"],1)
        self.assertEqual(rows[0]["collection_gaps"],0)

    def test_fleet_views_include_device_drilldown(self):
        for mode, persona, bundle in (("routing","ACCESS_SWITCH",routing_fixture()),
                                      ("wireless","CAMPUS_AP",wireless_fixture())):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                name="config-audit-example.json"
                (Path(directory)/name).write_text(json.dumps(bundle))
                html=Workspace(directory).scopes({"snapshot":name,"mode":mode,"persona":persona})
                self.assertIn("Fleet configuration evidence",html)
                self.assertIn("Review device evidence",html)
                self.assertIn("Unqualified collections",html)
                self.assertIn("device=1",html)

    def test_profile_filters_do_not_hide_devices_or_collection_gaps(self):
        bundle = wireless_fixture()
        bundle["results"]["CAMPUS_AP"]["scopes"].append({"id":"3","kind":"device","name":"AP3"})
        rows = {r["device"]:r for r in fleet_rows(bundle,"CAMPUS_AP","wireless",query={"body_comparison":"different_body"})}
        self.assertEqual(len(rows),3)
        self.assertEqual(rows["1"]["profiles"],0)
        self.assertEqual(rows["1"]["total_profiles"],1)
        self.assertEqual(rows["3"]["collection_gaps"],1)
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            html=Workspace(directory).scopes({"snapshot":name,"mode":"wireless","persona":"CAMPUS_AP","body_comparison":"different_body"})
            self.assertIn("Matching / total profiles",html)
            self.assertIn("body_comparison=different_body",html)
