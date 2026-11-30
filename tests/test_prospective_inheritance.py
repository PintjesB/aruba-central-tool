import unittest
from aruba_central.prospective_inheritance import prospective_inheritance

class ProspectiveInheritanceTests(unittest.TestCase):
    def test_unknown_higher_precedence_blocks_existing_ancestor(self):
        direct={"name":"r","@":{"aruba-annotation:inherited":False,"aruba-annotation:object_type":"LOCAL"}}
        inherited={"name":"r","@":{"aruba-annotation:inherited":True}}
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"group"},{"id":"3","kind":"device","metadata":{"deviceGroupId":2}}]
        def row(sid,body):return {"scope":sid,"effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":{"r":body}}}
        data={"results":{"ACCESS_SWITCH":{"scopes":scopes,"modules":{"roles":{"scope_results":[row("1",direct),row("2",direct),row("3",inherited)]}}}}}
        result=prospective_inheritance(data,"ACCESS_SWITCH","3","roles","r","2")
        self.assertEqual(result["status"],"matching_literal_candidate")
        self.assertFalse(result["behavior_verified"])
        result=prospective_inheritance(data,"ACCESS_SWITCH","3","roles","r","1")
        self.assertEqual(result["status"],"higher_precedence_unverified")
        self.assertFalse(result["safe_to_apply"])


    def test_cohort_retains_unknown_membership(self):
        from aruba_central.prospective_inheritance import prospective_cohort
        from test_consolidation import fixture
        data=fixture()
        data["results"]["ACCESS_SWITCH"]["scopes"][2]["metadata"]={"siteId":2}
        result=prospective_cohort(data,"ACCESS_SWITCH","layer2-vlan","20","2")
        self.assertEqual(result["total"],1)
        self.assertEqual(result["uncertain_membership"],2)
        self.assertEqual(result["rows"][0]["device"],"3")
        self.assertFalse(result["safe_to_apply"])

    def test_cohort_builds_destination_index_once(self):
        from unittest.mock import patch
        from aruba_central.prospective_inheritance import prospective_cohort,DestinationEvidence
        from test_consolidation import fixture
        data=fixture()
        with patch("aruba_central.prospective_inheritance.DestinationEvidence",wraps=DestinationEvidence) as index:
            report=prospective_cohort(data,"ACCESS_SWITCH","layer2-vlan","20","1")
            self.assertEqual(index.call_count,1)
        for row in report["rows"]:
            self.assertEqual(row["status"],prospective_inheritance(data,"ACCESS_SWITCH",row["device"],"layer2-vlan","20","1")["status"])

    def test_prospective_choices_exclude_duplicate_scopes_and_unparsed_identities(self):
        from aruba_central.prospective_inheritance_view import prospective_choices
        entry={"scopes":[{"id":"1","kind":"global"},{"id":"2","kind":"device","name":"Switch"},
                         {"id":"3","kind":"device"},{"id":"3","kind":"site"}],
               "modules":{"roles":{"scope_results":[{"effective_view":{"status":"list_parsed","profiles":{"Guest":{}}}},
                                                    {"effective_view":{"status":"empty_object","profiles":{"Unknown":{}}}}]}}}
        choices=prospective_choices(entry,"roles")
        self.assertEqual(choices["device"],[("2","Switch")])
        self.assertEqual(choices["destination"],[("1","global / 1")])
        self.assertEqual(choices["identity"],[("Guest","Guest")])

    def test_cohort_rejects_ambiguous_destination_before_indexing(self):
        from unittest.mock import patch
        from aruba_central.prospective_inheritance import prospective_cohort
        from test_consolidation import fixture
        data=fixture()
        scopes=data["results"]["ACCESS_SWITCH"]["scopes"]
        scopes.append(dict(scopes[0]))
        with patch("aruba_central.prospective_inheritance.DestinationEvidence") as index:
            with self.assertRaises(ValueError):
                prospective_cohort(data,"ACCESS_SWITCH","layer2-vlan","20",scopes[0]["id"])
            index.assert_not_called()

    def test_atomic_singleton_review_requires_counted_cardinality_and_preserves_identity_change(self):
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"group"},{"id":"3","kind":"device","metadata":{"deviceGroupId":2}}]
        def row(sid,name,inherited):
            return {"scope":sid,"effective_view":{"status":"list_parsed","count_confirmed":True,
                "profiles":{name:{"name":name,"servers":["192.0.2.1"],"@":{"aruba-annotation:inherited":inherited,"aruba-annotation:object_type":"LOCAL"}}}}}
        current=row("3","old",True);target=row("2","new",False)
        data={"results":{"ACCESS_SWITCH":{"scopes":scopes,"modules":{"dns":{"scope_results":[current,target]}}}}}
        result=prospective_inheritance(data,"ACCESS_SWITCH","3","dns","old","2")
        self.assertEqual(result["status"],"atomic_identity_changed")
        self.assertEqual(result["candidate_identity"],"new")
        self.assertEqual(result["setting_differences"],[])
        self.assertFalse(result["behavior_verified"])
        target["effective_view"]["pagination_status"]="partial"
        result=prospective_inheritance(data,"ACCESS_SWITCH","3","dns","old","2")
        self.assertIsNone(result["candidate"])
        target["effective_view"].pop("pagination_status")
        current["effective_view"]["profiles"]["second"]={"name":"second"}
        self.assertEqual(prospective_inheritance(data,"ACCESS_SWITCH","3","dns","old","2")["status"],"atomic_device_identity_or_cardinality_unverified")
        with self.assertRaises(ValueError):
            prospective_inheritance(data,"ACCESS_SWITCH","3","bgp","old","2")


    def test_all_ancestor_alternatives_preserve_unknown_membership_and_precedence(self):
        from aruba_central.prospective_inheritance import prospective_alternatives
        direct={"name":"r","@":{"aruba-annotation:inherited":False,"aruba-annotation:object_type":"LOCAL"}}
        inherited={"name":"r","@":{"aruba-annotation:inherited":True}}
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"group"},{"id":"3","kind":"device","metadata":{"deviceGroupId":2}}]
        def row(sid,body):
            return {"scope":sid,"effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":{"r":body}}}
        bundle={"results":{"ACCESS_SWITCH":{"scopes":scopes,"modules":{"roles":{"scope_results":[row("1",direct),row("2",direct),row("3",inherited)]}}}}}
        result=prospective_alternatives(bundle,"ACCESS_SWITCH","3","roles","r")
        self.assertEqual([r["kind"] for r in result["rows"]],["group","site","collection","global"])
        self.assertEqual([r["status"] for r in result["rows"]],["matching_literal_candidate","membership_unverified","membership_unverified","higher_precedence_unverified"])
        self.assertEqual(result["rows"][0]["field_difference_count"],0)
        self.assertIsNone(result["rows"][1]["field_difference_count"])
        self.assertFalse(result["global_optimum_verified"])
        self.assertFalse(result["safe_to_apply"])


    def test_source_blockers_distinguish_default_inherited_and_absence(self):
        from aruba_central.prospective_inheritance import prospective_alternatives,source_annotation_reason
        from copy import deepcopy
        self.assertEqual(source_annotation_reason({},inherited=False),"annotation_missing_or_invalid")
        self.assertEqual(source_annotation_reason({"collection_annotations":{"aruba-annotation:is_default":True}},inherited=False),"explicit_default_source")
        self.assertEqual(source_annotation_reason({"collection_annotations":{"aruba-annotation:inherited":True}},inherited=False),"inherited_source_not_direct")
        inherited={"name":"r","@":{"aruba-annotation:inherited":True}}
        scopes=[{"id":"1","kind":"global"},{"id":"2","kind":"group"},{"id":"3","kind":"device","metadata":{"deviceGroupId":2}}]
        def row(sid,profiles):
            return {"scope":sid,"effective_view":{"status":"list_parsed","count_confirmed":True,"profiles":profiles}}
        group=row("2",{"r":deepcopy(inherited)})
        bundle={"results":{"ACCESS_SWITCH":{"scopes":scopes,"modules":{"roles":{"scope_results":[row("1",{}),group,row("3",{"r":inherited})]}}}}}
        report=prospective_alternatives(bundle,"ACCESS_SWITCH","3","roles","r")
        self.assertEqual(report["rows"][0]["blocker_reason"],"inherited_source_not_direct")
        self.assertEqual(report["rows"][3]["blocker_reason"],"destination_count_confirmed_absence")
        group["effective_view"]["profiles"]["r"]["@"]["aruba-annotation:is_default"]=True
        self.assertEqual(prospective_alternatives(bundle,"ACCESS_SWITCH","3","roles","r")["rows"][0]["blocker_reason"],"explicit_default_source")
        self.assertFalse(report["safe_to_apply"])
