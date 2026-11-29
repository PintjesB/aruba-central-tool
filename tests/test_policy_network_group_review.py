import unittest
from aruba_central.policy_network_group_review import network_group_evidence
from aruba_central.policy_rule_review import policy_rule_groups
from aruba_central.workspace_views import policy_rule_detail, policy_evidence_count


def policy():
    return {"name": "example", "security-policy": {"type": "SECURITY_POLICY_TYPE_DEFAULT",
            "policy-rule": [{"position": 1, "condition": {"type": "CONDITION_DEFAULT",
                "rule-type": "RULE_ANY", "source": {"type": "ADDRESS_ROLE",
                    "role-options": {"net-group": "outer"}}, "destination": {"type": "ADDRESS_ANY"}},
                "action": {"type": "ACTION_PERMIT"}}]}}


def collection():
    return {"status": "list_parsed", "count_confirmed": True, "profiles": {
        "outer": {"name": "outer", "exclude": "inner", "items": [{"opaque": "private"}],
                  "netdestination-type": "IPV4_ONLY"},
        "inner": {"name": "inner", "invert": True, "items": []}}}


class NetworkGroupEvidenceTests(unittest.TestCase):
    def test_exclusion_chain_preserves_inversion_and_omission(self):
        view = collection()
        ref = network_group_evidence({}, "Library", "", policy(), view)[0]
        self.assertEqual(ref["status"], "chain_observed")
        self.assertEqual([v["identity"] for v in ref["chain"]], ["outer", "inner"])
        self.assertIsNone(ref["chain"][0]["components"]["invert"])
        self.assertFalse(ref["chain"][0]["components"]["invert_returned"])
        self.assertTrue(ref["chain"][1]["components"]["invert"])
        self.assertFalse(ref["match_set_verified"])
        view["profiles"]["inner"]["exclude"] = "outer"
        self.assertEqual(network_group_evidence({}, "Library", "", policy(), view)[0]["status"], "exclusion_cycle")

    def test_no_fallback_and_conflicting_target(self):
        view = collection()
        view["profiles"].pop("inner")
        self.assertEqual(network_group_evidence({}, "Library", "", policy(), view)[0]["status"], "target_not_observed")
        view["count_confirmed"] = False
        self.assertEqual(network_group_evidence({}, "Library", "", policy(), view)[0]["status"], "target_unqualified")
        view = collection()
        bundle = {"keyed_profile_details": {"profiles": {"Library": {"": {"net-groups": {"inner": {
            "library": {"status": "identity_observed", "profile": {"name": "inner", "invert": False}}}}}}}}}
        self.assertEqual(network_group_evidence(bundle, "Library", "", policy(), view)[0]["status"], "individual_evidence_conflict")

    def test_policy_review_filter_and_inspector(self):
        bundle = {"results": {}, "library": {"modules": {"policies": {"status": "list_parsed",
                   "profiles": {"example": policy()}}, "net-groups": collection()}}}
        group = policy_rule_groups(bundle)[0]
        self.assertEqual(policy_evidence_count(group, "network_group:chain_observed"), 1)
        self.assertEqual(policy_evidence_count(group, "network_group:exclusion_cycle"), 0)
        html = policy_rule_detail(group)
        self.assertIn("Referenced network groups", html)
        self.assertIn("outer → inner", html)
        self.assertIn("match semantics remain unverified", html)


class LiteralGroupComponentTests(unittest.TestCase):
    def test_explicit_host_network_and_unknowns(self):
        from aruba_central.policy_network_group_review import literal_ip_components
        body={"netdestination-type":"IPV4_ONLY","invert":True,"exclude":"other","items":[
            {"index":1,"type":"HOST","address":"192.0.2.9"},
            {"index":2,"type":"NETWORK","prefix":"192.0.2.0/24"},
            {"index":3,"type":"HOST","address":"192.0.2.8","default-host":False},
            {"index":4,"type":"NETWORK","prefix":"192.0.2.9/24"},
            {"index":5,"type":"HOST","address":"2001:db8::1"},
            {"index":6,"type":"HOST","address":"192.0.2.1"},
            {"index":6,"type":"HOST","address":"192.0.2.2"}]}
        result=literal_ip_components(body)
        self.assertEqual([item["index"] for item in result["items"]],[1,2])
        self.assertEqual(result["unqualified"],5)
        self.assertFalse(result["match_set_verified"])
        self.assertEqual([item["version"] for item in literal_ip_components({**body,"netdestination-type":"IPV4_IPV6_MIXED"})["items"]],[4,4,6])
        self.assertTrue(literal_ip_components(body,limit=1)["truncated"])
        self.assertEqual(literal_ip_components({**body,"netdestination-type":[]})["items"],[])

    def test_ipv6_and_distinct_groups_do_not_expand_exclusion(self):
        from aruba_central.policy_network_group_review import literal_group_relationships
        def ref(name,item,**flags):
            return {"chain":[{"identity":name,"definition":{"netdestination-type":"IPV6_ONLY","items":[item],**flags}}]}
        a=ref("a",{"index":1,"type":"NETWORK","prefix":"2001:db8::/64"},exclude="b")
        b=ref("b",{"index":2,"type":"HOST","address":"2001:db8::1"},invert=True)
        result=literal_group_relationships([a,b])
        self.assertEqual(len(result["pairs"]),1)
        self.assertEqual(result["pairs"][0]["intersection"],["2001:db8::1","2001:db8::1"])
        self.assertEqual(result["pairs"][0]["relationship"],"left_contains_component")
        self.assertFalse(result["match_set_verified"])
        self.assertTrue(literal_group_relationships([a,b],limit=0)["truncated"])
        self.assertFalse(literal_group_relationships([a,b,ref("a",{"index":1,"type":"HOST","address":"2001:db8::2"})])["pairs"])


    def test_exclusion_targets_are_compared_without_claiming_set_semantics(self):
        from aruba_central.policy_network_group_review import literal_group_relationships
        def node(name, item, **flags):
            return {"identity": name, "definition": {
                "netdestination-type": "IPV4_ONLY", "items": [item], **flags}}
        outer = node("outer", {"index": 1, "type": "NETWORK", "prefix": "192.0.2.0/24"},
                     exclude="inner")
        inner = node("inner", {"index": 1, "type": "HOST", "address": "192.0.2.9"})
        ref = {"chain": [outer, inner], "status": "chain_observed"}
        report = literal_group_relationships([ref])
        self.assertEqual(len(report["pairs"]), 1)
        pair = report["pairs"][0]
        self.assertEqual((pair["left"], pair["right"]), ("inner", "outer"))
        self.assertTrue(pair["right_excludes_left"])
        self.assertFalse(pair["left_excludes_right"])
        self.assertFalse(report["match_set_verified"])
        conflict = {"chain": [], "status": "individual_evidence_conflict",
                    "conflicting_identity": "inner"}
        self.assertEqual(literal_group_relationships([ref, conflict])["pairs"], [])
        contradictory = node("inner", {"index": 1, "type": "HOST", "address": "192.0.2.10"})
        self.assertEqual(literal_group_relationships([ref, {"chain": [contradictory]}])["pairs"], [])


    def test_complete_literal_unions_match_multiple_components_and_reject_partial_lists(self):
        from aruba_central.policy_network_group_review import literal_group_unions
        def ref(name, prefixes, **fields):
            return {"chain":[{"identity":name,"definition":{
                "netdestination-type":"IPV4_ONLY","items":[{"index":i,"type":"NETWORK","prefix":prefix}
                    for i,prefix in enumerate(prefixes,1)],**fields}}]}
        a=ref("a",["192.0.2.0/25","192.0.2.128/25"],invert=True,exclude="b")
        b=ref("b",["192.0.2.0/24"])
        c=ref("c",["192.0.2.0/26","198.51.100.0/24"])
        result=literal_group_unions([a,b,c])
        pair=next(r for r in result["pairs"] if (r["left"],r["right"])==("a","b"))
        self.assertEqual(pair["relationship"],"equal_literal_unions")
        self.assertEqual(pair["intersection_address_count"],"256")
        self.assertEqual(pair["intersection"],[["192.0.2.0","192.0.2.255"]])
        self.assertFalse(pair["match_set_verified"])
        self.assertFalse(result["safe_to_apply"])
        self.assertEqual(result["qualified_component_lists"],3)
        self.assertEqual(next(r for r in result["pairs"] if r["right"]=="c")["relationship"],"partial_overlap")
        c["chain"][0]["definition"]["items"].append({"index":3,"type":"UNKNOWN"})
        result=literal_group_unions([a,b,c])
        self.assertEqual(result["unqualified_component_lists"],1)
        self.assertEqual(len(result["pairs"]),1)
        self.assertFalse(literal_group_unions([a,b,ref("a",["192.0.2.0/26"])])["pairs"])
        self.assertTrue(literal_group_unions([a,b],limit=0)["truncated"])

    def test_ipv6_union_cardinality_is_exact(self):
        from aruba_central.policy_network_group_review import literal_group_unions
        def ref(name):
            return {"chain":[{"identity":name,"definition":{
                "netdestination-type":"IPV6_ONLY","items":[{"index":1,"type":"NETWORK","prefix":"::/0"}]}}]}
        row=literal_group_unions([ref("a"),ref("b")])["pairs"][0]
        self.assertEqual(row["intersection_address_count"],str(2**128))
        self.assertEqual(row["intersection"],[["::","ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"]])


    def test_explicit_exclusion_arithmetic_and_unqualified_flags(self):
        from aruba_central.policy_network_group_review import explicit_exclusion_review, subtract_intervals
        self.assertEqual(subtract_intervals([[1,10],[20,30]],[[0,2],[5,6],[9,24]]),[[3,4],[7,8],[25,30]])
        flags={"netdestination-type":"IPV4_ONLY","invert":False,"preemptive-failover":False}
        outer={"identity":"outer","definition":{**flags,"exclude":"inner","items":[
            {"index":1,"type":"NETWORK","prefix":"192.0.2.0/24"}]}}
        inner={"identity":"inner","definition":{**flags,"items":[
            {"index":1,"type":"NETWORK","prefix":"192.0.2.64/26"},
            {"index":2,"type":"HOST","address":"192.0.2.200"}]}}
        refs=[{"chain":[outer,inner],"status":"chain_observed"}]
        report=explicit_exclusion_review(refs)
        row=report["rows"][0]
        self.assertEqual(row["removed_address_count"],"65")
        self.assertEqual(row["remaining_address_count"],"191")
        self.assertEqual(row["remaining_ranges"],[["192.0.2.0","192.0.2.63"],["192.0.2.128","192.0.2.199"],["192.0.2.201","192.0.2.255"]])
        self.assertFalse(report["safe_to_apply"])
        self.assertFalse(report["match_set_verified"])
        self.assertTrue(explicit_exclusion_review(refs,limit=0)["truncated"])
        inner["definition"]["invert"]=True
        self.assertFalse(explicit_exclusion_review(refs)["rows"])
        inner["definition"]["invert"]=False
        del outer["definition"]["preemptive-failover"]
        self.assertFalse(explicit_exclusion_review(refs)["rows"])
        outer["definition"]["preemptive-failover"]=False
        inner["definition"]["exclude"]="outer"
        self.assertFalse(explicit_exclusion_review(refs)["rows"])


    def test_mixed_family_components_do_not_share_numeric_address_space(self):
        from aruba_central.policy_network_group_review import literal_group_relationships,literal_group_unions,explicit_exclusion_review
        def node(name,address):
            return {"identity":name,"definition":{"netdestination-type":"IPV4_IPV6_MIXED","invert":False,
                    "preemptive-failover":False,"items":[{"index":1,"type":"HOST","address":address}]}}
        a,b,c=node("a","0.0.0.1"),node("b","::1"),node("c","0.0.0.1")
        a["definition"]["exclude"]="c"
        refs=[{"chain":[a,c]},{"chain":[b]}]
        result=literal_group_relationships(refs)
        self.assertEqual([(r["left"],r["right"]) for r in result["pairs"]],[("a","c")])
        self.assertFalse(literal_group_unions(refs)["pairs"])
        self.assertFalse(explicit_exclusion_review(refs)["rows"])
