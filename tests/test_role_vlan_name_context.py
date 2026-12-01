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


    def test_default_gateway_policy_uses_exact_wlan_role_edges(self):
        from aruba_central.dependency_evidence import reference_review
        def view(profiles):
            return {"status": "list_parsed", "profiles": profiles}
        role = "example-role"
        policy = {"persona": "Library", "scope": "Library", "source_scope_kind": "library",
                  "source_module": "policies", "source": "System Default GW Policy",
                  "source_view": "library", "target_module": "roles", "target": role,
                  "path": ["security-policy", "policy-rule", 1, "condition", "source", "role"],
                  "status": "unresolved", "target_evidence": "target_collection_incomplete"}
        wlan = {"persona": "CAMPUS_AP", "scope": "ap", "source_scope_kind": "device",
                "source_module": "wlan-ssids", "source": "example-wlan", "source_view": "effective",
                "target_module": "roles", "target": role, "path": ["auth", "default-role"],
                "status": "unresolved", "target_evidence": "target_collection_incomplete"}
        bundle = {"results": {"CAMPUS_AP": {"scopes": [{"id": "ap", "kind": "device"}], "modules": {}}},
                  "library": {"modules": {}}}
        effective = {"CAMPUS_AP": {"wlan-ssids": {"ap": view({
            "example-wlan": {"auth": {"default-role": role}}})}}}
        refs = [dict(policy), dict(wlan), {**wlan, "source": "unrelated", "target": "other-role"},
                {**wlan, "source": "conflicted", "status": "conflicting_observation"},
                {**wlan, "source": "wrong-field", "path": ["pre-auth-role"]}]
        result = qualify_reference_edges(bundle, refs, effective)[0]
        self.assertEqual(result["default_gateway_role_context"], [
            {"persona": "CAMPUS_AP", "scope": "ap", "profile": "example-wlan",
             "view": "effective", "field": "default-role"}])
        self.assertEqual(result["status"], "unresolved")
        self.assertFalse(reference_review(result)[1])


    def test_exact_operational_name_and_numeric_sibling_remain_candidates(self):
        from aruba_central.dependency_evidence import reference_review
        def scope(sid, kind, **metadata):
            return {"id": sid, "kind": kind, "metadata": metadata}
        def view(profiles):
            return {"status": "list_parsed", "profiles": profiles}
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": [
            scope("10", "site"), scope("20", "site"), scope("sw", "device", siteId=10),
            scope("remote", "device", siteId=20)], "modules": {}}},
            "library": {"modules": {}},
            "operational_vlans": {"ACCESS_SWITCH": {
                "sw": {"status": "response_received", "payload": {"vlans": [{"id": 37, "name": "exact"}]}},
                "remote": {"status": "response_received", "payload": {"vlans": [{"id": 38, "name": "exact"}]}}}}}
        effective = {"ACCESS_SWITCH": {"roles": {"sw": view({"role": {
            "vlan-parameters": {"access-vlan-name": "exact", "access-vlan": 37}}})}}}
        row = {"persona": "ACCESS_SWITCH", "scope": "sw", "source_scope_kind": "device",
               "source_module": "roles", "source": "role", "source_view": "effective",
               "target_module": "layer2-vlan", "target": None,
               "path": ["vlan-parameters", "access-vlan-name"],
               "status": "unresolved", "target_evidence": "identity_unqualified"}
        result = qualify_reference_edges(bundle, [dict(row)], effective)[0]
        review = result["role_vlan_name_review"]
        self.assertEqual(review["numeric_access_vlan"], "37")
        self.assertEqual(review["status"], "no_observed_candidate")
        self.assertEqual([(o["scope"], o["vlan_id"]) for o in review["operational_name_observations"]],
                         [("sw", "37")])
        self.assertEqual(reference_review(result)[:2], ("Exact operational VLAN name candidate", False))
        self.assertEqual(result["status"], "unresolved")
        self.assertIsNone(result["target"])
        self.assertFalse(review["safe_to_apply"])
        bundle["operational_vlans"]["ACCESS_SWITCH"]["sw"]["payload"]["vlans"].append({"id": 37, "name": "exact"})
        result = qualify_reference_edges(bundle, [dict(row)], effective)[0]
        self.assertNotIn("operational_name_observations", result["role_vlan_name_review"])
        self.assertEqual(reference_review(result)[:2], ("Target identity unqualified", False))
        effective["ACCESS_SWITCH"]["roles"]["sw"]["profiles"]["role"]["vlan-parameters"]["access-vlan"] = "37-39"
        result = qualify_reference_edges(bundle, [dict(row)], effective)[0]
        self.assertNotIn("numeric_access_vlan", result["role_vlan_name_review"])


    def test_gateway_explicit_id_selector_does_not_infer_missing_name_or_nested_mode(self):
        from aruba_central.dependency_evidence import reference_review
        profile={"name":"role","access-vlan-name":"named","vlan-type":"VLAN_ID","access-vlan-id":39}
        bundle={"results":{},"library":{"modules":{"roles":{"status":"list_parsed","profiles":{"role":profile}}}}}
        base={"persona":"Library","scope":"Library","source_scope_kind":"library",
              "source_module":"roles","source":"role","source_view":"library",
              "target_module":"layer2-vlan","target":None,"path":["access-vlan-name"],
              "status":"unresolved","target_evidence":"identity_unqualified"}
        row=qualify_reference_edges(bundle,[dict(base)],{})[0]
        self.assertEqual(row["role_vlan_name_review"]["gateway_vlan_selector"],"VLAN_ID")
        self.assertEqual(row["role_vlan_name_review"]["gateway_access_vlan_id"],"39")
        self.assertEqual(reference_review(row)[:2],("Gateway VLAN name inactive in selected ID mode",True))
        self.assertIsNone(row["target"])
        self.assertEqual(row["status"],"unresolved")
        for selector,vid in (("VLAN_NAME",39),(None,39),("VLAN_ID",None),("VLAN_ID",4095),("VLAN_ID","39-40")):
            profile["vlan-type"]=selector
            profile["access-vlan-id"]=vid
            row=qualify_reference_edges(bundle,[dict(base)],{})[0]
            self.assertFalse(reference_review(row)[1])
        profile.update({"vlan-type":"VLAN_ID","access-vlan-id":39,
                        "vlan-parameters":{"access-vlan-name":"named"}})
        row=qualify_reference_edges(bundle,[{**base,"path":["vlan-parameters","access-vlan-name"]}],{})[0]
        self.assertFalse(reference_review(row)[1])

    def test_saved_and_keyed_vlan_names_are_exact_contextual_candidates(self):
        from aruba_central.dependency_evidence import reference_review
        def scope(sid,kind,**metadata):
            return {"id":sid,"kind":kind,"metadata":metadata}
        def view(profiles):
            return {"status":"list_parsed","profiles":profiles}
        def individual(vid,name):
            return {"status":"identity_observed","profile":{"vlan":int(vid),"name":name}}
        bundle={"results":{"ACCESS_SWITCH":{"scopes":[scope("10","site"),scope("20","site"),
                    scope("sw","device",siteId=10),scope("remote","device",siteId=20)],
                    "modules":{"layer2-vlan":{"scope_results":[{"scope":"sw","local_view":view({"37":{"vlan":37,"name":"exact"}})}]}}}},
                "library":{"modules":{}},
                "keyed_profile_details":{"profiles":{
                    "Library":{"":{"layer2-vlan":{"37":{"library":individual("37","exact")}}}},
                    "ACCESS_SWITCH":{"sw":{"layer2-vlan":{"37":{"effective":individual("37","exact")}}},
                                     "remote":{"layer2-vlan":{"38":{"effective":individual("38","exact")}}}}}}}
        effective={"ACCESS_SWITCH":{"roles":{"sw":view({"role":{"vlan-parameters":{"access-vlan-name":"exact"}}})}}}
        base={"persona":"ACCESS_SWITCH","scope":"sw","source_scope_kind":"device",
              "source_module":"roles","source":"role","source_view":"effective",
              "target_module":"layer2-vlan","target":None,"path":["vlan-parameters","access-vlan-name"],
              "status":"unresolved","target_evidence":"identity_unqualified"}
        row=qualify_reference_edges(bundle,[dict(base)],effective)[0]
        review=row["role_vlan_name_review"]
        self.assertEqual(review["status"],"single_candidate_id")
        self.assertEqual({(o["context"],o["vlan_id"]) for o in review["observations"]},
                         {("saved_vlan_name","37"),("individual_library_vlan_name","37"),
                          ("individual_effective_vlan_name","37")})
        self.assertFalse(reference_review(row)[1])
        self.assertEqual(row["status"],"unresolved")
        effective["ACCESS_SWITCH"]["layer2-vlan"]={"sw":view({"37":{"vlan":37,"name":"different"}})}
        row=qualify_reference_edges(bundle,[dict(base)],effective)[0]
        self.assertEqual(row["role_vlan_name_review"]["status"],"conflicting_evidence")
        self.assertEqual(reference_review(row)[:2],("Conflicting evidence",False))


    def test_saved_switch_vlan_table_is_context_not_binding(self):
        from aruba_central.dependency_evidence import reference_review
        def scope(sid,kind,**metadata):
            return {"id":sid,"kind":kind,"metadata":metadata}
        bundle={"results":{"ACCESS_SWITCH":{"scopes":[scope("10","site"),scope("20","site"),
                    scope("sw","device",siteId=10),scope("remote","device",siteId=20)],"modules":{}}},
                "library":{"modules":{}},
                "switch_vlan_cli":{"ACCESS_SWITCH":{
                    "sw":{"status":"observed","vlans":{"37":{"name":"exact"}}},
                    "remote":{"status":"observed","vlans":{"38":{"name":"exact"}}}}}}
        effective={"ACCESS_SWITCH":{"roles":{"sw":{"status":"list_parsed","profiles":{"role":{
            "vlan-parameters":{"access-vlan-name":"exact"}}}}}}}
        base={"persona":"ACCESS_SWITCH","scope":"sw","source_scope_kind":"device",
              "source_module":"roles","source":"role","source_view":"effective",
              "target_module":"layer2-vlan","target":None,"path":["vlan-parameters","access-vlan-name"],
              "status":"unresolved","target_evidence":"identity_unqualified"}
        row=qualify_reference_edges(bundle,[dict(base)],effective)[0]
        self.assertEqual(row["role_vlan_name_review"]["operational_name_observations"],
                         [{"context":"central_show_vlan_name","persona":"ACCESS_SWITCH",
                           "scope":"sw","vlan_id":"37","status":"identity_observed"}])
        self.assertEqual(reference_review(row)[:2],("Exact operational VLAN name candidate",False))
        self.assertIsNone(row["target"])
        bundle["operational_vlans"]={"ACCESS_SWITCH":{"sw":{"status":"response_received",
            "payload":{"vlans":[{"id":37,"name":"different"}]}}}}
        row=qualify_reference_edges(bundle,[dict(base)],effective)[0]
        self.assertEqual(reference_review(row)[:2],("Conflicting operational VLAN names",False))
        bundle["switch_vlan_cli"]["ACCESS_SWITCH"]["sw"]["vlans"]["37"]["name"]="different"
        bundle["operational_vlans"]["ACCESS_SWITCH"]["sw"]["payload"]["vlans"][0]["name"]="exact"
        row=qualify_reference_edges(bundle,[dict(base)],effective)[0]
        self.assertEqual(reference_review(row)[:2],("Conflicting operational VLAN names",False))
        bundle["switch_vlan_cli"]["ACCESS_SWITCH"]["sw"]["status"]="schema_unresolved"
        row=qualify_reference_edges(bundle,[dict(base)],effective)[0]
        self.assertEqual(reference_review(row)[:2],("Exact operational VLAN name candidate",False))


    def test_wired_access_vlan_name_and_numeric_families_are_separate(self):
        from aruba_central.dependency_evidence import reference_review
        def view(profiles):
            return {"status":"list_parsed","profiles":profiles}
        body={"vlan-parameters":{"access-vlan-name":"generic","wired-access-vlan-name":"exact",
                                  "access-vlan":20,"wired-access-vlan-id":37}}
        bundle={"results":{},"library":{"modules":{
            "roles":view({"role":body}),
            "layer2-vlan":view({"37":{"name":"exact"}})}}}
        base={"persona":"Library","scope":"Library","source_scope_kind":"library",
              "source_module":"roles","source":"role","source_view":"library",
              "target_module":"layer2-vlan","target":None,"status":"unresolved",
              "target_evidence":"identity_unqualified"}
        rows=qualify_reference_edges(bundle,[
            {**base,"path":["vlan-parameters","access-vlan-name"]},
            {**base,"path":["vlan-parameters","wired-access-vlan-name"]}],{})
        generic,wired=[r["role_vlan_name_review"] for r in rows]
        self.assertEqual(generic["status"],"no_observed_candidate")
        self.assertEqual(wired["status"],"single_candidate_id")
        self.assertEqual(wired["field_context"],"wired_access_vlan_name")
        for review in (generic,wired):
            self.assertEqual(review["numeric_access_vlan"],"20")
            self.assertEqual(review["numeric_wired_access_vlan"],"37")
        self.assertTrue(all(not reference_review(row)[1] for row in rows))
        self.assertTrue(all(row["target"] is None for row in rows))
        body["vlan-parameters"]["wired-access-vlan-id"]="37-39"
        row=qualify_reference_edges(bundle,[{**base,"path":["vlan-parameters","wired-access-vlan-name"]}],{})[0]
        self.assertNotIn("numeric_wired_access_vlan",row["role_vlan_name_review"])
