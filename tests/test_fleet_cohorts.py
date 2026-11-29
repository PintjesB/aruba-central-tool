import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.fleet_cohorts import cohort_selection
from aruba_central.wireless_fleet_review import ssid_fleet
from test_wireless_review import fixture


def cohort_fixture():
    bundle = fixture()
    entry = bundle["results"]["CAMPUS_AP"]
    entry["scopes"][0]["metadata"] = {"siteId": 100, "deviceGroupId": 200}
    entry["scopes"][1]["metadata"] = {"siteId": 101}
    entry["scopes"].extend([
        {"id":"3","kind":"device","name":"Unknown"},
        {"id":"10","kind":"site","name":"Site A","metadata":{"id":100,"collectionId":300}},
        {"id":"11","kind":"site","name":"Site B","metadata":{"id":101}},
        {"id":"20","kind":"group","name":"Group A","metadata":{"id":200}},
        {"id":"30","kind":"collection","name":"Collection A","metadata":{"id":300}},
    ])
    return bundle


class FleetCohortTests(unittest.TestCase):
    def test_explicit_scope_aliases_and_unknown_membership(self):
        scopes = cohort_fixture()["results"]["CAMPUS_AP"]["scopes"]
        for selector, ids, excluded in (("site:10",{"1"},1),("group:20",{"1"},2),
                                        ("collection:30",{"1"},2),("group:unknown",{"2","3"},0)):
            with self.subTest(selector=selector):
                result = cohort_selection(scopes,selector)
                self.assertEqual({s["id"] for s in result["devices"]},ids)
                self.assertEqual(result["excluded_unknown"],excluded)
                self.assertEqual(result["total"],3)
                self.assertFalse(result["complete"])
        with self.assertRaises(ValueError):
            cohort_selection(scopes,"site:999")

    def test_duplicate_entity_alias_remains_unresolved(self):
        scopes = cohort_fixture()["results"]["CAMPUS_AP"]["scopes"]
        scopes.append({"id":"12","kind":"site","name":"Other","metadata":{"id":100}})
        result = cohort_selection(scopes,"site:10")
        self.assertEqual(result["devices"],[])
        self.assertEqual(result["excluded_unknown"],2)

    def test_ssid_comparison_uses_selected_population(self):
        bundle = cohort_fixture()
        result = ssid_fleet(bundle,"CAMPUS_AP","Office","site:10")
        self.assertEqual([r["device"] for r in result["rows"]],["1"])
        self.assertEqual(len(result["groups"]),1)
        self.assertEqual(result["cohort"]["excluded_unknown"],1)
        unknown = ssid_fleet(bundle,"CAMPUS_AP","Office","site:unknown")
        self.assertEqual(unknown["rows"][0]["effective"],"unqualified")
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            html = Workspace(directory).scopes({"snapshot":name,"mode":"wireless","persona":"CAMPUS_AP",
                                               "fleet_identity":"Office","fleet_cohort":"site:10"})
            self.assertIn("Membership cohort",html)
            self.assertIn("Unresolved membership excluded: 1",html)
            self.assertIn('value="site:10" selected',html)


    def test_ambiguous_device_cannot_qualify_fleet_variant_or_count(self):
        from aruba_central.access_fleet_view import fleet_rows
        from aruba_central.wireless_review import wireless_review
        bundle=cohort_fixture()
        scopes=bundle["results"]["CAMPUS_AP"]["scopes"]
        scopes.append({**scopes[0],"name":"Conflicting name"})
        for _ in range(2):
            report=ssid_fleet(bundle,"CAMPUS_AP","Office")
            row=next(r for r in report["rows"] if r["device"]=="1")
            self.assertEqual(row["effective"],"ambiguous_scope")
            self.assertIsNone(row["group"])
            self.assertEqual(row["name"],"1")
            self.assertEqual(len(fleet_rows(bundle,"CAMPUS_AP","wireless")),3)
            self.assertFalse(wireless_review(bundle,"CAMPUS_AP","1",[])["views"]["effective"]["count_confirmed"])
            scopes.reverse()
