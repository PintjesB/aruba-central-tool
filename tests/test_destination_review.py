import unittest
from copy import deepcopy
from aruba_central.destination_review import destination_prerequisite_review, destination_options_review


def capture(profiles,count=True):
    return {"status":"list_parsed","count_confirmed":count,"profiles":profiles}


def fixture():
    persona="ACCESS_SWITCH"
    return {"results":{persona:{"scopes":[{"id":"1","kind":"global"},{"id":"2","kind":"device"},{"id":"3","kind":"device"}],
        "modules":{"layer2-vlan":{"scope_results":[{"scope":"1","effective_view":capture({"20":{"vlan":20,"name":"Office"}})},
            {"scope":"2","effective_view":capture({"20":{"vlan":20,"name":"Office"}})},
            {"scope":"3","effective_view":capture({})}]}}}},
        "library":{"modules":{"layer2-vlan":capture({})}}}


def finding():
    return {"module":"sw-port-profiles","identity":"Office","persona":"ACCESS_SWITCH","action":"promote_local",
        "local":{"profile-name":"Office","switchport":{"access-vlan":20}},"preview_selectable":True,
        "recipient_evidence":{"known":[{"scope":"2"}],"unknown":[]},
        "placement_options":[{"scope":"1","kind":"global","name":"Global","intended_devices":[{"scope":"2"}],
                              "additional_devices":[{"scope":"3"}],"unknown_membership":[]}]}


class DestinationReviewTests(unittest.TestCase):
    def test_library_and_scoped_destinations_distinguish_prerequisites(self):
        bundle=fixture()
        f=finding()
        library=destination_prerequisite_review(bundle,f,{"kind":"library"},f["recipient_evidence"])
        self.assertEqual(library["counts"],{"destination_definition_not_observed":1,"definition_observed":1})
        scoped=destination_prerequisite_review(bundle,f,f["placement_options"][0],f["recipient_evidence"])
        self.assertEqual(scoped["counts"],{"definition_observed":2,"configured_target_not_observed":1})
        self.assertFalse(scoped["safe_to_apply"])
        self.assertFalse(scoped["complete"])
        self.assertEqual(len(destination_options_review(bundle,f)["options"]),2)

    def test_missing_count_conflict_and_uncertain_membership(self):
        bundle=fixture()
        f=finding()
        modules=bundle["results"]["ACCESS_SWITCH"]["modules"]
        modules["layer2-vlan"]["scope_results"][2]["effective_view"]["count_confirmed"]=False
        scoped=destination_prerequisite_review(bundle,f,f["placement_options"][0],f["recipient_evidence"])
        self.assertEqual(scoped["counts"]["target_unqualified"],1)
        bundle["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"2":{"layer2-vlan":{"20":{"effective":{
            "status":"identity_observed","profile":{"vlan":20,"name":"Different"}}}}}}}}
        f["placement_options"][0]["unknown_membership"]=[{"scope":"3"}]
        scoped=destination_prerequisite_review(bundle,f,f["placement_options"][0],f["recipient_evidence"])
        refs={r["scope"]:r for r in scoped["references"]}
        self.assertEqual(refs["2"]["target_evidence"]["state"],"individual_evidence_conflict")
        self.assertEqual(refs["3"]["status"],"membership_unverified")
        self.assertTrue(destination_prerequisite_review(bundle,f,{"kind":"library"},f["recipient_evidence"],limit=1)["truncated"])

    def test_vlan_set_member_absence_is_not_direct_dependency_failure(self):
        f=finding()
        f["local"]={"switchport":{"allowed-vlans":["20","21"]}}
        result=destination_prerequisite_review(fixture(),f,f["placement_options"][0],f["recipient_evidence"])
        self.assertNotIn("configured_target_not_observed",result["counts"])
        self.assertGreater(result["counts"].get("set_member_not_observed",0),0)


    def test_destination_changes_preserve_same_state_body_changes_and_missing_rows(self):
        from aruba_central.destination_review import destination_changes
        bundle=fixture()
        f=finding()
        before=destination_prerequisite_review(bundle,f,f["placement_options"][0],f["recipient_evidence"])
        bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][1]["effective_view"]["profiles"]["20"]["name"]="Changed"
        after=destination_prerequisite_review(bundle,f,f["placement_options"][0],f["recipient_evidence"])
        diff=destination_changes(before,after)
        self.assertEqual(diff["total"],1)
        self.assertEqual(diff["rows"][0]["scope"],"2")
        self.assertEqual(diff["rows"][0]["before_status"],"definition_observed")
        self.assertIn("evidence changed",diff["rows"][0]["after_status"])
        self.assertTrue(destination_changes(before,after,limit=0)["truncated"])
        self.assertEqual(destination_changes(before,before)["total"],0)


    def test_individual_only_target_drift_retains_body_and_read_qualification(self):
        from aruba_central.destination_review import destination_changes
        bundle=fixture()
        f=finding()
        view=bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][1]["effective_view"]
        view["profiles"]={}
        view["count_confirmed"]=False
        bundle["keyed_profile_details"]={"profiles":{"ACCESS_SWITCH":{"2":{"layer2-vlan":{"20":{"effective":{
            "status":"identity_observed","profile":{"vlan":20,"name":"Original"}}}}}}}}
        before=destination_prerequisite_review(bundle,f,f["placement_options"][0],f["recipient_evidence"])
        read=bundle["keyed_profile_details"]["profiles"]["ACCESS_SWITCH"]["2"]["layer2-vlan"]["20"]["effective"]
        read["profile"]["name"]="Changed"
        after=destination_prerequisite_review(bundle,f,f["placement_options"][0],f["recipient_evidence"])
        diff=destination_changes(before,after)
        self.assertEqual(diff["total"],1)
        self.assertEqual(diff["rows"][0]["scope"],"2")
        self.assertEqual(diff["rows"][0]["before"][0]["target_evidence"]["individual_body"]["name"],"Original")
        self.assertEqual(diff["rows"][0]["after"][0]["target_evidence"]["individual_body"]["name"],"Changed")
        self.assertEqual(diff["rows"][0]["after"][0]["target_evidence"]["state"],"individual_only")
