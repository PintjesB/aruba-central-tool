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

    def test_literal_template_preserves_protected_and_unavailable_fields(self):
        from aruba_central.port_profile_designer import review_port_template
        def record(sid,body):
            return {"scope":sid,"effective_view":{"status":"list_parsed","profiles":{"1/1/1":body}}}
        data={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"device"},{"id":"2","kind":"device"},{"id":"3","kind":"device"}],"modules":{"ethernet-interfaces":{"scope_results":[record("1",{"mtu":9000}),record("2",{"routing":True,"mtu":1500}),record("3",{"name":"1/1/1"})]}}}}}
        report=review_port_template(data,"ACCESS_SWITCH",[("1","1/1/1"),("2","1/1/1"),("3","1/1/1")],{"mtu":1500})
        self.assertEqual(report["counts"],{"literal_difference":1,"topology_review_required":1,"field_unavailable":1})
        self.assertFalse(report["safe_to_apply"])
        with self.assertRaises(ValueError):review_port_template(data,"ACCESS_SWITCH",[("1","1/1/1"),("2","1/1/1")],{"routing":False})

    def test_designer_shows_device_names_and_retains_exact_scope_links(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        data=fixture()
        entry=data["results"]["ACCESS_SWITCH"]
        for row in entry["modules"]["ethernet-interfaces"]["scope_results"]:
            if row["scope"] in ("3","4"):
                row["effective_view"]={"status":"list_parsed","profiles":{"1/1/1":{"name":"1/1/1","mtu":1500}}}
                row["local_view"]={"status":"list_parsed","profiles":{}}
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(data))
            html=Workspace(directory).advanced({"snapshot":name,"workflow":"port-designer","persona":"ACCESS_SWITCH",
                "ports":"3:1/1/1\\n4:1/1/1".replace("\\n","\n"),"fields":"mtu"})
            self.assertIn("Switch A / 1/1/1",html)
            self.assertIn("Switch B / 1/1/1",html)
            self.assertIn("scope=3",html)
            self.assertNotIn("<summary>Exact prerequisite observations</summary>",html)
            self.assertNotIn('id="port-design-form"',html)
            self.assertIn("Change selection",html)
            self.assertIn("private-port-design",html)

