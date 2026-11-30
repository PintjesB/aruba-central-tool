import unittest
from aruba_central.migration_review_sequence import migration_review_sequence

class MigrationReviewSequenceTests(unittest.TestCase):
    def test_preparation_then_reverse_cleanup_and_blocked_unknowns(self):
        def proposal(i):
            return {"id":i,"persona":"ACCESS_SWITCH","module":"roles","identity":i,"action":"promote_local",
                    "selected_destination":{"kind":"global","scope":"1"},"sources":[{"scope":"3","kind":"device"}],
                    "local":{"name":i},"recipient_evidence":{"known":[{"scope":"3"}],"unknown":[]},
                    "destination_prerequisites":{"truncated":False,"references":[]}}
        a,b=proposal("a"),proposal("b")
        plan={"selection_manifest":{},"recommendations":[a,b],"review_order":["a","b"],"cleanup_review_order":["b","a"],
              "validation":{"uncertain_recipient_pairs":0,"possible_recipient_overlap_pairs":0}}
        live={"selection_manifest":{},"status":"selected_collections_unchanged","budget_exhausted":False}
        result=migration_review_sequence(plan,live)
        self.assertEqual([s["proposal"] for s in result["stages"]],["a","b","b","a"])
        self.assertEqual(result["stages"][0]["state"],"operator_review_required")
        self.assertTrue(all(s["state"].startswith("blocked") for s in result["stages"][2:]))
        b["selected_destination"]["additional_devices"]=[{"scope":"4"}]
        self.assertIn("additional_recipients_require_review",migration_review_sequence(plan,live)["stages"][1]["reasons"])
        self.assertFalse(result["execution_authorized"])
        live["status"]="review_required"
        self.assertEqual(migration_review_sequence(plan,live)["stages"][0]["state"],"blocked")

    def test_independent_evidence_limits_block_preparation(self):
        p={"id":"a","persona":"ACCESS_SWITCH","module":"roles","identity":"r","action":"remove_override",
           "selected_destination":None,"sources":[],"local":{"name":"r"},"recipient_evidence":{"unknown":[]},
           "destination_prerequisites":{"truncated":False,"references":[]}}
        plan={"selection_manifest":{},"recommendations":[p],"review_order":["a"],"cleanup_review_order":["a"],
              "validation":{"uncertain_recipient_pairs":0,"possible_recipient_overlap_pairs":0}}
        live={"selection_manifest":{},"status":"review_required","budget_exhausted":False,"assignment_state":"collection_unqualified",
              "observations":[{"collection_gap_reason":"both_empty_uncounted","positive_profile_comparison":{"different_observations":1}}],
              "keyed_assignment_evidence":{"outcomes":{"body_different":1}},
              "positive_assignment_comparison":{"different_bodies":1,"conflicting_baseline_identities":1,"invalid_fresh_records":1}}
        report=migration_review_sequence(plan,live)
        reasons=report["stages"][0]["reasons"]
        self.assertIn("assignment_collection_completeness_unverified",reasons)
        self.assertIn("empty_collections_do_not_establish_absence",reasons)
        self.assertIn("positive_profile_difference_observed",reasons)
        self.assertIn("keyed_assignment_body_disagreement",reasons)
        self.assertIn("positive_assignment_body_difference_observed",reasons)
        self.assertIn("assignment_identity_body_conflict",reasons)
        self.assertIn("assignment_record_identity_unqualified",reasons)
        self.assertFalse(report["execution_authorized"])
        self.assertFalse(report["rollback_qualified"])

    def test_keyed_profile_conflict_blocks_preparation_even_if_collection_summary_is_unchanged(self):
        p={"id":"a","persona":"ACCESS_SWITCH","module":"roles","identity":"r","action":"remove_override",
           "selected_destination":None,"sources":[],"local":{"name":"r"},"recipient_evidence":{"unknown":[]},
           "destination_prerequisites":{"truncated":False,"references":[]}}
        plan={"selection_manifest":{},"recommendations":[p],"review_order":["a"],"cleanup_review_order":["a"],
              "validation":{"uncertain_recipient_pairs":0,"possible_recipient_overlap_pairs":0}}
        live={"selection_manifest":{},"status":"selected_collections_unchanged","budget_exhausted":False,
              "keyed_profile_evidence":{"outcomes":{"body_different":1}},
              "observations":[{"status":"baseline_individual_conflict"}]}
        result=migration_review_sequence(plan,live)
        self.assertEqual(result["stages"][0]["state"],"blocked")
        self.assertIn("keyed_profile_body_disagreement",result["stages"][0]["reasons"])
        self.assertIn("baseline_collection_and_individual_evidence_conflict",result["stages"][0]["reasons"])
        self.assertFalse(result["execution_authorized"])

    def test_project_preparation_separates_saved_gaps_from_fresh_qualification(self):
        from aruba_central.migration_review_sequence import project_preparation_summary
        def p(i):
            return {"id":i,"persona":"ACCESS_SWITCH","module":"roles","identity":i,"action":"remove_override",
                "selected_destination":None,"sources":[{"scope":"3"}],"recipient_evidence":{"known":[{"scope":"3"}],"unknown":[]},
                "destination_prerequisites":{"truncated":False,"references":[]}}
        a,b=p("a"),p("b")
        b["destination_prerequisites"]["transitive_prerequisites"]={"rows":[{"status":"target_unqualified"}]}
        plan={"recommendations":[a,b],"review_order":["a","b"],"cleanup_review_order":["b","a"],
            "validation":{"observed_recipient_pairs":1,"uncertain_recipient_pairs":0,"possible_recipient_overlap_pairs":0}}
        report=project_preparation_summary(plan)
        self.assertEqual(report["counts"],{"fresh_evidence_required":1,"captured_review_blockers":1})
        self.assertEqual([r["cleanup_position"] for r in report["rows"]],[2,1])
        self.assertEqual(report["rows"][1]["downstream_gaps"],1)
        self.assertIn("transitive_prerequisites_unqualified",report["rows"][1]["reasons"])
        self.assertFalse(report["live_preflight_qualified"])
        self.assertFalse(report["execution_authorized"])


    def test_private_migration_baseline_preserves_context_roles_and_no_operations(self):
        from aruba_central.migration_review_baseline import migration_baseline
        from test_consolidation import fixture
        bundle=fixture()
        p={"id":"a","persona":"ACCESS_SWITCH","module":"layer2-vlan","identity":"30","action":"reuse_library",
           "selected_destination":{"kind":"library"},"sources":[{"scope":"3","kind":"device"}],
           "recipient_evidence":{"known":[{"scope":"3"}],"unknown":[{"scope":"5"}]}}
        plan={"selection_manifest":{},"recommendations":[p],"review_order":["a"],"cleanup_review_order":["a"]}
        result=migration_baseline(bundle,plan)
        row=result["rows"][0]
        self.assertEqual(len(row["captured_contexts"]),4)
        recipient=next(r for r in row["captured_contexts"] if r["scope"]=="3" and r["view"]=="effective")
        self.assertEqual(recipient["purposes"],["known_recipient","original_source"])
        unknown=next(r for r in row["captured_contexts"] if r["scope"]=="5")
        self.assertNotEqual(unknown["observation"]["state"],"absent")
        self.assertFalse(row["executable_operations_generated"])
        self.assertFalse(result["rollback_qualified"])
        self.assertFalse(result["safe_to_apply"])
