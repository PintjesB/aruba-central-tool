import unittest
import json
from aruba_central.module_contract_register import module_contract_register
from aruba_central.central_tool import CONFIG_MODULES

class ModuleContractRegisterTests(unittest.TestCase):
    def test_all_modules_and_literal_identity_cardinality_without_private_values(self):
        view={"status":"list_parsed","count_confirmed":True,
              "profiles":{"PRIVATE-NAME":{"name":"PRIVATE-NAME","@":{"aruba-annotation:is_default":False}},
                          "PRIVATE-WRONG":{"name":"PRIVATE-DIFFERENT"}}}
        bundle={"results":{"ACCESS_SWITCH":{"scopes":[{"id":"PRIVATE-SCOPE","kind":"device"}],
            "modules":{"roles":{"scope_results":[{"scope":"PRIVATE-SCOPE","scope_kind":"device",
                        "local_view":view,"effective_view":{**view,"pagination_status":"request_failed"}}]}}}},
            "library":{"modules":{"roles":{"status":"list_parsed","count_confirmed":True,"profiles":{}}}}}
        report=module_contract_register(bundle)
        rows={r["module"]:r for r in report["rows"]}
        self.assertEqual(set(rows),set(CONFIG_MODULES))
        r=rows["roles"]
        self.assertEqual(r["observations"]["local"]["matching_identity"],1)
        self.assertEqual(r["observations"]["local"]["identity_unqualified"],1)
        self.assertEqual(r["observations"]["local"]["counted_multiple"],1)
        self.assertEqual(r["observations"]["local"]["explicit_default_false"],1)
        self.assertEqual(r["observations"]["effective"]["cardinality_unverified"],1)
        self.assertEqual(r["observations"]["library"]["counted_zero"],1)
        self.assertFalse(r["schema_verified"])
        self.assertFalse(r["cardinality_semantics_verified"])
        self.assertFalse(report["safe_to_apply"])
        self.assertNotIn("PRIVATE",json.dumps(report))
        bundle["results"]["ACCESS_SWITCH"]["scopes"].append({"id":"PRIVATE-SCOPE","kind":"site"})
        r=next(r for r in module_contract_register(bundle)["rows"] if r["module"]=="roles")
        self.assertEqual(r["observations"]["local"],{})
        self.assertEqual(r["collections"]["local"]["ambiguous_selector"],1)

    def test_keyed_body_identity_must_match_and_vlan_key_is_canonical(self):
        bundle={"keyed_profile_details":{"profiles":{"Library":{"":{"layer2-vlan":{
            "20":{"library":{"status":"identity_observed","profile":{"vlan":20},"differences":[]}},
            "21":{"library":{"status":"identity_observed","profile":{"vlan":22},"differences":[]}}
        }}}}}}
        row=next(r for r in module_contract_register(bundle)["rows"] if r["module"]=="layer2-vlan")
        self.assertEqual(row["individual"]["library"],{"identical":1,"identity_unqualified":1})
        self.assertGreater(row["documented_default_hint_count"],0)
        self.assertFalse(row["defaults_verified"])


    def test_reference_evidence_is_anonymous_and_excludes_conditional_nac(self):
        from aruba_central.module_contract_register import module_reference_evidence
        rows=[{"source_module":"roles","target_module":"layer2-vlan","source_view":"effective",
               "source":"PRIVATE-SOURCE","target":"PRIVATE-TARGET","status":"observed"},
              {"source_module":"roles","target_module":"layer2-vlan","source_view":"effective",
               "status":"unresolved"},
              {"source_module":"roles","source_view":"effective","status":"PRIVATE-STATUS"},
              {"source_module":"roles","source_view":"effective","status":"observed","source_evidence":"nac_enforcement"},
              {"source_module":"PRIVATE-MODULE","status":"observed"}]
        report=module_reference_evidence(rows)
        self.assertEqual(len(report["rows"]),1)
        self.assertEqual(report["rows"][0]["records"],3)
        self.assertEqual(report["rows"][0]["observed"],1)
        self.assertEqual(report["rows"][0]["unresolved"],1)
        self.assertEqual(report["rows"][0]["other"],1)
        self.assertFalse(report["complete"])
        self.assertNotIn("PRIVATE",json.dumps(report))
