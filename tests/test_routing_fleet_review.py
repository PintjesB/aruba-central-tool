import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.routing_fleet_review import routing_fleet
from test_routing_review import fixture


class RoutingFleetReviewTests(unittest.TestCase):
    def test_distinct_variants_and_absence_qualification(self):
        bundle = fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        for sid in ("2", "3", "4", "5"):
            entry["scopes"].append({"id":sid,"kind":"device","name":"Switch"+sid})
        records = entry["modules"]["vrfs"]["scope_results"]
        def view(profiles, **extra):
            return {"status":"list_parsed","count_confirmed":True,"profiles":profiles,**extra}
        records.extend([
            {"scope":"2","effective_view":view({"default":{"name":"default","description":"Other"}})},
            {"scope":"3","effective_view":view({})},
            {"scope":"4","effective_view":view({},pagination_status="request_failed")},
        ])
        result = routing_fleet(bundle,"ACCESS_SWITCH","vrfs","default")
        self.assertEqual(len(result["variants"]),2)
        rows = {r["device"]:r for r in result["rows"]}
        self.assertEqual(rows["3"]["effective"],"count_confirmed_absent")
        self.assertEqual(rows["4"]["effective"],"unqualified")
        self.assertEqual(rows["5"]["effective"],"unqualified")
        self.assertFalse(rows["3"]["detail_observed"])
        self.assertFalse(result["safe_to_apply"])

    def test_duplicate_collection_and_keyed_only_do_not_create_variants(self):
        bundle = fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        entry["modules"]["vrfs"]["scope_results"].append(entry["modules"]["vrfs"]["scope_results"][0])
        bundle["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"1":{"vrfs":{"Guest":{"effective":{
            "status":"identity_observed","profile":{"name":"Guest"}}}}}}}}
        self.assertIn("Guest",routing_fleet(bundle,"ACCESS_SWITCH","vrfs")["identities"])
        result = routing_fleet(bundle,"ACCESS_SWITCH","vrfs","default")
        self.assertEqual(result["rows"][0]["effective"],"ambiguous_collection")
        self.assertEqual(result["variants"],[])

    def test_view_and_exact_drilldown(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            html=Workspace(directory).scopes({"snapshot":name,"mode":"routing","persona":"ACCESS_SWITCH",
                                              "fleet_module":"vrfs","fleet_identity":"default"})
            self.assertIn("Routing profile comparison across devices",html)
            self.assertIn("literal effective variants",html)
            self.assertNotIn("Fleet configuration evidence",html)
            self.assertNotIn("Review routing</button>",html)
            self.assertIn("Routing tasks",html)
            fleet=Workspace(directory).scopes({"snapshot":name,"mode":"routing","persona":"ACCESS_SWITCH"})
            self.assertIn("Fleet configuration evidence",fleet)
            self.assertNotIn("Routing profile comparison across devices",fleet)
            self.assertIn("routing_task=compare",fleet)
            self.assertIn("identity=default",html)
            self.assertIn("Variant 1",html)
        with self.assertRaises(ValueError):
            routing_fleet(fixture(),"ACCESS_SWITCH","ethernet-interfaces")

    def test_routing_cohort_and_exact_return_navigation(self):
        bundle = fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        entry["scopes"][0]["metadata"] = {"siteId":100}
        entry["scopes"].extend([{"id":"2","kind":"device","name":"Unknown"},
            {"id":"10","kind":"site","name":"Site","metadata":{"id":100}}])
        report = routing_fleet(bundle,"ACCESS_SWITCH","vrfs","default","site:10")
        self.assertEqual([r["device"] for r in report["rows"]],["1"])
        self.assertEqual(report["cohort"]["excluded_unknown"],1)
        self.assertEqual(routing_fleet(bundle,"ACCESS_SWITCH","vrfs","default","site:unknown")["rows"][0]["effective"],"unqualified")
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            w = Workspace(directory)
            html = w.scopes({"snapshot":name,"mode":"routing","persona":"ACCESS_SWITCH",
                "fleet_module":"vrfs","fleet_identity":"default","fleet_cohort":"site:10"})
            self.assertIn("Unresolved membership excluded: 1",html)
            self.assertIn('value="site:10" selected',html)
            self.assertIn("fleet_cohort=site%3A10",html)
            detail = w.scopes({"snapshot":name,"mode":"routing","persona":"ACCESS_SWITCH","device":"1",
                "module":"vrfs","identity":"default","fleet_cohort":"site:10"})
            self.assertIn("Compare this profile across devices",detail)
            self.assertIn("fleet_identity=default",detail)
            self.assertIn("fleet_cohort=site%3A10",detail)

    def test_variant_groups_and_detail_preserve_all_device_links(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            html=Workspace(directory).scopes({"snapshot":name,"mode":"routing","persona":"ACCESS_SWITCH",
                "fleet_module":"vrfs","fleet_identity":"default"})
            self.assertIn('<details class="fleet-variant" open>',html)
            self.assertIn('<details class="fleet-device-evidence" open>',html)
            self.assertIn("Review device profile",html)

