import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.wireless_fleet_review import ssid_fleet
from aruba_central.config_app import Workspace
from test_wireless_review import fixture


class WirelessFleetReviewTests(unittest.TestCase):
    def test_exact_bodies_and_absence_stay_distinct(self):
        bundle = fixture()
        entry = bundle["results"]["CAMPUS_AP"]
        entry["scopes"].extend([{"id":"3","kind":"device","name":"AP3"},{"id":"4","kind":"device","name":"AP4"}])
        entry["modules"]["wlan-ssids"]["scope_results"].append({"scope":"4","effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":{}}})
        result = ssid_fleet(bundle,"CAMPUS_AP","Office")
        self.assertEqual(len(result["groups"]),2)
        rows = {r["device"]:r for r in result["rows"]}
        self.assertEqual(rows["1"]["effective"],"observed")
        self.assertEqual(rows["3"]["effective"],"unqualified")
        self.assertEqual(rows["4"]["effective"],"count_confirmed_absent")
        self.assertIsNone(rows["3"]["group"])
        self.assertFalse(result["safe_to_apply"])
        with self.assertRaises(ValueError):
            ssid_fleet(bundle,"CAMPUS_AP","Unknown")

    def test_duplicate_collection_does_not_create_qualified_variant(self):
        bundle = fixture()
        records = bundle["results"]["CAMPUS_AP"]["modules"]["wlan-ssids"]["scope_results"]
        records.append(records[0])
        result = ssid_fleet(bundle,"CAMPUS_AP","Office")
        self.assertEqual(result["rows"][0]["effective"],"ambiguous_collection")
        self.assertEqual(len(result["groups"]),1)

    def test_view_exposes_exact_identity_and_variant_details(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            html = Workspace(directory).scopes({"snapshot":name,"mode":"wireless","persona":"CAMPUS_AP","fleet_identity":"Office"})
            self.assertIn("SSID consistency across access points",html)
            self.assertIn("different configs",html)
            self.assertIn("Effective body variants",html)
            self.assertIn("Variant 2",html)
            self.assertIn("Review AP evidence",html)

    def test_exact_ssid_navigation_does_not_invent_missing_device_profiles(self):
        bundle = fixture()
        entry = bundle["results"]["CAMPUS_AP"]
        entry["scopes"].append({"id":"3","kind":"device","name":"Unknown"})
        report = ssid_fleet(bundle,"CAMPUS_AP","Office")
        self.assertEqual([r["detail_observed"] for r in report["rows"]],[True,True,False])
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            w = Workspace(directory)
            html = w.scopes({"snapshot":name,"mode":"wireless","persona":"CAMPUS_AP","fleet_identity":"Office"})
            self.assertEqual(html.count("identity=Office#wireless-detail"),2)
            detail = w.scopes({"snapshot":name,"mode":"wireless","persona":"CAMPUS_AP","device":"1","identity":"Office"})
            self.assertIn("Compare this SSID across access points",detail)
            self.assertIn("fleet_identity=Office",detail)

    def test_variant_groups_precede_individual_device_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            html=Workspace(directory).scopes({"snapshot":name,"mode":"wireless","persona":"CAMPUS_AP","fleet_identity":"Office"})
            self.assertIn("Observed configuration groups",html)
            self.assertIn('<details class="fleet-device-evidence" open>',html)
            self.assertLess(html.index("Observed configuration groups"),html.index("Individual device evidence"))
            self.assertIn("Review AP evidence",html)

