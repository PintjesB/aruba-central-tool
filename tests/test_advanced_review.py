import unittest
from aruba_central.advanced_review import advanced_analysis


def view(profiles):
    return {"status": "list_parsed", "profiles": profiles}


class AdvancedTests(unittest.TestCase):
    def test_grouping_references_and_shadowing(self):
        scopes = [{"id": "1", "kind": "global", "name": "Global"},
                  {"id": "2", "kind": "device", "name": "A"},
                  {"id": "3", "kind": "device", "name": "B"}]
        port = {"switchport": {"access-vlan": 10}, "routing": False}
        vlan = {"vlan": 10, "name": "local", "@": {
            "aruba-annotation:inherited": False, "aruba-annotation:object_type": "LOCAL"}}
        def module(mapping):
            return {"scope_results": [{"scope": sid, "effective_view": v} for sid, v in mapping.items()]}
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": scopes, "modules": {
            "ethernet-interfaces": module({"2": view({"1": {"name": "1", **port},
                                                       "2": {"name": "2", "description": "desk", **port},
                                                       "3": {"name": "3", "sw-profile": "existing"},
                                                       "4": {"name": "4", "lag": {"id": 1}, **port}}),
                                           "3": view({"1": {"name": "1", **port}})}),
            "layer2-vlan": module({"1": view({"10": {"vlan": 10, "name": "global"}}),
                                   "2": view({"10": vlan}),
                                   "3": {"status": "empty_object", "profiles": {}}}),
            "sw-port-profiles": module({"2": view({"existing": {"profile-name": "existing"}})})}}},
            "library": {"modules": {"sw-port-profiles": view({
                "a": {"profile-name": "a", **port}, "b": {"profile-name": "b", **port}})}}}
        data = advanced_analysis(bundle)
        self.assertEqual(len(data["port_groups"]), 1)
        self.assertEqual(len(data["port_groups"][0]["ports"]), 3)
        self.assertEqual([m["identity"] for m in data["port_groups"][0]["matching_library_profiles"]], ["a", "b"])
        self.assertEqual(len(data["port_groups"][0]["proposed_mapping"]), 3)
        self.assertTrue(data["port_groups"][0]["dependencies"])
        self.assertEqual(data["library_duplicates"][0]["identities"], ["a", "b"])
        self.assertEqual(data["shadowed"][0]["relationship"], "different_body")
        self.assertTrue(any(r["target"] == "existing" and r["status"] == "observed" for r in data["references"]))
        self.assertTrue(any(r["scope"] == "3" and r["status"] == "unresolved" for r in data["references"]))
        self.assertFalse(data["reference_graph_complete"])
        self.assertFalse(data["safe_to_apply"])

    def test_port_library_index_keeps_exact_fields_and_sorted_matches(self):
        port = {"switchport": {"access-vlan": 10}, "routing": False}
        scopes = [{"id": "1", "kind": "device", "name": "Switch"}]
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": scopes, "modules": {
            "ethernet-interfaces": {"scope_results": [{"scope": "1",
                "effective_view": view({"1": {"name": "1", **port},
                                        "2": {"name": "2", **port}})}]}}}},
            "library": {"modules": {"sw-port-profiles": view({
                "z": {"profile-name": "z", "description": "A description", **port},
                "a": {"profile-name": "a", **port},
                "extra": {"profile-name": "extra", "unrecognized-setting": True, **port},
                "different": {"profile-name": "different", "routing": True,
                              "switchport": {"access-vlan": 10}}})}}}
        groups = advanced_analysis(bundle)["port_groups"]
        self.assertEqual(len(groups), 1)
        self.assertEqual([m["identity"] for m in groups[0]["matching_library_profiles"]], ["a", "z"])

    def test_group_shadows_site_and_global_when_membership_and_source_are_observed(self):
        scopes = [{"id": "1", "kind": "global", "name": "Global"},
                  {"id": "2", "kind": "site", "name": "Site", "metadata": {"id": 20}},
                  {"id": "3", "kind": "group", "name": "Group", "metadata": {"id": 30}},
                  {"id": "4", "kind": "device", "name": "Switch",
                   "metadata": {"siteId": 20, "deviceGroupId": 30}}]
        direct = {"aruba-annotation:inherited": False, "aruba-annotation:object_type": "LOCAL"}
        inherited = {**direct, "aruba-annotation:inherited": True}
        def vlan(name, ann):
            return view({"10": {"vlan": 10, "name": name, "@": ann}})
        data = {"results": {"ACCESS_SWITCH": {"scopes": scopes, "modules": {
            "layer2-vlan": {"scope_results": [
                {"scope": "1", "effective_view": vlan("Global", direct)},
                {"scope": "2", "effective_view": vlan("Site", direct)},
                {"scope": "3", "effective_view": vlan("Group", direct)},
                {"scope": "4", "effective_view": vlan("Group", inherited)}]}}}}}
        findings = advanced_analysis(data)["shadowed"]
        self.assertEqual({f["winning_scope"] for f in findings}, {"Group"})
        self.assertEqual({f["higher_scope"] for f in findings}, {"Site", "Global"})
        scopes[-1]["metadata"].pop("deviceGroupId")
        self.assertEqual(advanced_analysis(data)["shadowed"], [])

    def test_library_usage_separates_names_assignments_and_consumers(self):
        from aruba_central.advanced_review import library_usage, preferred_duplicate
        shared = {"aruba-annotation:object_type": "SHARED", "aruba-annotation:inherited": True}
        local = {"aruba-annotation:object_type": "LOCAL"}
        profiles = {"a": {"profile-name": "a", "enable": True},
                    "b": {"profile-name": "b", "enable": True}}
        scopes = [{"id": "1", "kind": "device", "name": "A"},
                  {"id": "2", "kind": "device", "name": "B"},
                  {"id": "3", "kind": "device", "name": "Unknown"}]
        assignments = [{"scope-id": "10", "device-function": "ACCESS_SWITCH",
                        "profile-type": "sw-port-profiles", "profile-instance": "a"}]
        data = {"results": {"ACCESS_SWITCH": {"scopes": scopes, "modules": {
            "sw-port-profiles": {"scope_results": [
                {"scope": "1", "effective_view": view({"a": {**profiles["a"], "@": shared},
                                                       "b": {**profiles["b"], "@": local}})},
                {"scope": "2", "effective_view": view({"a": {**profiles["a"], "@": shared}})},
                {"scope": "3", "effective_view": {"status": "empty_object", "profiles": {}}}]}}}},
            "library": {"modules": {"sw-port-profiles": view(profiles)},
                        "assignments": {"status": "response_received", "rows": assignments * 2}}}
        ref = {"persona": "ACCESS_SWITCH", "scope": "1", "device": "A",
               "source_module": "ethernet-interfaces", "source": "1/1/1",
               "target_module": "sw-port-profiles", "target": "a"}
        refs = [{**ref, "path": ["sw-profile"]}, {**ref, "path": ["other"]},
                {**ref, "source": "1/1/2", "path": ["sw-profile"]},
                {**ref, "target": "b", "path": ["sw-profile"]}]
        usage = library_usage(data, "sw-port-profiles", profiles, refs)
        self.assertEqual(usage["a"]["assignment_count"], 1)
        self.assertEqual(usage["a"]["reference_count"], 2)
        self.assertEqual(len(usage["a"]["shared_devices"]), 2)
        self.assertEqual(len(usage["b"]["matching_other_devices"]), 1)
        self.assertEqual(len(usage["b"]["shared_devices"]), 0)
        self.assertEqual(len(usage["a"]["unknown_devices"]), 1)
        self.assertFalse(usage["a"]["coverage_complete"])
        self.assertEqual(preferred_duplicate(usage), "a")
        data["library"]["assignments"]["status"] = "request_rejected"
        self.assertIsNone(preferred_duplicate(library_usage(data, "sw-port-profiles", profiles, refs)))


    def test_saved_and_library_dependencies_count_even_without_deployments(self):
        roles = view({"employee": {"name": "employee"}})
        wlan = view({"wifi": {"ssid": "wifi", "default-role": "employee",
                             "auth-server-group": "radgrp", "primary-auth-server": "rad1"}})
        groups = view({"radgrp": {"name": "radgrp"}})
        auth = view({"rad1": {"name": "rad1"}})
        data = {"results": {"CAMPUS_AP": {"scopes": [
            {"id": "1", "kind": "global", "name": "Global"}], "modules": {
            "wlan-ssids": {"scope_results": [{"scope": "1", "local_view": wlan, "effective_view": wlan}]},
            "roles": {"scope_results": [{"scope": "1", "effective_view": roles}]},
            "server-groups": {"scope_results": [{"scope": "1", "effective_view": groups}]},
            "auth-servers": {"scope_results": [{"scope": "1", "effective_view": auth}]}
        }}}, "library": {"modules": {"roles": roles, "wlan-ssids": wlan,
                                     "server-groups": groups, "auth-servers": auth}}}
        findings = advanced_analysis(data)
        references = findings["references"]
        self.assertEqual(len(references), 6)
        self.assertEqual({r["source_scope_kind"] for r in references}, {"global", "library"})
        self.assertTrue(all(r["status"] == "definition_observed" for r in references))
        from aruba_central.advanced_review import library_usage
        usage = library_usage(data, "roles", ["employee"], references)["employee"]
        self.assertEqual(usage["reference_count"], 2)
        self.assertEqual(usage["reference_devices"], 0)
        self.assertFalse(usage["coverage_complete"])


    def test_duplicate_migration_preview_separates_saved_edits_from_effective_impact(self):
        from aruba_central.advanced_review import duplicate_migration_preview
        base_ref = {"persona": "ACCESS_SWITCH", "scope": "2", "device": "Switch",
                    "source_module": "ethernet-interfaces", "source": "1/1/1",
                    "target_module": "sw-port-profiles", "target": "old",
                    "path": ["sw-profile"], "status": "observed"}
        common = {"different_devices": [], "unknown_devices": [], "references": [],
                  "assignments": []}
        usage = {"keep": {**common, "assignments": [{"scope-id": "1", "device-function": "ACCESS_SWITCH"}]},
                 "old": {**common, "assignments": [{"scope-id": "1", "device-function": "ACCESS_SWITCH"},
                                                   {"scope-id": "2", "device-function": "ACCESS_SWITCH"}],
                         "references": [{**base_ref, "source_view": "saved"},
                                        {**base_ref, "source_view": "effective"}]}}
        plan = duplicate_migration_preview("sw-port-profiles", usage, "keep")
        self.assertEqual(len(plan["assignments"]), 2)
        self.assertEqual([a["action"] for a in plan["assignments"]],
                         ["verify_existing_assignment", "review_target_assignment"])
        self.assertEqual(len(plan["saved_references"]), 1)
        self.assertEqual(len(plan["effective_references"]), 1)
        self.assertEqual(plan["saved_references"][0]["to"], "keep")
        self.assertFalse(plan["complete"])
        self.assertFalse(plan["safe_to_apply"])


    def test_migration_recipients_check_retained_profile_visibility(self):
        from aruba_central.advanced_review import library_usage, duplicate_migration_preview
        persona = "ACCESS_SWITCH"
        profiles = {"keep": {"profile-name": "keep", "enable": True},
                    "old": {"profile-name": "old", "enable": True}}
        shared = {"aruba-annotation:object_type": "SHARED"}
        scopes = [{"id": "1", "kind": "site", "name": "Site"},
                  {"id": "2", "kind": "device", "name": "A", "metadata": {"siteId": "1"}},
                  {"id": "3", "kind": "device", "name": "B", "metadata": {"siteId": "1"}},
                  {"id": "4", "kind": "device", "name": "Unknown"}]
        def captured(rows, confirmed=True):
            return {**view(rows), "count_confirmed": confirmed}
        bundle = {"results": {persona: {"scopes": scopes, "modules": {
            "sw-port-profiles": {"scope_results": [
                {"scope": "2", "effective_view": captured({"keep": {**profiles["keep"], "@": shared}})},
                {"scope": "3", "effective_view": captured({})},
                {"scope": "4", "effective_view": captured({}, False)}]}}}},
            "library": {"modules": {"sw-port-profiles": view(profiles)},
                        "assignments": {"status": "response_received", "rows": [
                            {"profile-type": "sw-port-profiles", "profile-instance": "old",
                             "scope-id": "1", "device-function": persona}]}}}
        usage = library_usage(bundle, "sw-port-profiles", profiles, [])
        plan = duplicate_migration_preview("sw-port-profiles", usage, "keep", bundle=bundle)
        rows = {r["scope"]: r for r in plan["recipient_review"]}
        self.assertEqual(rows["2"]["target_visibility"], "matching_shared")
        self.assertEqual(rows["3"]["target_visibility"], "count_confirmed_absence")
        self.assertEqual(rows["4"]["target_visibility"], "unverified")
        self.assertTrue(rows["4"]["uncertain_membership"])
        self.assertFalse(rows["2"]["uncertain_membership"])
        self.assertFalse(plan["safe_to_apply"])


    def test_documented_port_security_dependencies(self):
        from aruba_central.advanced_review import explicit_references
        body = {"profile-name": "Access", "aaa-profile": "dot1x", "fault-monitor-profile": "link",
                "macsec-policy": "secure", "mka-policy": "keys", "nd-snooping-profile": "ipv6",
                "dfp-profile": "fingerprint"}
        refs = {(module, name) for module, name, _ in explicit_references(body, module="sw-port-profiles")}
        self.assertEqual(refs, {("aaa-profile", "dot1x"), ("fault-monitor", "link"),
                                ("macsec", "secure"), ("mka", "keys"),
                                ("nd-snooping", "ipv6"), ("devicefingerprinting-profile", "fingerprint")})
        self.assertEqual(list(explicit_references({"profile-name": "fingerprint"}, module="devicefingerprinting-interface")),
                         [("devicefingerprinting-profile", "fingerprint", ("profile-name",))])
        self.assertFalse(list(explicit_references({"aaa-profile": "dot1x"}, module="unqualified")))


    def test_aaa_references_preserve_list_members_and_unresolved_values(self):
        from aruba_central.advanced_review import explicit_references
        body = {"authentication": {"dpp-netaccess-default-role": "guest",
                                  "dpp-netaccess-server-group": "radgrp",
                                  "rfc3576-server-list": ["coa-a", "coa-b", None]},
                "authorization": {"acct-server-group": "acctgrp"},
                "rfc3576-profile": "legacy-coa"}
        references = list(explicit_references(body, module="aaa-profile"))
        self.assertIn(("roles", "guest", ("authentication", "dpp-netaccess-default-role")), references)
        self.assertIn(("server-groups", "radgrp", ("authentication", "dpp-netaccess-server-group")), references)
        self.assertIn(("server-groups", "acctgrp", ("authorization", "acct-server-group")), references)
        self.assertIn(("auth-servers", "coa-a", ("authentication", "rfc3576-server-list", 0)), references)
        self.assertIn(("auth-servers", "coa-b", ("authentication", "rfc3576-server-list", 1)), references)
        self.assertIn(("auth-servers", None, ("authentication", "rfc3576-server-list", 2)), references)
        self.assertIn(("auth-servers", "legacy-coa", ("rfc3576-profile",)), references)
        self.assertEqual(list(explicit_references({"rfc3576-server-list": "unexpected"}, module="aaa-profile")),
                         [("auth-servers", None, ("rfc3576-server-list",))])
        self.assertFalse(list(explicit_references({"rfc3576-server-list": ["coa"]}, module="unqualified")))


    def test_duplicate_groups_preserve_separate_usage_after_indexing(self):
        from aruba_central.advanced_review import library_usage
        profiles = {name: {"profile-name": name, "enable": value}
                    for name, value in (("a", True), ("b", True), ("c", False), ("d", False))}
        rows = [{"profile-type": "sw-port-profiles", "profile-instance": name,
                 "device-function": "ACCESS_SWITCH", "scope-id": str(i)}
                for i, name in enumerate(("a", "c", "c"), 1)]
        bundle = {"results": {}, "library": {"modules": {"sw-port-profiles": view(profiles)},
                   "assignments": {"status": "response_received", "rows": rows}}}
        groups = advanced_analysis(bundle)["library_duplicates"]
        self.assertEqual([g["identities"] for g in groups], [["a", "b"], ["c", "d"]])
        self.assertEqual(groups[0]["usage"]["a"]["assignment_count"], 1)
        self.assertEqual(groups[1]["usage"]["c"]["assignment_count"], 2)
        self.assertEqual(groups[0]["suggested_keep"], "a")
        self.assertEqual(groups[1]["suggested_keep"], "c")
        self.assertEqual(library_usage(bundle, "sw-port-profiles", [], []), {})


    def test_policy_named_objects_are_context_specific_dependencies(self):
        from aruba_central.advanced_review import explicit_references
        body = {"security-policy": {"policy-rule": [
            {"condition": {"services": {"net-service": "dns-service"},
                           "transport-fields": {"destination-port-net-group": "ports"},
                           "source": {"role-options": {"net-group": "source-group"}},
                           "destination": {"role-options": {"net-group": "destination-group"},
                                           "address-group": "unqualified-family"}}},
            {"condition": {"services": {"net-service": None}}}
        ]}, "net-service": "unrelated"}
        refs = list(explicit_references(body, module="policies"))
        self.assertEqual({(m, v) for m, v, _ in refs}, {
            ("net-services", "dns-service"), ("net-groups", "ports"),
            ("net-groups", "source-group"), ("net-groups", "destination-group"),
            ("net-services", None)})
        self.assertIn(("net-services", "dns-service",
                       ("security-policy", "policy-rule", 0, "condition", "services", "net-service")), refs)
        self.assertFalse(list(explicit_references(body, module="unqualified")))


    def test_network_group_exclusion_counts_as_library_usage(self):
        from aruba_central.advanced_review import explicit_references, library_usage
        body = {"name": "parent", "exclude": "child", "items": [{"exclude": "unrelated"}]}
        self.assertEqual(list(explicit_references(body, module="net-groups")),
                         [("net-groups", "child", ("exclude",))])
        self.assertFalse(list(explicit_references(body, module="unqualified")))
        self.assertEqual(list(explicit_references({"exclude": {}}, module="net-groups")),
                         [("net-groups", None, ("exclude",))])
        profiles = {"parent": body, "child": {"name": "child", "invert": False}}
        bundle = {"results": {}, "library": {"modules": {
            "net-groups": {"status": "list_parsed", "profiles": profiles}}}}
        refs = advanced_analysis(bundle)["references"]
        usage = library_usage(bundle, "net-groups", ["child"], refs)["child"]
        self.assertEqual(usage["reference_count"], 1)
        self.assertEqual(usage["definition_reference_count"], 1)
        self.assertEqual(usage["reference_devices"], 0)
        self.assertFalse(usage["coverage_complete"])


    def test_server_membership_and_individual_dependencies_preserve_conflicts(self):
        from aruba_central.advanced_review import explicit_references, library_usage, preferred_duplicate
        group = {"name": "group", "servers": [{"server-name": "a", "position": 1}]}
        self.assertEqual(list(explicit_references(group, module="server-groups")),
                         [("auth-servers", "a", ("servers", 0, "server-name"))])
        self.assertEqual(list(explicit_references({"servers": [{"address": "x"}]}, module="server-groups")),
                         [("auth-servers", None, ("servers", 0, "server-name"))])
        self.assertFalse(list(explicit_references(group, module="unrelated")))
        servers = view({"a": {"name": "a", "enable": True}, "b": {"name": "b", "enable": True}})
        bundle = {"results": {}, "library": {"modules": {
            "server-groups": view({"group": group}), "auth-servers": servers},
            "assignments": {"status": "response_received", "rows": []}},
            "keyed_profile_details": {"profiles": {"Library": {"": {
                "server-groups": {"group": {"library": {"status": "identity_observed",
                    "profile": {"name": "group", "servers": [{"server-name": "b", "position": 1},
                                                               {"server-name": "a", "position": 2}]}}}}
            }}}}}
        result = advanced_analysis(bundle)
        refs = result["references"]
        self.assertEqual(len(refs), 3)
        self.assertEqual(sum(r.get("source_evidence") == "individual" for r in refs), 2)
        # Both collection and individual edges remain visible. None is
        # qualified when the source profile bodies themselves contradict.
        self.assertEqual(sum(bool(r.get("collection_conflict")) for r in refs), 3)
        self.assertTrue(all(r["source_body_conflict"] and not r["target_body_conflict"] for r in refs))
        self.assertEqual({r["status"] for r in refs}, {"conflicting_observation"})
        self.assertEqual({r["previous_status"] for r in refs}, {"definition_observed","conflicting_observation"})
        usage = library_usage(bundle, "auth-servers", ["a", "b"], refs)
        self.assertEqual(usage["a"]["conflicting_reference_count"], 1)
        self.assertEqual(usage["a"]["reference_count"], 1)
        self.assertEqual(usage["b"]["conflicting_reference_count"], 1)
        self.assertIsNone(preferred_duplicate(usage))
        self.assertFalse(result["safe_to_apply"])
        bundle["keyed_profile_details"]["profiles"]["Library"][""]["server-groups"]["group"]["library"] = {
            "status": "collection_only_sampled"}
        self.assertEqual(len(advanced_analysis(bundle)["references"]), 1)


    def test_library_visibility_and_retention_respect_individual_contradictions(self):
        from aruba_central.advanced_review import library_usage, preferred_duplicate, duplicate_migration_preview
        from aruba_central.retention_review import retention_comparison
        from aruba_central.library_usage_presentation import visibility_filter,device_visibility
        profiles={"a":{"profile-name":"a","enable":True},"b":{"profile-name":"b","enable":True}}
        shared={"aruba-annotation:object_type":"SHARED"}
        data={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"device","name":"Switch"}],
            "modules":{"sw-port-profiles":{"scope_results":[{"scope":"1","effective_view":{
                **view({"a":{**profiles["a"],"@":shared}}),"count_confirmed":True}}]}}}},
            "library":{"modules":{"sw-port-profiles":view(profiles)},"assignments":{"status":"response_received","rows":[
                {"profile-type":"sw-port-profiles","profile-instance":"a","scope-id":"1","device-function":"ACCESS_SWITCH"}]}}}
        baseline=library_usage(data,"sw-port-profiles",profiles,[])
        self.assertEqual(preferred_duplicate(baseline),"a")
        data["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"1":{"sw-port-profiles":{
            "a":{"effective":{"status":"identity_observed","profile":{"profile-name":"a","enable":False}}},
            "b":{"effective":{"status":"identity_observed","profile":profiles["b"]}}}}}}}
        usage=library_usage(data,"sw-port-profiles",profiles,[])
        self.assertEqual(usage["a"]["shared_devices"],[])
        self.assertEqual(usage["b"]["absent_devices"],[])
        self.assertEqual(len(usage["a"]["unknown_devices"]),1)
        self.assertEqual(visibility_filter(usage,"individual_conflicts"),{"a","b"})
        self.assertIn("Contradictory individual evidence",device_visibility(usage["a"]))
        self.assertIsNone(preferred_duplicate(usage))
        self.assertEqual(retention_comparison(usage,None)["short_reason"],"Conflicting profile evidence")
        plan=duplicate_migration_preview("sw-port-profiles",usage,"a",bundle=data)
        self.assertEqual(plan["recipient_review"][0]["target_visibility"],"individual_evidence_conflict")


    def test_reference_edges_retain_both_ends_but_withhold_positive_status_on_contradiction(self):
        from aruba_central.advanced_review import advanced_analysis
        from aruba_central.central_tool import canonical
        from copy import deepcopy
        p="ACCESS_SWITCH"
        port={"name":"1","sw-profile":"p"}
        profile={"profile-name":"p","enable":True}
        def captured(profiles):
            return {"status":"list_parsed","count_confirmed":True,"profiles":profiles}
        data={"results":{p:{"scopes":[{"id":"1","kind":"device","name":"Switch"}],"modules":{
            "ethernet-interfaces":{"scope_results":[{"scope":"1","local_view":captured({"1":port}),"effective_view":captured({"1":port})}]},
            "sw-port-profiles":{"scope_results":[{"scope":"1","effective_view":captured({"p":profile})}]}}}}}
        baseline=advanced_analysis(data)["references"]
        self.assertEqual({r["status"] for r in baseline},{"observed","definition_observed"})
        data["keyed_profile_details"]={"profiles":{p:{"1":{"sw-port-profiles":{"p":{"effective":{"status":"identity_observed","profile":{"profile-name":"p","enable":False}}}},
            "ethernet-interfaces":{"1":{"local":{"status":"identity_observed","profile":{"name":"1","enable":False}}}}}}}}
        refs=advanced_analysis(data)["references"]
        self.assertEqual(len(refs),len(baseline))
        self.assertTrue(all(r["status"]=="conflicting_observation" and r["target_body_conflict"] for r in refs))
        self.assertTrue(next(r for r in refs if r["source_view"]=="saved")["source_body_conflict"])
        self.assertFalse(next(r for r in refs if r["source_view"]=="effective")["source_body_conflict"])
        data["keyed_profile_details"]["profiles"][p]["1"]["sw-port-profiles"]["p"]["effective"]["status"]="collection_only_sampled"
        refs=advanced_analysis(data)["references"]
        self.assertEqual(next(r for r in refs if r["source_view"]=="effective")["status"],"observed")
        self.assertEqual(next(r for r in refs if r["source_view"]=="saved")["status"],"conflicting_observation")

    def test_target_absence_requires_count_confirmation_and_keyed_vlan_dependencies_are_retained(self):
        from aruba_central.advanced_review import target_reference_evidence
        self.assertEqual(target_reference_evidence(view({}),"missing"),("unresolved","target_collection_incomplete"))
        self.assertEqual(target_reference_evidence({**view({}),"count_confirmed":True},"missing"),("not_observed","count_confirmed_absence"))
        self.assertEqual(target_reference_evidence({},"missing"),("unresolved","target_view_unqualified"))
        self.assertEqual(target_reference_evidence(view({"missing":{}}),"missing"),("observed","identity_observed"))
        self.assertEqual(target_reference_evidence(view({}),None),("unresolved","identity_unqualified"))
        p="ACCESS_SWITCH"
        port={"name":"1","switchport":{"access-vlan":10}}
        data={"results":{p:{"scopes":[{"id":"1","kind":"device"}],"modules":{
            "ethernet-interfaces":{"scope_results":[{"scope":"1","effective_view":view({"1":port})}]},
            "layer2-vlan":{"scope_results":[{"scope":"1","effective_view":view({"10":{"vlan":10}})}]}}}},
            "keyed_profile_details":{"profiles":{p:{"1":{"ethernet-interfaces":{"1":{"effective":{
                "status":"identity_observed","profile":{"name":"1","switchport":{"access-vlan":20}}}}}}}}}}
        refs=advanced_analysis(data)["references"]
        self.assertEqual({r["target"] for r in refs},{"10","20"})
        self.assertTrue(all(r["status"]=="conflicting_observation" for r in refs))
        direct=next(r for r in refs if r["target"]=="20")
        self.assertEqual(direct["source_evidence"],"individual")
        self.assertEqual(direct["target_evidence"],"target_collection_incomplete")
        self.assertEqual(next(r for r in refs if r["target"]=="10")["target_evidence"],"identity_observed")

    def test_saved_and_individual_vlan_interface_identity_dependencies_match(self):
        vlan={"vlan":10}
        interface={"vlan":10}
        data={"results":{},"library":{"modules":{"layer2-vlan":view({"10":vlan}),
            "vlan-interfaces":view({"10":interface})}},
            "keyed_profile_details":{"profiles":{"Library":{"":{"vlan-interfaces":{
                "10":{"library":{"status":"identity_observed","profile":interface}}}}}}}}
        refs=advanced_analysis(data)["references"]
        identity_refs=[r for r in refs if r["path"]==["identity"]]
        self.assertEqual(len(identity_refs),1)
        self.assertEqual(identity_refs[0]["target"],"10")
        self.assertEqual(identity_refs[0]["status"],"definition_observed")

    def test_port_conversion_and_library_matching_retain_contradictions(self):
        p="ACCESS_SWITCH"
        settings={"switchport":{"access-vlan":10}}
        ports={str(i):{"name":str(i),**settings} for i in (1,2)}
        lib={n:{"profile-name":n,**settings} for n in ("a","b")}
        data={"results":{p:{"scopes":[{"id":"1","kind":"device","name":"Switch"}],"modules":{
            "ethernet-interfaces":{"scope_results":[{"scope":"1","local_view":view(ports),"effective_view":view(ports)}]},
            "sw-port-profiles":{"scope_results":[{"scope":"1","effective_view":view({"b":lib["b"]})}]}}}},
            "library":{"modules":{"sw-port-profiles":view(lib)}}}
        def read(profile):
            return {"status":"identity_observed","profile":profile}
        data["keyed_profile_details"]={"profiles":{
            p:{"1":{"ethernet-interfaces":{"1":{"local":read({"name":"1","enable":False})}},
                    "sw-port-profiles":{"b":{"effective":read({"profile-name":"b","enable":False})}}}},
            "Library":{"":{"sw-port-profiles":{"a":{"library":read({"profile-name":"a","enable":False})}}}}}}
        group=advanced_analysis(data)["port_groups"][0]
        self.assertEqual([m["identity"] for m in group["matching_library_profiles"]],["b"])
        self.assertEqual([m["identity"] for m in group["conflicting_library_matches"]],["a"])
        self.assertEqual(group["matching_library_profiles"][0]["visibility"][0]["status"],"individual_evidence_conflict")
        conversion={r["port"]:r for r in group["conversion_review"]}
        self.assertEqual(conversion["1"]["status"],"individual_evidence_conflict")
        self.assertEqual(conversion["2"]["status"],"exact_saved_effective_match")
        self.assertIn("local",conversion["1"]["individual_conflicts"])
        self.assertFalse(group["safe_to_apply"])


    def test_scope_precedence_does_not_qualify_conflicting_individual_observations(self):
        p="ACCESS_SWITCH"
        scopes=[{"id":"1","kind":"global","name":"Global"},{"id":"2","kind":"site","name":"Site","metadata":{"id":2}},
                {"id":"3","kind":"device","name":"Switch","metadata":{"siteId":2}}]
        ann={"aruba-annotation:inherited":False,"aruba-annotation:object_type":"LOCAL"}
        def captured(name,inherited=False):
            return {"status":"list_parsed","count_confirmed":True,"profiles":{"10":{"vlan":10,"name":name,
                "@":{**ann,"aruba-annotation:inherited":inherited}}}}
        data={"results":{p:{"scopes":scopes,"modules":{"layer2-vlan":{"scope_results":[
            {"scope":"1","effective_view":captured("Global")},
            {"scope":"2","effective_view":captured("Office")},
            {"scope":"3","effective_view":captured("Office",True)}]}}}}}
        self.assertEqual(len(advanced_analysis(data)["shadowed"]),1)
        data["keyed_profile_details"]={"profiles":{p:{"2":{"layer2-vlan":{"10":{"effective":{
            "status":"identity_observed","profile":{"vlan":10,"name":"Other"}}}}}}}}
        report=advanced_analysis(data)
        self.assertFalse(report["shadowed"])
        self.assertEqual(report["precedence_conflicts"][0]["conflicting_scope"],"2")
        data["keyed_profile_details"]["profiles"][p]["1"]=data["keyed_profile_details"]["profiles"][p].pop("2")
        report=advanced_analysis(data)
        self.assertFalse(report["shadowed"])
        self.assertEqual(report["precedence_conflicts"][0]["conflicting_scope"],"1")
        self.assertIn("effective",report["precedence_conflicts"][0]["individual_conflict"])
        # A committed contradiction must also withhold the same source claim.
        site=data["results"][p]["modules"]["layer2-vlan"]["scope_results"][1]
        site["local_view"]=captured("Office")
        data["keyed_profile_details"]["profiles"][p]={"2":{"layer2-vlan":{"10":{"local":{
            "status":"identity_observed","profile":{"vlan":10,"name":"Other"}}}}}}
        report=advanced_analysis(data)
        self.assertFalse(report["shadowed"])
        self.assertEqual(report["precedence_conflicts"][0]["conflicting_scope"],"2")
        self.assertIn("local",report["precedence_conflicts"][0]["individual_conflict"])
        self.assertFalse(report["safe_to_apply"])

    def test_documented_wlan_vlan_selector_and_gvrp_mode_are_context_specific(self):
        from aruba_central.advanced_review import profile_reference_observations
        def refs(module, body):
            return list(profile_reference_observations(module,"test",body,{}))
        self.assertEqual(refs("wlan-ssids",{"vlan-selector":"NAMED_VLAN","vlan-name":"guest"}),
                         [("named-vlan","guest",["vlan-name"])])
        self.assertEqual(refs("wlan-ssids",{"vlan-selector":"VLAN_RANGES","vlan-id-range":["10-11","20"]}),
                         [("layer2-vlan","10",["vlan-id-range"]),("layer2-vlan","11",["vlan-id-range"]),("layer2-vlan","20",["vlan-id-range"])])
        self.assertEqual(refs("wlan-ssids",{"vlan-selector":"VLAN_RANGES","vlan-id-range":["invalid"]}),
                         [("layer2-vlan",None,["vlan-id-range"])])
        conflict=refs("wlan-ssids",{"vlan-selector":"NAMED_VLAN","vlan-name":"guest","vlan-id-range":["10"]})
        self.assertTrue(all(target is None for _,target,_ in conflict))
        self.assertTrue(refs("other",{"vlan-selector":"NAMED_VLAN","vlan-name":"guest"}))
        self.assertEqual(refs("ethernet-interfaces",{"unknown-vlans":"LEARN"}),[])
        self.assertEqual(refs("ethernet-interfaces",{"unknown-vlans":"unsupported"}),[("layer2-vlan",None,["unknown-vlans"])])
        self.assertEqual(refs("other",{"unknown-vlans":"LEARN"}),[("layer2-vlan",None,["unknown-vlans"])])

    def test_named_vlan_mapping_distinguishes_ranges_alias_and_ambiguous_shapes(self):
        from aruba_central.advanced_review import profile_reference_observations
        def refs(body, module="named-vlan"):
            return list(profile_reference_observations(module,"test",body,{}))
        self.assertEqual(refs({"vlan":{"vlan-id-ranges":["10-11","20"]}}),
                         [("layer2-vlan","10",["vlan","vlan-id-ranges"]),
                          ("layer2-vlan","11",["vlan","vlan-id-ranges"]),
                          ("layer2-vlan","20",["vlan","vlan-id-ranges"])])
        self.assertEqual(refs({"vlan":{"vlan-alias":"guest-pool"}}),
                         [("aliases","guest-pool",["vlan","vlan-alias"])])
        self.assertEqual(refs({"vlan":{"vlan-id-ranges":["invalid"]}}),
                         [("layer2-vlan",None,["vlan","vlan-id-ranges"])])
        self.assertEqual(refs({"vlan":{"vlan-alias":None}}),
                         [("aliases",None,["vlan","vlan-alias"])])
        self.assertTrue(all(t is None for _,t,_ in refs({"vlan":{"vlan-alias":"a","vlan-id-ranges":["10"]}})))
        self.assertTrue(all(t is None for _,t,_ in refs({"vlan":{"vlan-id-ranges":["10"]}},"other")))
        self.assertTrue(all(t is None for _,t,_ in refs({"vlan":{"vlan-id-ranges":["10"],"unknown":"x"}})))

    def test_explicit_ap_stp_and_role_vlan_fields_are_module_and_path_specific(self):
        from aruba_central.advanced_review import profile_reference_observations
        def refs(module,body):
            return list(profile_reference_observations(module,"test",body,{}))
        port={"switchport":{"allowed-vlan-selector":"VLAN_RANGES","trunk-vlan-ranges":["10-11"],"native-vlan":20}}
        self.assertEqual(set((m,t,tuple(p)) for m,t,p in refs("ap-port-profiles",port)),
                         {("layer2-vlan","10",("switchport","trunk-vlan-ranges")),
                          ("layer2-vlan","11",("switchport","trunk-vlan-ranges")),
                          ("layer2-vlan","20",("switchport","native-vlan"))})
        wildcard=refs("ap-port-profiles",{"switchport":{"allowed-vlan-selector":"VLAN_RANGES","trunk-vlan-all":True}})
        self.assertIn(("layer2-vlan",None,["switchport","trunk-vlan-all"]),wildcard)
        ambiguous=refs("ap-port-profiles",{"switchport":{"allowed-vlan-selector":"VLAN_RANGES","allowed-vlan-name":"x"}})
        self.assertTrue(all(t is None for _,t,_ in ambiguous))
        stp=refs("stp",{"rpvst-mstp-interconnect-vlan":10,"mstp":[{"mstp-vlans":"20-21"}],
                        "rpvst":[{"vlan":30,"vlan-log-state-transitions":True}]})
        self.assertEqual({t for _,t,_ in stp},{"10","20","21","30"})
        self.assertIn(("layer2-vlan",None,["rpvst-mstp-interconnect-vlan"]),refs("other",{"rpvst-mstp-interconnect-vlan":10}))
        role=refs("roles",{"vlan-parameters":{"named-vlan":"pool","trunk-native-vlan":10,
                   "wired-access-vlan-id":20,"trunk-allowed-vlans":"30-31","private-vlan-port-type":"SECONDARY"}})
        self.assertEqual({(m,t) for m,t,_ in role},{("named-vlan","pool"),("layer2-vlan","10"),
                           ("layer2-vlan","20"),("layer2-vlan","30"),("layer2-vlan","31")})
        self.assertIn(("layer2-vlan",None,["vlan-parameters","named-vlan"]),refs("other",{"vlan-parameters":{"named-vlan":"pool"}}))

    def test_explicit_gateway_named_vlan_selector_uses_mapping_namespace(self):
        from aruba_central.advanced_review import profile_reference_observations
        body={"name":"role","vlan-type":"VLAN_NAME","access-vlan-name":"pool"}
        def refs(profile, persona="Library", module="roles"):
            return list(profile_reference_observations(module,"role",profile,{},persona=persona))
        expected=[("named-vlan","pool",["access-vlan-name"])]
        for persona in ("Library","BRANCH_GW","MOBILITY_GW"):
            self.assertEqual(refs(body,persona),expected)
        for persona in ("ACCESS_SWITCH","CAMPUS_AP","MICROBRANCH_AP"):
            self.assertEqual(refs(body,persona),[("layer2-vlan",None,["access-vlan-name"])])
        self.assertNotIn(expected[0],refs({**body,"vlan-type":"VLAN_ID"}))
        self.assertNotIn(expected[0],refs({**body,"access-vlan-id":39}))
        self.assertNotIn(expected[0],refs(body,module="other"))
        self.assertEqual(refs({"vlan-type":"VLAN_NAME","access-vlan-name":None}),
                         [("named-vlan",None,["access-vlan-name"])])
        self.assertEqual(refs({"vlan-parameters":{"access-vlan-name":"pool"}}),
                         [("layer2-vlan",None,["vlan-parameters","access-vlan-name"])])

        bundle={"results":{},"library":{"modules":{
            "roles":view({"role":body}),
            "named-vlan":view({"pool":{"name":"pool","vlan":{"vlan-id-ranges":["39"]}}}),
            "layer2-vlan":view({"39":{"vlan":39,"name":"different"}})}}}
        result=advanced_analysis(bundle)
        role_refs=[r for r in result["references"] if r["source_module"]=="roles"]
        self.assertEqual(len(role_refs),1)
        self.assertEqual((role_refs[0]["target_module"],role_refs[0]["target"],role_refs[0]["status"]),
                         ("named-vlan","pool","definition_observed"))
        self.assertTrue(any(r["source_module"]=="named-vlan" and r["target_module"]=="layer2-vlan"
                            and r["target"]=="39" for r in result["references"]))
        self.assertFalse(result["safe_to_apply"])
        bundle["library"]["modules"]["named-vlan"]=view({})
        result=advanced_analysis(bundle)
        role_ref=next(r for r in result["references"] if r["source_module"]=="roles")
        self.assertEqual(role_ref["target_module"],"named-vlan")
        self.assertEqual(role_ref["status"],"unresolved")

    def test_wired_access_vlan_name_requires_exact_unique_numeric_target(self):
        from aruba_central.advanced_review import profile_reference_observations
        body={"vlan-parameters":{"wired-access-vlan-name":"exact","wired-access-vlan-id":37}}
        def refs(vlans):
            return list(profile_reference_observations("roles","role",body,vlans))
        self.assertIn(("layer2-vlan","37",["vlan-parameters","wired-access-vlan-name"]),
                      refs({"37":{"name":"exact"},"38":{"name":"EXACT"}}))
        for vlans in ({},{"37":{"name":"exact"},"38":{"name":"exact"}},{"invalid":{"name":"exact"}}):
            self.assertIn(("layer2-vlan",None,["vlan-parameters","wired-access-vlan-name"]),refs(vlans))

    def test_reference_value_shape_never_exports_the_field_value(self):
        from aruba_central.advanced_review import reference_value_shape
        for value,shape in ((None,"null"),("","empty_string"),(" ALL ","wildcard_string"),
                            ("private-vlan-name","nonempty_string"),(True,"boolean"),(42,"integer"),
                            ([],"empty_list"),(["all"],"wildcard_list"),(["1-20",30],"literal_list"),
                            ([{"private-key":"private-value"}],"object_list"),([None,30],"mixed_list"),
                            ({"private":"value"},"object")):
            self.assertEqual(reference_value_shape({"vlan":[{"value":value}]},["vlan",0,"value"]),shape)
        self.assertEqual(reference_value_shape({"vlan":[]},"vlan"),"missing_path")
        self.assertEqual(reference_value_shape({"vlan":[]},["vlan",0]),"missing_path")

    def test_ap_literal_ranges_without_selector_preserve_members_and_conflicts(self):
        from aruba_central.advanced_review import profile_reference_observations
        def refs(port):
            return list(profile_reference_observations("ap-port-profiles","ap",{"switchport":port},{}))
        self.assertEqual(refs({"trunk-vlan-ranges":["10-11",20]}),
                         [("layer2-vlan","10",["switchport","trunk-vlan-ranges"]),
                          ("layer2-vlan","11",["switchport","trunk-vlan-ranges"]),
                          ("layer2-vlan","20",["switchport","trunk-vlan-ranges"])])
        for port in ({"trunk-vlan-ranges":["invalid"]},
                     {"trunk-vlan-ranges":["10"],"allowed-vlan-selector":"NAMED_VLAN"},
                     {"trunk-vlan-ranges":["10"],"allowed-vlan-selector":None},
                     {"trunk-vlan-ranges":["10"],"allowed-vlan-name":"named"}):
            self.assertTrue(refs(port))
            self.assertTrue(all(target is None for _,target,_ in refs(port)))

    def test_empty_port_usage_review_never_claims_unused(self):
        from aruba_central.advanced_review import library_usage
        from aruba_central.library_usage_presentation import visibility_filter
        body = {"vlan": 20, "name": "Office", "is-l3-vlan": False}
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": [{"id": "1", "kind": "device"}],
            "modules": {"layer2-vlan": {"scope_results": [{"scope": "1", "effective_view": view({"20": body})}]}}}},
            "library": {"modules": {"layer2-vlan": view({"20": body})}},
            "operational_vlans": {"ACCESS_SWITCH": {"1": {"status": "response_received", "payload": {
                "vlans": [{"id": 20, "taggedPorts": [], "untaggedPorts": []}]}}}}}
        usage = library_usage(bundle, "layer2-vlan", ["20"], [])
        self.assertEqual(visibility_filter(usage, "empty_port_review"), {"20"})
        record = usage["20"]["empty_port_review_devices"][0]
        self.assertFalse(record["operational_vlan"]["usage_verified"])
        self.assertFalse(usage["20"]["coverage_complete"])
        ref = {"target_module": "layer2-vlan", "target": "20", "persona": "ACCESS_SWITCH",
               "scope": "1", "source_module": "ethernet-interfaces", "source": "1", "source_view": "effective"}
        self.assertEqual(visibility_filter(library_usage(bundle, "layer2-vlan", ["20"], [ref]), "empty_port_review"), set())
        bundle["operational_vlans"]["ACCESS_SWITCH"]["1"]["payload"]["vlans"][0].pop("untaggedPorts")
        self.assertEqual(visibility_filter(library_usage(bundle, "layer2-vlan", ["20"], []), "empty_port_review"), set())


    def test_library_usage_indexes_each_device_vlan_collection_once(self):
        from unittest.mock import patch
        from aruba_central.advanced_review import library_usage
        from aruba_central.central_tool import parse_reference_ids

        count = 24
        definitions = {str(i): {"vlan": i, "name": f"VLAN {i}", "is-l3-vlan": False}
                       for i in range(10, 10 + count)}
        sites = ["device-a", "device-b", "device-c"]
        per_device = [{"id": i, "taggedPorts": [], "untaggedPorts": []}
                      for i in range(10, 10 + count)]
        bundle = {
            "results": {"ACCESS_SWITCH": {
                "scopes": [{"id": sid, "kind": "device"} for sid in sites],
                "modules": {"layer2-vlan": {"scope_results": [
                    {"scope": sid, "effective_view": view(definitions)} for sid in sites]}}}},
            "library": {"modules": {"layer2-vlan": view(definitions)}},
            "operational_vlans": {"ACCESS_SWITCH": {
                sid: {"status": "response_received", "payload": {"vlans": per_device}}
                for sid in sites}},
        }
        with patch("aruba_central.central_tool.parse_reference_ids", wraps=parse_reference_ids) as parsed:
            usage = library_usage(bundle, "layer2-vlan", definitions, [])
        # Monitoring IDs are integers; the separate configured identity checks use strings.
        parsed_operational_rows = sum(type(call.args[0]) is int for call in parsed.call_args_list)
        self.assertEqual(parsed_operational_rows, count * len(sites))
        for record in usage.values():
            self.assertEqual(len(record["empty_port_review_devices"]), len(sites))
            self.assertFalse(record["coverage_complete"])

    def test_library_and_reference_absence_require_complete_pagination(self):
        from aruba_central.advanced_review import library_usage, target_reference_evidence
        from aruba_central.standard_evidence import conflicting_profiles
        from aruba_central.library_usage_presentation import device_visibility
        profile = {"profile-name": "p", "enable": True}
        captured = {"status": "list_parsed", "count_confirmed": True,
                    "pagination_status": "request_failed", "profiles": {}}
        rows = [{"scope": "1", "effective_view": captured}]
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": [{"id": "1", "kind": "device"}],
                  "modules": {"sw-port-profiles": {"scope_results": rows}}}},
                  "library": {"modules": {"sw-port-profiles": view({"p": profile})},
                  "assignments": {"status": "response_received", "rows": [
                      {"profile-type": "sw-port-profiles", "profile-instance": "p", "scope-id": True, "device-function": "ACCESS_SWITCH"}]}}}
        self.assertEqual(target_reference_evidence(captured, "p"), ("unresolved", "target_collection_incomplete"))
        usage = library_usage(bundle, "sw-port-profiles", ["p"], [])["p"]
        self.assertEqual(usage["assignment_count"], 0)
        self.assertEqual(usage["absent_devices"], [])
        self.assertEqual(len(usage["unknown_devices"]), 1)
        bundle["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {"1": {"sw-port-profiles": {"p": {
            "effective": {"status": "identity_observed", "profile": profile}}}}}}}
        self.assertEqual(conflicting_profiles(bundle, "ACCESS_SWITCH", "sw-port-profiles", "1", captured), {})
        usage = library_usage(bundle, "sw-port-profiles", ["p"], [])["p"]
        self.assertEqual(usage["unknown_devices"][0]["visibility_reason"], "individual_only")
        self.assertIn("Individual only", device_visibility(usage))
        captured["pagination_status"] = "complete"
        self.assertTrue(conflicting_profiles(bundle, "ACCESS_SWITCH", "sw-port-profiles", "1", captured))
        self.assertTrue(library_usage(bundle, "sw-port-profiles", ["p"], [])["p"]["individual_conflict_devices"])
        rows.append(rows[0])
        usage = library_usage(bundle, "sw-port-profiles", ["p"], [])["p"]
        self.assertEqual(usage["unknown_devices"][0]["visibility_reason"], "ambiguous_collection")
        self.assertEqual(usage["absent_devices"], [])
        self.assertFalse(usage["coverage_complete"])


class AmbiguousEngineeringCollectionTests(unittest.TestCase):
    def test_duplicate_source_and_target_collections_never_qualify_edges(self):
        from aruba_central.dependency_impact import dependency_impact
        persona = "ACCESS_SWITCH"
        def row(profiles):
            return {"scope": "1", "effective_view": view(profiles), "local_view": view(profiles)}
        bundle = {"results": {persona: {"scopes": [{"id": "1", "kind": "device", "name": "Switch"}],
            "modules": {
                "ethernet-interfaces": {"scope_results": [
                    row({"1": {"name": "1", "sw-profile": "a"}, "2": {"name": "2", "switchport": {"access-vlan": 10}}}),
                    row({"1": {"name": "1", "sw-profile": "b"}, "2": {"name": "2", "switchport": {"access-vlan": 10}},
                         "3": {"name": "3", "switchport": {"access-vlan": 10}}})]},
                "sw-port-profiles": {"scope_results": [row({"a": {"profile-name": "a"}, "b": {"profile-name": "b"}})]},
                "roles": {"scope_results": [row({"r": {"name": "r", "vlan-parameters": {"wired-access-vlan-id": 10}}})]},
                "layer2-vlan": {"scope_results": [row({"10": {"vlan": 10}}), row({"20": {"vlan": 20}})]}
            }}}}
        report = advanced_analysis(bundle)
        self.assertFalse(report["port_groups"])
        refs = report["references"]
        port_refs = [r for r in refs if r["source"] == "1" and r["target_module"] == "sw-port-profiles"]
        self.assertEqual({r["target"] for r in port_refs}, {"a", "b"})
        self.assertTrue(all(r["status"] == "conflicting_observation" and r["source_collection_ambiguous"] for r in port_refs))
        role_refs = [r for r in refs if r["source"] == "r" and r["target_module"] == "layer2-vlan"]
        self.assertTrue(role_refs)
        self.assertTrue(all(r["status"] == "conflicting_observation" and r["target_collection_ambiguous"] for r in role_refs))
        self.assertFalse(dependency_impact(refs, "sw-port-profiles", "a")["paths"])
        self.assertTrue(any(r["module"] == "ethernet-interfaces" and r["status"] == "ambiguous_collection"
                            for r in report["coverage"]))


class InterfaceVRFDependencyTests(unittest.TestCase):
    def test_documented_vrf_references_are_exact_and_context_bound(self):
        from aruba_central.advanced_review import explicit_references
        from aruba_central.dependency_impact import dependency_impact
        modules=("ethernet-interfaces","portchannels","vlan-interfaces","loopback-interfaces")
        for module in modules:
            self.assertEqual(list(explicit_references({"vrf-forwarding":"Corporate"},module=module)),
                             [("vrfs","Corporate",("vrf-forwarding",))])
            self.assertEqual(list(explicit_references({"vrf-forwarding":[]},module=module)),
                             [("vrfs",None,("vrf-forwarding",))])
            self.assertFalse(list(explicit_references({"description":"vrf-forwarding"},module=module)))
            self.assertFalse(list(explicit_references({"unknown":{"vrf-forwarding":"Corporate"}},module=module)))
        self.assertFalse(list(explicit_references({"vrf-forwarding":"Corporate"},module="unqualified")))
        def captured(profiles):
            return {"scope":"1","effective_view":view(profiles)}
        persona="ACCESS_SWITCH"
        bundle={"results":{persona:{"scopes":[{"id":"1","kind":"device","name":"Switch"}],
            "modules":{**{module:{"scope_results":[captured({"10":{"vrf-forwarding":"Corporate"}})]}
                           for module in modules},
                       "vrfs":{"scope_results":[captured({"Corporate":{"name":"Corporate"}})]}}}}}
        refs=advanced_analysis(bundle)["references"]
        vrf_refs=[r for r in refs if r["target_module"]=="vrfs"]
        self.assertEqual(len(vrf_refs),4)
        self.assertTrue(all(r["status"]=="observed" for r in vrf_refs))
        impact=dependency_impact(refs,"vrfs","Corporate")
        self.assertEqual({r["module"] for r in impact["paths"] if r["direction"]=="consumers"},set(modules))
        bundle["results"][persona]["modules"]["vrfs"]["scope_results"].append(captured({}))
        refs=advanced_analysis(bundle)["references"]
        self.assertTrue(all(r["status"]=="conflicting_observation" for r in refs if r["target_module"]=="vrfs"))
        self.assertFalse(dependency_impact(refs,"vrfs","Corporate")["paths"])


class AmbiguousMigrationRecipientTests(unittest.TestCase):
    def test_ambiguous_scope_cannot_be_known_migration_recipient(self):
        from aruba_central.bulk_review import source_recipient_evidence
        from aruba_central.migration_review import migration_recipient_review
        persona = "ACCESS_SWITCH"
        scopes = [{"id":"1","kind":"global"},{"id":"2","kind":"device","name":"A"},
                  {"id":"2","kind":"device","name":"B"},{"id":"3","kind":"device"}]
        entry = {"scopes":scopes}
        sources = [{"scope":"2","kind":"device"}]
        for _ in range(2):
            result = source_recipient_evidence(entry,sources)
            self.assertFalse(result["known"])
            self.assertEqual({r["scope"] for r in result["unknown"]},{"2","3"})
            bundle = {"results":{persona:entry}}
            usage = {"keep":{"shared_devices":[{"persona":persona,"scope":"2"}]},
                     "old":{}}
            assignments = [{"persona":persona,"scope":"2","from":"old"}]
            result = migration_recipient_review(bundle,usage,"keep",assignments,[],[])
            self.assertTrue(result["unresolved_recipient_observations"])
            self.assertTrue(all(r["uncertain_membership"] for r in result["recipient_review"]))
            self.assertEqual({r["target_visibility"] for r in result["recipient_review"]},{"unverified"})
            scopes.reverse()


class ServiceVRFReferenceTests(unittest.TestCase):
    def test_service_vrf_paths_are_schema_specific(self):
        from aruba_central.advanced_review import explicit_references
        self.assertEqual(list(explicit_references({"vrf":"Time","other":{"vrf":"unrelated"}},module="ntp")),
                         [("vrfs","Time",("vrf",))])
        self.assertEqual(list(explicit_references({"resolver":[{"vrf":"Mgmt"},{"vrf":None}],
                         "vrf":"unrelated"},module="dns")),
                         [("vrfs","Mgmt",("resolver",0,"vrf")),("vrfs",None,("resolver",1,"vrf"))])
        self.assertEqual(list(explicit_references({"vrf":["Mgmt","Data",False]},module="snmp")),
                         [("vrfs","Mgmt",("vrf",0)),("vrfs","Data",("vrf",1)),("vrfs",None,("vrf",2))])
        self.assertEqual(list(explicit_references({"vrf":"Mgmt"},module="snmp")),
                         [("vrfs",None,("vrf",))])
        self.assertFalse(list(explicit_references({"vrf":"Mgmt"},module="unqualified")))
        self.assertFalse(list(explicit_references({},module="ntp")))

    def test_vrf_impact_preserves_service_context(self):
        from aruba_central.dependency_impact import dependency_impact
        persona="ACCESS_SWITCH"
        bodies={"dns":{"resolver":[{"vrf":"Mgmt"}]},"ntp":{"vrf":"Mgmt"},"snmp":{"vrf":["Mgmt"]}}
        def captured(profiles):
            return {"scope":"1","effective_view":view(profiles)}
        bundle={"results":{persona:{"scopes":[{"id":"1","kind":"device"}],
            "modules":{**{module:{"scope_results":[captured({"profile":body})]}
                           for module,body in bodies.items()},
                       "vrfs":{"scope_results":[captured({"Mgmt":{"name":"Mgmt"}})]}}}}}
        report=advanced_analysis(bundle)
        paths=dependency_impact(report["references"],"vrfs","Mgmt")["paths"]
        self.assertEqual({r["module"] for r in paths if r["direction"]=="consumers"},set(bodies))
        self.assertTrue(all(r["status"]=="observed" for r in report["references"] if r["target_module"]=="vrfs"))


class AmbiguousReferenceScopeTests(unittest.TestCase):
    def test_duplicate_scope_identity_is_not_a_resolved_dependency_context(self):
        from aruba_central.dependency_impact import dependency_impact
        persona="ACCESS_SWITCH"
        bundle={"results":{persona:{"scopes":[{"id":"1","kind":"device"},{"id":"1","kind":"site"}],
             "modules":{"ntp":{"scope_results":[{"scope":"1","effective_view":view({"time":{"vrf":"Mgmt"}})}]},
                        "vrfs":{"scope_results":[{"scope":"1","effective_view":view({"Mgmt":{"name":"Mgmt"}})}]}}}}}
        refs=advanced_analysis(bundle)["references"]
        relevant=[r for r in refs if r["target_module"]=="vrfs"]
        self.assertTrue(relevant)
        self.assertTrue(all(r["status"]=="conflicting_observation" and r["scope_identity_ambiguous"] for r in relevant))
        self.assertFalse(dependency_impact(refs,"vrfs","Mgmt")["paths"])
        bundle["results"][persona]["scopes"].reverse()
        refs=advanced_analysis(bundle)["references"]
        self.assertTrue(all(r["status"]=="conflicting_observation" for r in refs if r["target_module"]=="vrfs"))


class MigrationVisibilityConflictTests(unittest.TestCase):
    def test_contradictory_target_visibility_is_not_last_wins(self):
        from aruba_central.migration_review import migration_recipient_review
        persona="ACCESS_SWITCH"
        bundle={"results":{persona:{"scopes":[{"id":"1","kind":"device","name":"Actual"}]}}}
        row={"persona":persona,"scope":"1","name":"Stale"}
        usage={"old":{"shared_devices":[row]},"keep":{"shared_devices":[row],"absent_devices":[row]}}
        result=migration_recipient_review(bundle,usage,"keep",[],[],[])["recipient_review"][0]
        self.assertEqual(result["target_visibility"],"individual_evidence_conflict")
        self.assertEqual(result["target_visibility_observations"],["count_confirmed_absence","matching_shared"])
        self.assertEqual(result["name"],"Actual")


class ApInterfaceProfileDependencyTests(unittest.TestCase):
    def test_explicit_ap_interface_profile_mappings(self):
        from aruba_central.advanced_review import explicit_references
        body = {"name": "template", "ap": {"uplink-port-profile": "uplink",
                "ap-downlink-port-map": [{"port-name": "eth1", "port-profile": "downlink"},
                                         {"port-name": "eth2", "port-profile": None}],
                "unrelated": {"port-profile": "not-a-reference"}},
                "unrelated": {"uplink-port-profile": "other"}}
        self.assertEqual(list(explicit_references(body, module="interface-profiles")), [
            ("ap-port-profiles", "uplink", ("ap", "uplink-port-profile")),
            ("ap-port-profiles", "downlink", ("ap", "ap-downlink-port-map", 0, "port-profile")),
            ("ap-port-profiles", None, ("ap", "ap-downlink-port-map", 1, "port-profile"))])
        self.assertFalse(list(explicit_references(body, module="unrelated")))

    def test_interface_template_references_reach_effective_and_library_graph(self):
        scope = {"id": "1", "kind": "device", "name": "AP"}
        port = {"profile-name": "wired"}
        template = {"name": "template", "ap": {"uplink-port-profile": "wired"}}
        def module(profiles):
            return {"scope_results": [{"scope": "1", "effective_view": view(profiles)}]}
        bundle = {"results": {"CAMPUS_AP": {"scopes": [scope], "modules": {
            "ap-port-profiles": module({"wired": port}),
            "interface-profiles": module({"template": template})}}},
            "library": {"modules": {"ap-port-profiles": view({"wired": port}),
                                    "interface-profiles": view({"template": template})}}}
        refs = [r for r in advanced_analysis(bundle)["references"]
                if r["source_module"] == "interface-profiles" and r["target_module"] == "ap-port-profiles"]
        self.assertEqual({(r["source_view"], r["status"], r["target"]) for r in refs},
                         {("effective", "observed", "wired"), ("library", "definition_observed", "wired")})
