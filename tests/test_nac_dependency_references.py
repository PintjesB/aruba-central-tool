import unittest
from aruba_central.advanced_review import advanced_analysis,library_usage,preferred_duplicate,duplicate_migration_preview
from aruba_central.dependency_impact import dependency_impact
from aruba_central.optimization_dependencies import attach_dependency_review
from aruba_central.retention_review import retention_comparison
from test_nac_authorization import captured,radius


class NACDependencyTests(unittest.TestCase):
    def test_nac_candidates_are_visible_without_proven_device_consumers(self):
        bundle={"results":{},"library":{"modules":{"roles":captured({"Office":{"name":"Office","enable":True},
            "Other":{"name":"Other","enable":True}})},"assignments":{"status":"response_received","rows":[]}},
            "nac_configuration":{"authz-policies":captured({"p":{"name":"Policy","position":1,"enable":True,
                "default-enf-profile":radius(("ATTR_VLAN_ID","20"),("UNKNOWN_ENUM","Office")),"rule":[]}})}}
        refs=advanced_analysis(bundle)["references"]
        self.assertEqual({(r["target_module"],r["target"]) for r in refs},{("roles","Office"),("layer2-vlan","20")})
        self.assertTrue(all(r["source_view"]=="tenant" and r["status"]=="conditional_enforcement_candidate" for r in refs))
        role_ref=next(r for r in refs if r["target_module"]=="roles")
        vlan_ref=next(r for r in refs if r["target_module"]=="layer2-vlan")
        self.assertEqual(role_ref["nac_target_visibility"], {"library_status":"observed","device_states":{}})
        self.assertEqual(vlan_ref["nac_target_visibility"], {"library_status":"not_assessed","device_states":{}})
        self.assertEqual(role_ref["status"],"conditional_enforcement_candidate")
        impact=dependency_impact(refs,"roles","Office")
        self.assertEqual(len(impact["direct"]),1)
        self.assertEqual(impact["paths"],[])
        u=library_usage(bundle,"roles",["Office","Other"],refs)
        self.assertEqual(u["Office"]["reference_count"],0)
        self.assertEqual(u["Office"]["conditional_nac_observations"],1)
        self.assertIsNone(preferred_duplicate(u))
        self.assertEqual(retention_comparison(u,None)["short_reason"],"Conditional NAC dependencies")
        plan=duplicate_migration_preview("roles",u,"Other",bundle)
        self.assertEqual(plan["recipient_review"],[])
        self.assertIn("NAC enforcement candidate",plan["unresolved_recipient_observations"][0]["reason"])
        finding={"persona":"ACCESS_SWITCH","module":"roles","identity":"Office"}
        report=attach_dependency_review([finding],refs)[0]["dependency_review"]
        self.assertEqual(len(report["other_function_consumers"]),1)
        self.assertEqual(report["observed_consumer_devices"],0)


    def test_candidate_visibility_counts_exact_targets_without_reclassifying(self):
        from aruba_central.nac_dependency_references import candidate_visibility
        bindings={"role_enforcement":{"visibility":{"private-role":{
            "library_status":"individual_evidence_conflict",
            "devices":[{"status":"observed"},{"status":"individual_only"},
                       {"status":"count_confirmed_absence"},{"status":"unverified"}]}}},
                  "vlan_visibility":{"37":[{"status":"observed"},{"status":"observed"}]}}
        self.assertEqual(candidate_visibility("roles","private-role",bindings),
                         {"library_status":"individual_evidence_conflict",
                          "device_states":{"observed":1,"individual_only":1,
                                           "count_confirmed_absence":1,"unverified":1}})
        self.assertEqual(candidate_visibility("layer2-vlan","37",bindings),
                         {"library_status":"not_assessed","device_states":{"observed":2}})
        self.assertEqual(candidate_visibility("roles","unknown",bindings),
                         {"library_status":"unverified","device_states":{}})
        self.assertEqual(candidate_visibility("layer2-vlan",None,bindings),
                         {"library_status":"unverified","device_states":{}})


    def test_actual_wrapper_and_omitted_defaults_qualify_literal_not_combined_attributes(self):
        from aruba_central.nac_dependency_references import nac_dependency_references
        from aruba_central.reference_gap_probe import qualification
        profile={"profile-id":"p","profile-name":"private-profile","type":"RADIUS",
                 "radius-profile":{"defined-attr":[{"attr-name":"ATTR_ARUBA_ROLE","value":"Office"}]}}
        policy={"name":"Policy","position":1,"enable":True,
                "rule":[{"position":1,"enf-profile":[profile]}]}
        bundle={"results":{},"library":{"modules":{"roles":captured({"Office":{"name":"Office"}})}},
                "nac_configuration":{"authz-policies":captured({"p":policy})}}
        refs=nac_dependency_references(bundle)
        self.assertEqual(len(refs),1)
        ref=refs[0]
        self.assertTrue(ref["nac_source_attributes_qualified"])
        self.assertFalse(ref["enforcement_qualified"])
        self.assertEqual(ref["nac_default_profile_state"],"omitted")
        self.assertIsNone(ref["rule_enabled"])
        self.assertEqual(ref["status"],"conditional_enforcement_candidate")
        counts=qualification(bundle,refs)["residual_candidate_evidence"]["conditional_nac_context"]
        self.assertEqual(counts["qualified_literal_source_attributes"],1)
        self.assertEqual(counts["qualified_candidate_attributes"],0)
        self.assertEqual(counts["default_profile_omitted"],1)
        self.assertEqual(counts["rule_occurrences_state_unknown"],1)
        self.assertEqual(counts["default_enforcement_occurrences"],0)
        policy["default-enf-profile"]=[]
        ref=nac_dependency_references(bundle)[0]
        self.assertTrue(ref["enforcement_qualified"])
        self.assertEqual(ref["nac_default_profile_state"],"qualified")
        profile["profile-name"]=42
        ref=nac_dependency_references(bundle)[0]
        self.assertFalse(ref["nac_source_attributes_qualified"])
        self.assertFalse(ref["enforcement_qualified"])
