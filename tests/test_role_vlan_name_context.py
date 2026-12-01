import unittest

from aruba_central.dependency_evidence import qualify_reference_edges


class RoleVlanNameTests(unittest.TestCase):
    def test_exact_role_vlan_name_candidates_do_not_resolve_or_cross_site(self):
        def scope(id,kind,**metadata):
            return {"id":id,"kind":kind,"metadata":metadata}
        bundle={"results":{
            "CAMPUS_AP":{"scopes":[scope("10","site"),scope("ap","device",siteId=10)],"modules":{}},
            "ACCESS_SWITCH":{"scopes":[scope("10","site"),scope("20","site"),
                scope("sw","device",siteId=10),scope("remote","device",siteId=20)],"modules":{}}},
            "library":{"modules":{"layer2-vlan":{"status":"list_parsed","profiles":{"20":{"name":"exact"}}}}}}
        def view(profiles):
            return {"status":"list_parsed","profiles":profiles}
        effective={"CAMPUS_AP":{"roles":{"ap":view({"role":{"access-vlan-name":"exact"}})}},
                   "ACCESS_SWITCH":{"layer2-vlan":{"sw":view({"20":{"name":"exact"},"21":{"name":"EXACT"}}),
                                                    "remote":view({"30":{"name":"exact"}})}}}
        base={"persona":"CAMPUS_AP","scope":"ap","source_module":"roles","source":"role","source_view":"effective",
              "target_module":"layer2-vlan","target":None,"path":["access-vlan-name"],
              "status":"unresolved","target_evidence":"identity_unqualified"}
        record=qualify_reference_edges(bundle,[dict(base)],effective)[0]
        self.assertEqual(record["status"],"unresolved")
        self.assertIsNone(record["target"])
        review=record["role_vlan_name_review"]
        self.assertEqual(review["status"],"single_candidate_id")
        self.assertEqual(review["field_context"],"gateway_access_vlan_name")
        self.assertEqual({(obs["context"],obs["vlan_id"]) for obs in review["observations"]},
                         {("library_vlan_name","20"),("same_site_vlan_name","20")})
        effective["ACCESS_SWITCH"]["layer2-vlan"]["sw"]["profiles"]["22"]={"name":"exact"}
        review=qualify_reference_edges(bundle,[dict(base)],effective)[0]["role_vlan_name_review"]
        self.assertEqual(review["status"],"multiple_candidate_ids")
        self.assertFalse(review["safe_to_apply"])
        effective["CAMPUS_AP"]["roles"]["ap"]["profiles"]["role"]={"access-vlan-name":"missing"}
        review=qualify_reference_edges(bundle,[dict(base)],effective)[0]["role_vlan_name_review"]
        self.assertEqual(review["status"],"no_observed_candidate")
        self.assertFalse(review["observations"])


    def test_exact_ap_source_mode_qualification(self):
        from aruba_central.dependency_evidence import reference_review
        bundle = {"results": {"CAMPUS_AP": {"scopes": [{"id": "ap", "kind": "device", "metadata": {}}],
                    "modules": {}}},
                  "library": {"modules": {}}}
        profile = {"enable": False, "forward-mode": "BRIDGE", "switchport": {"interface-mode": "TRUNK", "access-vlan": 20}}
        effective = {"CAMPUS_AP": {"ap-port-profiles": {"ap": {
            "status": "list_parsed", "profiles": {"p": profile}}}}}
        row = {"persona": "CAMPUS_AP", "scope": "ap", "source_scope_kind": "device",
               "source_module": "ap-port-profiles", "source": "p", "source_view": "effective",
               "target_module": "layer2-vlan", "target": "20", "path": ["switchport", "access-vlan"],
               "status": "unresolved", "target_evidence": "target_view_unqualified"}
        result = qualify_reference_edges(bundle, [dict(row)], effective)[0]
        self.assertEqual(result["ap_port_interface_mode"], "TRUNK")
        self.assertIs(result["ap_port_enable"], False)
        self.assertEqual(result["ap_port_forward_mode"], "BRIDGE")
        self.assertTrue(reference_review(result)[1])
        self.assertEqual(result["status"], "unresolved")
        for changed in ({**row, "target": "21"}, {**row, "source": "other"}):
            result = qualify_reference_edges(bundle, [dict(changed)], effective)[0]
            self.assertNotIn("ap_port_interface_mode", result)
            self.assertNotIn("ap_port_enable", result)
            self.assertNotIn("ap_port_forward_mode", result)
            self.assertFalse(reference_review(result)[1])
        profile["switchport"].pop("interface-mode")
        result = qualify_reference_edges(bundle, [dict(row)], effective)[0]
        self.assertNotIn("ap_port_interface_mode", result)
        self.assertFalse(reference_review(result)[1])


    def test_exact_named_vlan_profiles_remain_separate_candidates(self):
        from aruba_central.dependency_evidence import reference_review
        def scope(sid, kind, **metadata):
            return {"id": sid, "kind": kind, "metadata": metadata}
        def view(profiles):
            return {"status": "list_parsed", "profiles": profiles}
        bundle = {"results": {
            "ACCESS_SWITCH": {"scopes": [scope("10", "site"), scope("sw", "device", siteId=10)], "modules": {}},
            "CAMPUS_AP": {"scopes": [scope("10", "site"), scope("20", "site"),
                scope("ap", "device", siteId=10), scope("remote", "device", siteId=20)], "modules": {}}},
            "library": {"modules": {"named-vlan": view({"exact": {"name": "exact"}})}}}
        effective = {"ACCESS_SWITCH": {"roles": {"sw": view({"role": {
            "vlan-parameters": {"access-vlan-name": "exact"}}})}},
            "CAMPUS_AP": {"named-vlan": {"ap": view({"exact": {"name": "exact"}}),
                                       "remote": view({"exact": {"name": "exact"}})}}}
        base = {"persona": "ACCESS_SWITCH", "scope": "sw", "source_scope_kind": "device",
                "source_module": "roles", "source": "role", "source_view": "effective",
                "target_module": "layer2-vlan", "target": None,
                "path": ["vlan-parameters", "access-vlan-name"],
                "status": "unresolved", "target_evidence": "identity_unqualified"}
        row = qualify_reference_edges(bundle, [dict(base)], effective)[0]
        self.assertEqual(row["status"], "unresolved")
        self.assertIsNone(row["target"])
        review = row["role_vlan_name_review"]
        self.assertEqual(review["status"], "no_observed_candidate")
        self.assertEqual({(o["persona"], o["scope"], o["profile"])
                          for o in review["named_vlan_observations"]},
                         {("Library", "", "exact"), ("CAMPUS_AP", "ap", "exact")})
        self.assertEqual(reference_review(row)[:2], ("Exact Named VLAN profile candidate", False))
        self.assertFalse(review["safe_to_apply"])
        bundle["library"]["modules"]["named-vlan"]["profiles"] = {"EXACT": {"name": "EXACT"}}
        effective["CAMPUS_AP"]["named-vlan"]["ap"]["profiles"] = {}
        row = qualify_reference_edges(bundle, [dict(base)], effective)[0]
        self.assertNotIn("named_vlan_observations", row["role_vlan_name_review"])
        self.assertEqual(reference_review(row)[:2], ("Target identity unqualified", False))
