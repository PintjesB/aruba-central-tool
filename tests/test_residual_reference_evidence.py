import unittest
import json

from aruba_central.residual_reference_evidence import residual_capture_evidence


class ResidualReferenceEvidenceTests(unittest.TestCase):
    def test_scoped_positive_and_operational_evidence_remain_distinct(self):
        def scope(sid, kind, **metadata):
            return {"id": sid, "kind": kind, "metadata": metadata}
        def view(profiles):
            return {"status": "list_parsed", "profiles": profiles}
        def module(sid, profiles):
            return {"scope_results": [{"scope": sid, "effective_view": view(profiles)}]}
        bundle = {"results": {
            "CAMPUS_AP": {"scopes": [scope("10", "site"), scope("11", "device", siteId=10)],
                          "modules": {}},
            "ACCESS_SWITCH": {"scopes": [scope("10", "site"), scope("20", "site"),
                                         scope("12", "device", siteId=10), scope("21", "device", siteId=20)],
                              "modules": {"layer2-vlan": module("21", {"30": {"vlan": 30, "name": "private-name"}}),
                                          "roles": module("12", {"private-role": {"name": "private-role"}})}}},
                  "operational_vlans": {"ACCESS_SWITCH": {"12": {"status": "response_received",
                       "payload": {"vlans": [{"id": 30, "name": "private-name"}]}}}}}
        base = {"status": "unresolved", "persona": "CAMPUS_AP", "scope": "11", "source_scope_kind": "device",
                "source_view": "effective", "source_module": "ap-port-profiles", "source": "private-profile",
                "path": ["switchport", "access-vlan"], "target_module": "layer2-vlan", "target": "30",
                "target_evidence": "target_view_unqualified"}
        role = {**base, "persona": "Library", "scope": "Library", "source_view": "library",
                "source_module": "policies", "target_module": "roles", "target": "private-role"}
        named = {**base, "source_module": "roles", "target": None,
                 "path": ["vlan-parameters", "access-vlan-name"],
                 "role_vlan_name_review": {"configured_name": "private-name", "status": "no_observed_candidate"}}
        before = json.dumps(bundle, sort_keys=True)
        result = residual_capture_evidence(bundle, [base, role, named])
        vlan = next(r for r in result if r["source_module"] == "ap-port-profiles")
        self.assertEqual(vlan["configuration_context"], "other_scope")
        self.assertEqual(vlan["monitoring_context"], "same_site")
        self.assertEqual(next(r for r in result if r["source_module"] == "policies")["configuration_context"], "other_scope")
        self.assertEqual(next(r for r in result if r["identity_kind"] == "vlan_name")["configuration_context"], "other_scope")
        self.assertNotIn("private", json.dumps(result))
        self.assertEqual(json.dumps(bundle, sort_keys=True), before)
        bundle["operational_vlans"]["ACCESS_SWITCH"]["12"]["payload"]["vlans"].append({"id": 30})
        result = residual_capture_evidence(bundle, [base])
        self.assertEqual(result[0]["monitoring_context"], "not_observed")
        self.assertEqual(residual_capture_evidence(bundle, [{**base, "status": "conflicting_observation"}]), [])
