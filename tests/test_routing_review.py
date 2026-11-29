import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.routing_review import routing_review
from aruba_central.config_app import Workspace


def fixture():
    def captured(profiles):
        return {"status":"list_parsed","count_confirmed":True,"profiles":profiles}
    def module(local, effective):
        return {"scope_results":[{"scope":"1","scope_kind":"device",
                                  "local_view":captured(local),"effective_view":captured(effective)}]}
    return {"schema":1,"kind":"configuration_audit","results":{"ACCESS_SWITCH":{
        "scopes":[{"id":"1","kind":"device","name":"Switch"}],
        "modules":{"vlan-interfaces":module({},{"vlan10":{"id":"vlan10"},"vlan20":{"id":"vlan20"}}),
                   "layer2-vlan":module({},{"10":{"vlan":10,"name":"Office"}}),
                   "vrfs":module({},{"default":{"name":"default"}}),
                   "ethernet-interfaces":module({},{"1/1/1":{"name":"1/1/1","routing":True},
                                                       "1/1/2":{"name":"1/1/2","switchport":{}}}),
                   "bgp":module({"router":{"name":"router"}},{"router":{"name":"router","enable":True}})}}}}


class RoutingReviewTests(unittest.TestCase):
    def test_routing_configuration_and_vlan_presence_are_independent(self):
        report=routing_review(fixture(),"ACCESS_SWITCH","1")
        rows={(r["module"],r["identity"]):r for r in report["rows"]}
        self.assertIn(("ethernet-interfaces","1/1/1"),rows)
        self.assertNotIn(("ethernet-interfaces","1/1/2"),rows)
        self.assertEqual(rows["vlan-interfaces","vlan10"]["vlan_associations"][0]["vlan_state"],"observed")
        self.assertEqual(rows["vlan-interfaces","vlan20"]["vlan_associations"][0]["vlan_state"],"count_confirmed_absent")
        self.assertEqual(rows["bgp","router"]["comparison"],"different_body")
        self.assertFalse(report["forwarding_verified"])
        self.assertFalse(report["safe_to_apply"])
        self.assertEqual(next(r for r in report["coverage"] if r["module"]=="ospfv2")["views"]["effective"]["state"],"not_collected")

    def test_direct_observation_and_unqualified_vlan_collection(self):
        bundle=fixture()
        bundle["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"1":{"vlan-interfaces":{
            "vlan30":{"effective":{"status":"identity_observed","profile":{"id":"vlan30"}}}}}}}}
        modules=bundle["results"]["ACCESS_SWITCH"]["modules"]
        modules["vlan-interfaces"]["scope_results"][0]["effective_view"]["count_confirmed"]=False
        modules["layer2-vlan"]["scope_results"][0]["effective_view"]["pagination_status"]="request_failed"
        rows=routing_review(bundle,"ACCESS_SWITCH","1")["rows"]
        direct=next(r for r in rows if r["identity"]=="vlan30")
        self.assertEqual(direct["evidence"]["effective"]["state"],"individual_only")
        self.assertEqual(direct["vlan_associations"][0]["vlan_state"],"unqualified")

    def test_workspace_routing_profile_review(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            html=w.scopes({"snapshot":name,"mode":"routing","persona":"ACCESS_SWITCH","device":"1",
                           "module":"vlan-interfaces","identity":"vlan10"})
            self.assertIn("Routing configuration review",html)
            self.assertIn("Explicit VLAN interface associations",html)
            self.assertIn("Routing collection coverage",html)
            self.assertIn("Trace observed dependencies",html)

    def test_routing_evidence_filters_keep_unfiltered_collection_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(fixture()))
            w=Workspace(directory)
            query={"snapshot":name,"mode":"routing","persona":"ACCESS_SWITCH","device":"1",
                   "body_comparison":"different_body","evidence_state":"observed"}
            html=w.scopes(query)
            self.assertIn("Showing 1 of 5 profile observations.",html)
            self.assertIn("Routing collection coverage",html)
            self.assertEqual(html.count("Inspect routing profile"),1)
            with self.assertRaises(ValueError):
                w.scopes({**query,"evidence_state":"invalid"})


    def test_vrf_compatibility_distinguishes_saved_effective_and_unqualified_sources(self):
        bundle=fixture()
        modules=bundle["results"]["ACCESS_SWITCH"]["modules"]
        def captured(profiles):
            return {"status":"list_parsed","count_confirmed":True,"profiles":profiles}
        def module(local,effective):
            return {"scope_results":[{"scope":"1","local_view":captured(local),"effective_view":captured(effective)}]}
        modules["dns"]=module({"dns":{"resolver":[{"vrf":"default"}]}},
                              {"dns":{"resolver":[{"vrf":"default"},{"vrf":"Missing"}]}})
        modules["ntp"]=module({},{"ntp":{"vrf":"Missing"}})
        modules["role-acls"]=module({},{"acl":{"rules":[{"vrf":"Missing"},{"vrf":None}]}})
        modules["vlan-interfaces"]["scope_results"][0]["effective_view"]["profiles"]["vlan10"]["vrf-forwarding"]="default"
        report=routing_review(bundle,"ACCESS_SWITCH","1")
        refs=report["vrf_review"]["references"]
        self.assertEqual({r["status"] for r in refs if r["module"]=="dns" and r["view"]=="local"},
                         {"saved_definition_not_observed"})
        self.assertEqual(report["vrf_review"]["effective_counts"],
            {"same_view_definition_observed":2,"effective_vrf_not_observed":3,"reference_unqualified":1})
        self.assertFalse(report["vrf_review"]["forwarding_verified"])
        self.assertFalse(report["vrf_review"]["safe_to_apply"])
        modules["vrfs"]["scope_results"][0]["effective_view"]["pagination_status"]="request_failed"
        report=routing_review(bundle,"ACCESS_SWITCH","1")
        self.assertNotIn("effective_vrf_not_observed",report["vrf_review"]["effective_counts"])
        modules["vrfs"]["scope_results"].append(modules["vrfs"]["scope_results"][0])
        report=routing_review(bundle,"ACCESS_SWITCH","1")
        self.assertNotIn("same_view_definition_observed",report["vrf_review"]["effective_counts"])
        self.assertTrue(all(r["target_state"]=="ambiguous_collection" for r in report["vrf_review"]["references"] if r["view"]=="effective" and r["vrf"] is not None))

    def test_vrf_compatibility_view_preserves_missing_reference(self):
        bundle=fixture()
        bundle["results"]["ACCESS_SWITCH"]["modules"]["vlan-interfaces"]["scope_results"][0]["effective_view"]["profiles"]["vlan10"]["vrf-forwarding"]="Missing"
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(bundle))
            html=Workspace(directory).scopes({"snapshot":name,"mode":"routing","persona":"ACCESS_SWITCH","device":"1"})
            self.assertIn("VRF compatibility",html)
            self.assertIn("Missing",html)
            self.assertIn("Effective VRF not observed",html)


    def test_svi_policy_association_uses_exact_view_and_explicit_fields(self):
        from aruba_central.advanced_review import explicit_references
        bundle=fixture()
        modules=bundle["results"]["ACCESS_SWITCH"]["modules"]
        view=modules["vlan-interfaces"]["scope_results"][0]["effective_view"]
        view["profiles"]={
            "vlan10":{"id":"vlan10","ip-access-group-in":"interface","policy":{"ip-access-group-in":"nested"}},
            "vlan20":{"id":"vlan20","ip-access-group-in":"role"},
            "vlan30":{"id":"vlan30","ip-access-group-in":"unknown"},
            "vlan40":{"id":"vlan40","ip-access-group-in":"missing"},
            "vlan50":{"id":"vlan50","ip-access-group-in":False}}
        modules["policies"]={"scope_results":[{"scope":"1",
            "local_view":{"status":"list_parsed","count_confirmed":True,"profiles":{}},
            "effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":{
                "interface":{"name":"interface","type":"POLICY_NETWORK_ACL","security-policy":{"association":"ASSOCIATION_INTERFACE"}},
                "role":{"name":"role","type":"POLICY_TYPE_SECURITY","security-policy":{"association":"ASSOCIATION_ROLE"}},
                "unknown":{"name":"unknown","type":"POLICY_NETWORK_ACL"}}}}]}
        review=routing_review(bundle,"ACCESS_SWITCH","1")["policy_review"]
        self.assertEqual(review["effective_counts"],{"explicit_interface_association":1,
            "explicit_role_association_review":1,"association_unqualified":1,
            "effective_policy_not_observed":1,"reference_unqualified":1})
        self.assertFalse(review["enforcement_verified"])
        self.assertFalse(review["safe_to_apply"])
        self.assertEqual(list(explicit_references({"ip-access-group-in":"interface",
            "policy":{"ip-access-group-in":"nested"}},module="vlan-interfaces")),
            [("policies","interface",("ip-access-group-in",))])
        modules["policies"]["scope_results"][0]["effective_view"]["count_confirmed"]=False
        self.assertNotIn("effective_policy_not_observed",routing_review(bundle,"ACCESS_SWITCH","1")["policy_review"]["effective_counts"])
        modules["policies"]["scope_results"].append(modules["policies"]["scope_results"][0])
        self.assertEqual(routing_review(bundle,"ACCESS_SWITCH","1")["policy_review"]["effective_counts"],
                         {"target_unqualified":4,"reference_unqualified":1})
