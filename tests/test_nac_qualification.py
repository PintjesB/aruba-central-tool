import json
import unittest
from aruba_central.nac_qualification import anonymous_nac_qualification

class NACQualificationTests(unittest.TestCase):
    def test_joint_target_and_shared_store_counts_exclude_private_values(self):
        def view(profiles):
            return {"status":"list_parsed","count_confirmed":True,"profiles":profiles}
        enforcement=[{"radius-profile":{"defined-attr":[{"attr-name":"ATTR_VLAN_ID","value":"20"}],
            "custom-attr":[{"custom-attr-name":"Aruba-User-Role","value":"private-role"}]}}]
        bundle={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"private-device","kind":"device"}],"modules":{
            "layer2-vlan":{"scope_results":[{"scope":"private-device","effective_view":view({"20":{"vlan":20}})}]},
            "roles":{"scope_results":[{"scope":"private-device","effective_view":view({"private-role":{"name":"private-role"}})}]}}}},
            "nac_configuration":{"authz-policies":view({"private-policy":{"position":1,"enable":True,
                "identity-stores":["private-store"],"default-enf-profile":enforcement}}),
                "identity-stores":view({"private-store":{"id":"private-store"}})},
            "library":{"modules":{"auth-profiles":view({"private-auth":{"identity-stores":["private-store"]}})}},
            "nac_registrations":{"rows":[{"private":"private-mac"}]}}
        report=anonymous_nac_qualification(bundle)
        self.assertEqual(report["shared_store_candidates"],1)
        self.assertEqual(report["joint_device_observations"],{"both_observed":1})
        self.assertFalse(report["client_authorization_verified"])
        self.assertNotIn("private",json.dumps(report))
        self.assertEqual(anonymous_nac_qualification({})["policies"],0)
