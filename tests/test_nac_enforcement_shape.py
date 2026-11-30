import json
import unittest
from aruba_central.nac_enforcement_shape import anonymous_enforcement_shape

class NACEnforcementShapeTests(unittest.TestCase):
    def test_default_and_rule_shapes_and_no_private_keys_or_values(self):
        enforcement=[{"radius-profile":{"defined-attr":[{"attr-name":"ATTR_VLAN_ID","value":20,"private-key":"private-value"}],
                    "custom-attr":[{"custom-attr-name":"Aruba-User-Role","value":"private-role"}]}}]
        view={"status":"list_parsed","count_confirmed":False,"profiles":{"private-id":{
            "policy-id":"private-id","default-enf-profile":enforcement,
            "rule":[{"enf-profile":{"radius-profile":{"private-field":"private-value"}}},{}]}},
            "raw":{"metadata":{"count":1,"private-field":"private-value"}}}
        result=anonymous_enforcement_shape({"nac_configuration":{"authz-policies":view}})
        self.assertEqual(result["observed_policies"],1)
        self.assertFalse(result["count_confirmed"])
        self.assertEqual(result["default_shapes"]["defined-attr_field:value:integer"],1)
        self.assertEqual(result["default_shapes"]["known_attribute:ATTR_VLAN_ID"],1)
        self.assertEqual(result["default_shapes"]["parser_unqualified"],1)
        self.assertEqual(result["rule_shapes"]["container:object"],1)
        self.assertEqual(result["rule_shapes"]["container:missing"],1)
        self.assertEqual(result["metadata_shapes"]["count:integer"],1)
        self.assertNotIn("private",json.dumps(result))
        self.assertEqual(result["logical_get_attempts"],0)
        self.assertFalse(result["authorization_decision_verified"])

    def test_missing_capture_and_empty_profiles_remain_distinct(self):
        self.assertEqual(anonymous_enforcement_shape({})["capture_status"],"not_collected")
        view={"status":"list_parsed","count_confirmed":True,"profiles":{"p":{"default-enf-profile":[],"rule":[]}}}
        result=anonymous_enforcement_shape({"nac_configuration":{"authz-policies":view}})
        self.assertEqual(result["default_shapes"]["parser_qualified"],1)
        self.assertEqual(result["rule_containers"]["container:list"],1)

    def test_documented_defined_attribute_names_are_counted_without_values(self):
        bundle={"nac_configuration":{"authz-policies":{"status":"list_parsed","profiles":{"p":{
            "default-enf-profile":[{"radius-profile":{"defined-attr":[{"attr-name":"ATTR_ARUBA_ROLE","value":"private-role"}]}}]}}}}}
        result=anonymous_enforcement_shape(bundle)
        self.assertEqual(result["default_shapes"]["known_attribute:ATTR_ARUBA_ROLE"],1)
        self.assertNotIn("private",json.dumps(result))

    def test_live_shape_recovers_fourteen_attributes_without_qualifying_unknown_wrappers(self):
        profiles={}
        for p,number in (("a",3),("b",4)):
            profiles[p]={"rule":[{"enf-profile":[{"profile-id":"private","type":"RADIUS","unknown-field":"private",
              "radius-profile":{"defined-attr":[{"attr-name":"UNKNOWN_A","value":"private"},{"attr-name":"UNKNOWN_B","value":"private"}]}}]}
                for _ in range(number)]}
        result=anonymous_enforcement_shape({"nac_configuration":{"authz-policies":{"status":"list_parsed","profiles":profiles}}})
        self.assertEqual(result["rule_shapes"]["extracted_attributes"],14)
        self.assertEqual(result["rule_shapes"]["partial_attribute_occurrences"],7)
        self.assertEqual(result["default_shapes"]["parser_unqualified"],2)
        self.assertNotIn("private",json.dumps(result))
