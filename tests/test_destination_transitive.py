import unittest
from aruba_central.destination_review import destination_prerequisite_review

class DestinationTransitiveTests(unittest.TestCase):
    def test_exact_proposed_body_traces_role_chain_in_same_device_context(self):
        def module(profiles):
            return {"scope_results":[{"scope":"1","effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":profiles}}]}
        bundle={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"1","kind":"device"}],"modules":{
            "net-groups":module({"outer":{"name":"outer","exclude":"inner"},"inner":{"name":"inner","exclude":"missing"}})}}}}
        body={"name":"p","security-policy":{"policy-rule":[{"condition":{"source":{"type":"ADDRESS_NET_GROUP","net-group":"outer"}}}]}}
        finding={"module":"policies","identity":"p","persona":"ACCESS_SWITCH","local":body}
        # Use the schema-qualified net-group extractor from the existing policy contract.
        from aruba_central.advanced_review import explicit_references
        self.assertTrue(any(m=="net-groups" and t=="outer" for m,t,_ in explicit_references(body,module="policies")))
        result=destination_prerequisite_review(bundle,finding,None,{"known":[{"scope":"1"}],"unknown":[]})
        rows=result["transitive_prerequisites"]["rows"]
        self.assertEqual([(r["source"],r["target"],r["status"]) for r in rows],
                         [("outer","inner","definition_observed"),("inner","missing","count_confirmed_absence")])
        self.assertFalse(result["safe_to_apply"])
        self.assertTrue(destination_prerequisite_review(bundle,finding,None,{"known":[{"scope":"1"}],"unknown":[]},limit=1)["truncated"])
