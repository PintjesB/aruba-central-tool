import unittest
from aruba_central.port_profile_designer import design_port_profile

class PortProfileDesignerTests(unittest.TestCase):
    def test_common_fields_only_and_retained_identity(self):
        def record(sid,body):
            return {"scope":sid,"effective_view":{"status":"list_parsed","profiles":{"1/1/1":body}}}
        a={"name":"1/1/1","switchport":{"access-vlan":20},"description":"A","mtu":1500}
        b={**a,"description":"B","mtu":9000}
        data={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"device"},{"id":"2","kind":"device"}],"modules":{"ethernet-interfaces":{"scope_results":[record("1",a),record("2",b)]}}}}}
        result=design_port_profile(data,"ACCESS_SWITCH",[("1","1/1/1"),("2","1/1/1")],["switchport","mtu"])
        self.assertEqual(result["candidate_fields"],{"switchport":{"access-vlan":20}})
        self.assertEqual(result["ports"][0]["retained_fields"]["description"],"A")
        self.assertEqual(result["ports"][0]["retained_fields"]["mtu"],1500)
        self.assertEqual(result["ports"][1]["retained_fields"]["mtu"],9000)
        self.assertNotIn("switchport",result["ports"][0]["retained_fields"])
        self.assertFalse(result["safe_to_apply"])
        b["lag"]="1"
        self.assertFalse(design_port_profile(data,"ACCESS_SWITCH",[("1","1/1/1"),("2","1/1/1")],["switchport"])["candidate_fields"])

    def test_port_picker_preserves_unqualified_and_protected_rows(self):
        from aruba_central.port_profile_designer import port_choices
        data={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"device"}],"modules":{"ethernet-interfaces":{"scope_results":[{"scope":"1","effective_view":{"status":"list_parsed","profiles":{"1/1/1":{"name":"1/1/1"},"1/1/2":{"routing":True}}}}]}}}}}
        result=port_choices(data,"ACCESS_SWITCH","1",keyword="1/1/")
        self.assertEqual([r["state"] for r in result["rows"]],["definition_observed","topology_review_required"])
        self.assertTrue(port_choices(data,"ACCESS_SWITCH","1",limit=1)["truncated"])
        with self.assertRaises(ValueError):port_choices(data,"ACCESS_SWITCH","unknown")
