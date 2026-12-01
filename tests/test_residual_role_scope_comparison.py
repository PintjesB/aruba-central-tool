import json
import unittest

from aruba_central.residual_role_scope_comparison import compare, field, inspect


class ResidualRoleScopeTests(unittest.TestCase):
    def test_exact_scopes_and_control_do_not_leak_names(self):
        def view(profiles):
            return {"status": "list_parsed", "count_confirmed": True, "profiles": profiles}
        role = {"name": "Private-role", "vlan-parameters": {"access-vlan-name": "Private-vlan",
                                                            "wired-access-vlan-id": 37}}
        control = {"name": "Private-control", "vlan-parameters": {"wired-access-vlan-id": 39}}
        lib = view({"Private-role": role, "Private-control": control})
        inherited = view({**lib["profiles"], "Private-role": {**role, "@": {
            "aruba-annotation:inherited": True, "aruba-annotation:object_type": "SHARED"}}})
        vlans = view({"37": {"name": "Other"}, "39": {"name": "Guest"}})
        scopes = [{"id": "10", "kind": "site", "metadata": {"id": 100}},
                  {"id": "11", "kind": "device", "metadata": {"siteId": 100}}]
        def module(v):
            return {"scope_results": [{"scope": i, "effective_view": v, "local_view": view({})}
                                      for i in ("10", "11")]}
        bundle = {"library": {"modules": {"roles": lib, "layer2-vlan": vlans}},
                  "results": {"ACCESS_SWITCH": {"scopes": scopes,
                              "modules": {"roles": module(inherited), "layer2-vlan": module(vlans)}}}}
        ref = {"source_module": "roles", "target_module": "layer2-vlan",
               "path": ["vlan-parameters", "access-vlan-name"], "status": "unresolved",
               "source": "Private-role", "persona": "ACCESS_SWITCH", "scope": "11",
               "source_scope_kind": "device", "source_view": "effective", "target": None}
        report, private = compare(bundle, [ref], "Private-control")
        self.assertEqual(report["remaining_role_observations"], 1)
        self.assertEqual(len(private), 6)
        row = next(r for r in report["groups"] if r["group"] == "residual" and r["context"] == "device")
        self.assertEqual(row["numeric_target_counts"], {"vlan_identity_observed": 1})
        self.assertEqual(row["matching_library_fields"], 1)
        self.assertEqual(row["inherited_true"], 1)
        self.assertEqual(row["local_status_counts"], {"count_confirmed_absence": 1})
        self.assertEqual(row["field_states"]["access-vlan-id"], {"omitted": 1})
        self.assertNotIn("Private", json.dumps(report))
        self.assertFalse(report["safe_to_apply"])

    def test_literal_empty_zero_and_omission_remain_distinct(self):
        self.assertEqual(field({}, ("x",)), {"state": "omitted"})
        self.assertEqual(field({"x": None}, ("x",)), {"state": "null"})
        self.assertEqual(field({"x": ""}, ("x",)), {"state": "empty"})
        self.assertEqual(field({"x": 0}, ("x",)), {"state": "explicit", "value": 0})
        self.assertEqual(inspect({}, "Library", "", {}, "library", "role", {})["status"], "view_unqualified")
