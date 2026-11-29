import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.config_app import Workspace
from aruba_central.fleet_variant_diff import variant_difference_view
from test_wireless_review import fixture as wireless_fixture
from test_routing_review import fixture as routing_fixture


class FleetVariantDifferenceTests(unittest.TestCase):
    def test_type_order_and_absent_fields_remain_literal(self):
        variants = [{"number":1,"devices":2,"body":{"typed":1,"order":["a","b"],"missing":None}},
                    {"number":2,"devices":1,"body":{"typed":"1","order":["b","a"]}}]
        html = variant_difference_view("/local/",{"snapshot":"sample","fleet_identity":"<profile>"},variants,"1","2")
        self.assertIn("3 literal field differences.",html)
        self.assertIn("Value types differ",html)
        self.assertIn("Missing from second observation",html)
        self.assertIn("Ordered list",html)
        self.assertIn("&lt;profile&gt;",html)
        self.assertNotIn('value="<profile>"',html)
        self.assertIn("Select two different variants",variant_difference_view("/",{},variants,"1","1"))
        with self.assertRaises(ValueError):
            variant_difference_view("/",{},variants,"3","1")

    def test_wireless_comparison_preserves_selected_cohort(self):
        bundle = wireless_fixture()
        entry = bundle["results"]["CAMPUS_AP"]
        entry["scopes"].append({"id":"10","kind":"site","name":"Site","metadata":{"id":100}})
        for scope in entry["scopes"][:2]:
            scope["metadata"] = {"siteId":100}
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            html = Workspace(directory).scopes({"snapshot":name,"mode":"wireless","persona":"CAMPUS_AP",
                "fleet_identity":"Office","fleet_cohort":"site:10","variant_a":"1","variant_b":"2"})
            self.assertIn("1 literal field differences.",html)
            self.assertIn("default-role",html)
            self.assertIn('name="fleet_cohort" value="site:10"',html)

    def test_routing_comparison_preserves_module_and_identity(self):
        bundle = routing_fixture()
        entry = bundle["results"]["ACCESS_SWITCH"]
        entry["scopes"].append({"id":"2","kind":"device","name":"Switch2"})
        entry["modules"]["vrfs"]["scope_results"].append({"scope":"2","scope_kind":"device",
            "local_view":{"status":"list_parsed","count_confirmed":True,"profiles":{}},"effective_view":
            {"status":"list_parsed","count_confirmed":True,"profiles":{"default":{"name":"default","description":"Other"}}}})
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            html = Workspace(directory).scopes({"snapshot":name,"mode":"routing","persona":"ACCESS_SWITCH",
                "fleet_module":"vrfs","fleet_identity":"default","variant_a":"1","variant_b":"2"})
            self.assertIn("1 literal field differences.",html)
            self.assertIn("description",html)
            self.assertIn('name="fleet_module" value="vrfs"',html)
            self.assertIn('name="fleet_identity" value="default"',html)
