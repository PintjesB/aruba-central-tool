import json
import unittest
from unittest.mock import Mock

from aruba_central.residual_role_runtime_probe import residual_targets, candidate_vlan_names, runtime_probe


def snapshot():
    return {"region": "region", "results": {"ACCESS_SWITCH": {"scopes": [
        {"id": "10", "kind": "site", "metadata": {"id": 100}},
        {"id": "11", "kind": "device", "name": "Private switch",
         "metadata": {"serialNumber": "TESTSERIAL", "siteId": 100}}],
        "modules": {}}}, "library": {"modules": {}}}


def client_row(role="Private-role", mac="00:11:22:33:44:55", **changes):
    return {"role": role, "status": "Connected", "macAddress": mac,
            "connectedDeviceSerial": "TESTSERIAL", "vlanId": 37, **changes}


class ResidualRoleRuntimeTests(unittest.TestCase):
    def probe(self, responses, roles=None, **options):
        b = snapshot()
        c = Mock(base="region")
        c.get.side_effect = responses
        report, private = runtime_probe(c, b, roles or {"Private-role", "Other-role"},
                                        discover=lambda *_: b["results"], **options)
        return report, private, c

    def test_exact_scoped_role_and_device_evidence_stays_private(self):
        report, private, client = self.probe([{"items": [client_row()]}])
        self.assertEqual(report["clients_observed"], 1)
        self.assertEqual(report["distinct_roles_observed"], 1)
        self.assertEqual(report["roles_without_observed_clients"], 1)
        self.assertEqual(report["roles_with_observed_vlan_id"], 1)
        self.assertEqual(report["authorization_decisions_verified"], 0)
        self.assertFalse(report["safe_to_apply"])
        self.assertFalse(report["complete"])
        self.assertEqual(private[0]["vlan_id"], "37")
        self.assertEqual(private[0]["role"], "Private-role")
        self.assertFalse(private[0]["actual_authorization_verified"])
        self.assertNotIn("Private-role", json.dumps(report))
        self.assertNotIn("TESTSERIAL", json.dumps(report))
        self.assertNotIn("001122334455", json.dumps(report))
        client.get.assert_called_once_with("/network-monitoring/v1/clients", **{
            "site-id": "100", "filter": "status eq 'Connected' and role in ('Other-role', 'Private-role')",
            "limit": 100, "next": "1", "sort": "macAddress asc"})

    def test_ignored_filter_and_unqualified_context_never_match(self):
        report, private, _ = self.probe([{"items": [client_row(), client_row("unexpected")]}])
        self.assertEqual(report["site_outcomes"]["filter_unqualified"], 1)
        self.assertEqual(private, [])
        report, private, _ = self.probe([{"items": [client_row(connectedDeviceSerial="WRONG")]}])
        self.assertEqual(report["site_outcomes"]["client_identity_unqualified"], 1)
        self.assertEqual(private, [])

    def test_duplicate_client_and_invalid_cursor_do_not_create_identity(self):
        report, private, _ = self.probe([{"items": [client_row()], "next": "2"},
                                          {"items": [client_row("Other-role")]}])
        self.assertEqual(report["duplicate_client_identities"], 1)
        self.assertEqual(private, [])
        report, private, _ = self.probe([{"items": [client_row()], "next": "1"}])
        self.assertEqual(report["site_outcomes"]["cursor_unqualified"], 1)
        self.assertEqual(private, [])

    def test_page_bound_retains_positive_not_absence(self):
        report, private, client = self.probe([{"items": [client_row()], "next": "2"}], max_pages=1)
        self.assertEqual(report["site_outcomes"]["page_limit"], 1)
        self.assertEqual(len(private), 1)
        self.assertFalse(report["complete"])
        self.assertEqual(client.get.call_count, 1)

    def test_unqualified_role_selector_never_leaves_machine(self):
        b = snapshot()
        c = Mock(base="region")
        with self.assertRaises(ValueError):
            runtime_probe(c, b, {"bad'role"}, discover=lambda *_: b["results"])
        c.get.assert_not_called()

    def test_selected_vlan_name_is_not_inferred_from_role(self):
        b = snapshot()
        b["library"]["modules"]["layer2-vlan"] = {"status": "list_parsed", "profiles": {"37": {"name": "Actual name"}}}
        rows = candidate_vlan_names(b, "37")
        self.assertEqual(rows[0]["configured_name"], "Actual name")
        self.assertEqual(rows[1]["configured_name"], None)
        self.assertEqual(candidate_vlan_names(b, None), [])
        with self.assertRaises(ValueError):
            candidate_vlan_names(b, "37-39")

    def test_runtime_worklist_keeps_all_exact_rule_occurrences_and_config_targets(self):
        common = {"persona": "Library", "scope": "Library", "source_scope_kind": "library",
                  "source_view": "library", "status": "unresolved", "target_module": "layer2-vlan",
                  "source_module": "roles", "source": "Printer", "target": None,
                  "path": ["vlan-parameters", "access-vlan-name"], "target_evidence": "identity_unqualified"}
        nac = {**common, "persona": "NAC", "scope": "NAC", "source_scope_kind": "tenant", "source_view": "tenant",
               "source_evidence": "nac_enforcement", "source_module": "authz-policies", "source": "policy",
               "device": "Policy", "status": "conditional_enforcement_candidate",
               "target_module": "roles", "target": "Private-role", "attribute_status": "explicit_role_attribute",
               "path": ["rule", 0, "rule", "ATTR_ARUBA_ROLE"], "rule_index": 0}
        roles, config, rules = residual_targets([common, nac, {**nac, "rule_index": 1, "path": ["rule", 1, "rule", "ATTR_ARUBA_ROLE"]}])
        self.assertEqual(roles, {"Printer", "Private-role"})
        self.assertEqual(len(config), 1)
        self.assertEqual(len(rules), 2)
        self.assertTrue(all(not r["actual_authorization_verified"] for r in rules))


    def test_rule_name_requires_exact_captured_occurrence_and_position(self):
        from aruba_central.residual_role_runtime_probe import attach_rule_names
        bundle=snapshot()
        bundle["nac_configuration"]={"authz-policies":{"status":"list_parsed","profiles":{
            "policy":{"rule":[{"rule-name":"Private rule A","position":3},{"rule-name":"Private rule B","position":1}]}}}}
        rows=[{"policy_id":"policy","captured_rule_index":0,"rule_position":3},
              {"policy_id":"policy","captured_rule_index":1,"rule_position":1},
              {"policy_id":"policy","captured_rule_index":0,"rule_position":1},
              {"policy_id":"policy","captured_rule_index":None,"rule_position":1}]
        attach_rule_names(bundle,rows)
        self.assertEqual([r["rule_name"] for r in rows],["Private rule A","Private rule B",None,None])

    def test_documented_rule_name_and_conflicting_alias(self):
        from aruba_central.residual_role_runtime_probe import captured_rule_name
        self.assertEqual(captured_rule_name({"rule-name": "Exact name"}), "Exact name")
        self.assertIsNone(captured_rule_name({"name": "Policy name"}))
        self.assertIsNone(captured_rule_name({"rule-name": "Exact name", "name": "Different"}))
        self.assertIsNone(captured_rule_name({"rule-name": ""}))
        self.assertEqual(captured_rule_name({"rule-name": "Exact name", "name": "Exact name"}), "Exact name")
