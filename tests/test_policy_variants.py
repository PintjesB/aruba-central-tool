import unittest
from aruba_central.policy_variants import policy_variants


class PolicyVariantTests(unittest.TestCase):
    def test_groups_bodies_with_device_function_and_evidence_coverage(self):
        def view(profiles, confirmed=True):
            return {"status": "list_parsed", "count_confirmed": confirmed, "profiles": profiles}
        scopes = [{"id": str(n), "kind": "device", "name": "Device " + str(n)} for n in range(1, 6)]
        def row(n, profile):
            return {"scope": str(n), "effective_view": profile}
        profiles = {"scope_results": [
            row(1, view({"20": {"vlan": 20, "name": "Office"}})),
            row(2, view({"20": {"vlan": 20, "name": "Office", "@": {"source": "different annotation"}}})),
            row(3, view({"20": {"vlan": 20, "name": "Guest"}})),
            row(4, view({})), row(5, view({}, False))]}
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": scopes, "modules": {"layer2-vlan": profiles}}}}
        result = policy_variants(bundle)
        self.assertEqual(len(result), 1)
        finding = result[0]
        self.assertEqual(finding["status"], "explicit_differences")
        self.assertEqual([len(v["devices"]) for v in finding["variants"]], [2, 1])
        self.assertEqual(finding["present_count"], 3)
        self.assertEqual(finding["absent"][0]["scope"], "4")
        self.assertEqual(finding["unknown"][0]["scope"], "5")
        self.assertFalse(finding["safe_to_apply"])

    def test_missing_fields_are_not_confirmed_setting_differences(self):
        scopes = [{"id": str(n), "kind": "device"} for n in (1, 2)]
        views = [{"scope": "1", "effective_view": {"status": "list_parsed", "profiles": {"p": {"name": "p", "enable": True}}}},
                 {"scope": "2", "effective_view": {"status": "list_parsed", "profiles": {"p": {"name": "p"}}}}]
        bundle = {"results": {"ACCESS_SWITCH": {"scopes": scopes, "modules": {"roles": {"scope_results": views}}}}}
        self.assertEqual(policy_variants(bundle)[0]["status"], "field_evidence_differs")


    def test_variant_membership_and_conflicting_bodies_remain_separate(self):
        from test_configuration_history import snapshot
        data=snapshot("Other")
        data["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"4":{"layer2-vlan":{"20":{
            "effective":{"status":"identity_observed","profile":{"vlan":20,"name":"Contradiction"}}}}}}}}
        row=policy_variants(data)[0]
        self.assertEqual(row["status"],"individual_evidence_conflict")
        self.assertEqual(row["present_count"],1)
        self.assertEqual([r["scope"] for r in row["individual_conflicts"]],["4"])
        self.assertEqual(row["membership_distribution"]["site"],[{"scope":"2","name":"Site","variant_numbers":[1]}])
        self.assertEqual([r["scope"] for r in row["unknown"]],["5"])
        data["keyed_profile_details"]={}
        row=policy_variants(data)[0]
        self.assertEqual(row["status"],"explicit_differences")
        self.assertEqual(row["membership_distribution"]["site"][0]["variant_numbers"],[1,2])

    def test_cross_function_comparison_preserves_function_identity_and_unknowns(self):
        def entry(persona, name):
            return {"scopes": [{"id": "1", "kind": "device", "name": persona},
                               {"id": "2", "kind": "device"}],
                    "modules": {"layer2-vlan": {"scope_results": [
                        {"scope": "1", "effective_view": {"status": "list_parsed", "count_confirmed": True,
                         "profiles": {"20": {"vlan": 20, "name": name}}}},
                        {"scope": "2", "effective_view": {"status": "list_parsed", "profiles": {}}}]}}}
        bundle = {"results": {"ACCESS_SWITCH": entry("Switch", "Office"),
                              "CAMPUS_AP": entry("AP", "Wireless")}}
        result = policy_variants(bundle)
        self.assertEqual(len(result), 1)
        row = result[0]
        self.assertEqual(row["comparison_kind"], "cross_function")
        self.assertEqual(row["present_count"], 2)
        self.assertEqual(row["status"], "cross_function_body_difference")
        self.assertEqual(len(row["comparisons"]), 1)
        self.assertEqual({(d["persona"], d["scope"]) for d in row["unknown"]},
                         {("ACCESS_SWITCH", "2"), ("CAMPUS_AP", "2")})
        self.assertFalse(row["applicability_verified"])
        self.assertFalse(row["safe_to_apply"])
        bundle["results"]["CAMPUS_AP"] = entry("AP", "Office")
        self.assertEqual(policy_variants(bundle), [])
        bundle["results"]["CAMPUS_AP"] = entry("AP", "Wireless")
        bundle["keyed_profile_details"] = {"profiles": {"CAMPUS_AP": {"1": {"layer2-vlan": {"20": {
            "effective": {"status": "identity_observed", "profile": {"vlan": 20, "name": "Contradiction"}}}}}}}}
        self.assertFalse(any(r.get("comparison_kind") == "cross_function" for r in policy_variants(bundle)))

    def test_workspace_prioritizes_explicit_variants_and_preserves_original_indices(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from aruba_central.config_app import Workspace
        from test_consolidation import fixture
        def group(identity, explicit):
            first={"name":identity,"enable":True}
            second={"name":identity}
            if explicit:
                second["enable"]=False
            return {"persona":"ACCESS_SWITCH","module":"roles","identity":identity,
                    "variants":[{"body":first,"devices":[]},{"body":second,"devices":[]}],
                    "present_count":2,"unknown":[],"individual_conflicts":[],
                    "status":"explicit_differences" if explicit else "field_evidence_differs"}
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            workspace=Workspace(directory)
            data={"references":[],"shadowed":[],"port_groups":[],"library_duplicates":[]}
            with patch.object(workspace,"advanced_snapshot",return_value=data), \
                 patch.object(workspace,"policy_snapshot",side_effect=lambda bundle,kind:
                    [group("Missing field",False),group("Explicit change",True)] if kind=="variants" else []):
                html=workspace.advanced({"snapshot":name,"workflow":"variants"})
            self.assertIn("1 groups with returned differences or unresolved conflicts",html)
            self.assertIn("Evidence-only variant groups (1)",html)
            self.assertLess(html.index("<strong>Explicit change</strong>"),html.index("Evidence-only variant groups (1)"))
            self.assertGreater(html.index("<strong>Missing field</strong>"),html.index("Evidence-only variant groups (1)"))
            self.assertIn("index=1",html)
            self.assertIn("index=0",html)

