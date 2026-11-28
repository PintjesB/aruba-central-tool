import unittest
from aruba_central.standard_evidence import profile_conflict_kind, conflicting_profiles
from aruba_central.dependency_evidence import qualify_reference_edges


class ServerCountResponseTests(unittest.TestCase):
    def test_exact_count_projection_and_negative_cases(self):
        body={"name":"g","servers":[{"name":"a"},{"name":"b"}]}
        self.assertEqual(profile_conflict_kind("server-groups",{**body,"servers-count":2},body),
                         "server_count_consistent_omission")
        self.assertEqual(profile_conflict_kind("server-groups",{**body,"servers-count":1},body),
                         "server_count_mismatch")
        self.assertEqual(profile_conflict_kind("server-groups",{"name":"g","servers-count":0},{"name":"g"}),
                         "server_count_list_unavailable")
        for module,left,right in (
            ("roles",{**body,"servers-count":2},body),
            ("server-groups",{**body,"servers-count":True},body),
            ("server-groups",{**body,"count-servers":2},body),
            ("server-groups",{**body,"servers-count":2},{**body,"servers":list(reversed(body["servers"]))}),
            ("server-groups",{**body,"servers-count":2},{**body,"name":"different"}),
        ):
            self.assertNotIn(profile_conflict_kind(module,left,right),
                             ("server_count_consistent_omission","server_count_list_unavailable"))

    def test_graph_preserves_conflicting_state_and_profile_bodies(self):
        body={"name":"g","servers":[{"name":"a"}]}
        collection={"status":"list_parsed","profiles":{"g":{**body,"servers-count":1}}}
        read={"status":"identity_observed","profile":body}
        bundle={"results":{},"library":{"modules":{"server-groups":collection}},
                "keyed_profile_details":{"profiles":{"Library":{"":{"server-groups":{"g":{"library":read}}}}}}}
        ref={"persona":"Library","scope":"","source_view":"library","source_module":"server-groups",
             "source":"g","target_module":"auth-servers","target":"a","status":"definition_observed","path":["servers",0,"name"]}
        result=qualify_reference_edges(bundle,[ref],{})[0]
        self.assertEqual(result["status"],"conflicting_observation")
        self.assertEqual(result["source_conflict_kind"],"server_count_consistent_omission")
        self.assertTrue(result["source_body_conflict"])
        evidence=conflicting_profiles(bundle,"Library","server-groups","",collection,side="library")["g"]
        self.assertEqual(evidence["difference_kind"],"server_count_consistent_omission")
        self.assertEqual(evidence["collection_body"]["servers-count"],1)
        self.assertNotIn("servers-count",evidence["individual_body"])
