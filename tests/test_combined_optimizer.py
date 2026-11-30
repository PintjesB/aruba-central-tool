import unittest
from unittest.mock import patch
from aruba_central.combined_optimizer import combined_optimization

class CombinedOptimizerTests(unittest.TestCase):
    def test_rejects_overlap_and_preserves_valid_manifest(self):
        from unittest.mock import Mock
        w=Mock()
        def row(identity):
            return {"id":identity,"module":"roles","identity":identity,"persona":"ACCESS_SWITCH","action":"promote_local",
                    "options":[{"kind":"library","scope":None,"label":"Library","unknown":0,"reference_gaps":0,"truncated":False,"conditional_reduction":2}]}
        ranked={"rows":[row("a"),row("b")],"eligible":2,"truncated":False}
        def validate(w,manifest):
            return {"review_export_gates_passed":len(manifest["selections"])==1,"possible_recipient_overlap_pairs":0}
        with patch("aruba_central.combined_optimizer.placement_optimizer",return_value=ranked),patch("aruba_central.combined_optimizer.snapshot_binding",return_value="binding"),patch("aruba_central.combined_optimizer.validate_selection",side_effect=validate),patch("aruba_central.combined_optimizer.reconstruct_selection",return_value={"validation":{"review_export_gates_passed":True}}):
            result=combined_optimization(w,"capture",{})
        self.assertEqual(result["manifest"]["selections"],[{"id":"a","destination":"library"}])
        self.assertEqual(result["conditional_reduction"],2)
        self.assertEqual(result["skipped"][0]["reason"],"combined_review_overlap_or_order")
        self.assertFalse(result["safe_to_apply"])


    def test_extra_recipients_require_explicit_review_choice(self):
        from unittest.mock import Mock
        row={"id":"a","module":"roles","identity":"a","persona":"ACCESS_SWITCH","action":"promote_local",
             "options":[{"kind":"group","scope":"2","label":"Group","unknown":0,"reference_gaps":0,"truncated":False,
                         "conditional_reduction":2,"additional":3,"additional_not_confirmed_matching":1}]}
        with patch("aruba_central.combined_optimizer.placement_optimizer",return_value={"rows":[row],"eligible":1,"truncated":False}),patch("aruba_central.combined_optimizer.snapshot_binding",return_value="binding"),patch("aruba_central.combined_optimizer.validate_selection",return_value={"review_export_gates_passed":True,"possible_recipient_overlap_pairs":0}),patch("aruba_central.combined_optimizer.reconstruct_selection",return_value={"validation":{"review_export_gates_passed":True}}):
            blocked=combined_optimization(Mock(),"capture",{})
            self.assertEqual(blocked["skipped"][0]["reason"],"additional_recipients_excluded")
            self.assertIsNone(blocked["manifest"])
            allowed=combined_optimization(Mock(),"capture",{},allow_additional=True)
            self.assertEqual(allowed["selected"][0]["additional_not_confirmed_matching"],1)
            self.assertFalse(allowed["safe_to_apply"])

    def test_comparison_uses_independent_objectives_and_one_binding(self):
        from aruba_central.combined_optimizer import compare_objectives
        from aruba_central.placement_optimizer import OBJECTIVES
        from unittest.mock import Mock
        result={"manifest":{"snapshot_binding":"same"}}
        with patch("aruba_central.combined_optimizer.snapshot_binding",return_value="same"),patch("aruba_central.combined_optimizer.combined_optimization",return_value=result) as run:
            scenarios=compare_objectives(Mock(),"capture",{},allow_additional=True)
            self.assertEqual(tuple(scenarios),OBJECTIVES)
            self.assertEqual([call.kwargs["objective"] for call in run.call_args_list],list(OBJECTIVES))
            self.assertTrue(all(call.kwargs["allow_additional"] for call in run.call_args_list))
        with patch("aruba_central.combined_optimizer.snapshot_binding",side_effect=["same","changed"]),patch("aruba_central.combined_optimizer.combined_optimization",return_value=result):
            with self.assertRaises(ValueError):compare_objectives(Mock(),"capture",{})

    def test_scenario_filters_exact_function_and_family(self):
        from aruba_central.combined_optimizer import scenario_findings
        bundle={"results":{"ACCESS_SWITCH":{"modules":{"roles":{},"layer2-vlan":{}}},"CAMPUS_AP":{"modules":{"roles":{}}}}}
        rows=[{"persona":"ACCESS_SWITCH","module":"roles"},{"persona":"ACCESS_SWITCH","module":"layer2-vlan"},{"persona":"CAMPUS_AP","module":"roles"}]
        self.assertEqual(scenario_findings(bundle,rows,"ACCESS_SWITCH","roles"),rows[:1])
        self.assertEqual(scenario_findings(bundle,rows,module="roles"),[rows[0],rows[2]])
        with self.assertRaises(ValueError):scenario_findings(bundle,rows,"CAMPUS_AP","layer2-vlan")

    def test_alternative_search_budget_is_explicit_and_expandable(self):
        from unittest.mock import Mock
        options=[{"kind":"group","scope":str(i),"label":str(i),"unknown":int(i<4),"reference_gaps":0,
                  "truncated":False,"conditional_reduction":1} for i in range(1,5)]
        row={"id":"a","module":"roles","identity":"a","persona":"ACCESS_SWITCH","action":"promote_local","options":options}
        ranked={"rows":[row],"eligible":1,"truncated":False}
        with patch("aruba_central.combined_optimizer.placement_optimizer",return_value=ranked),patch("aruba_central.combined_optimizer.snapshot_binding",return_value="binding"),patch("aruba_central.combined_optimizer.validate_selection",return_value={"review_export_gates_passed":True,"possible_recipient_overlap_pairs":0}),patch("aruba_central.combined_optimizer.reconstruct_selection",return_value={"validation":{"review_export_gates_passed":True}}):
            limited=combined_optimization(Mock(),"capture",{})
            expanded=combined_optimization(Mock(),"capture",{},alternative_limit=5)
        self.assertEqual(limited["excluded_with_unexamined_alternatives"],1)
        self.assertEqual(limited["skipped"][0]["unexamined_ranked_alternatives"],1)
        self.assertEqual(expanded["manifest"]["selections"],[{"id":"a","destination":"4"}])
        self.assertFalse(expanded["safe_to_apply"])


    def test_multiple_paths_find_combination_greedy_misses_and_obey_budget(self):
        from unittest.mock import Mock
        def option(kind,scope,label):
            return {"kind":kind,"scope":scope,"label":label,"unknown":0,"reference_gaps":0,"truncated":False,"conditional_reduction":1}
        def row(i,options):
            return {"id":i,"module":"roles","identity":i,"persona":"ACCESS_SWITCH","action":"promote_local","options":options}
        ranked={"rows":[row("a",[option("library",None,"Library"),option("group","2","Group")]),
                        row("b",[option("library",None,"Library")])],"eligible":2,"truncated":False}
        def validate(w,manifest):
            choices={(s["id"],s["destination"]) for s in manifest["selections"]}
            return {"review_export_gates_passed":not {("a","library"),("b","library")}<=choices,
                    "possible_recipient_overlap_pairs":0,"uncertain_recipient_pairs":0}
        with patch("aruba_central.combined_optimizer.placement_optimizer",return_value=ranked),patch("aruba_central.combined_optimizer.snapshot_binding",return_value="binding"),patch("aruba_central.combined_optimizer.validate_selection",side_effect=validate),patch("aruba_central.combined_optimizer.reconstruct_selection",return_value={"validation":{"review_export_gates_passed":True}}):
            greedy=combined_optimization(Mock(),"capture",{})
            wider=combined_optimization(Mock(),"capture",{},search_width=3)
            limited=combined_optimization(Mock(),"capture",{},search_width=3,validation_budget=1)
        self.assertEqual(len(greedy["selected"]),1)
        self.assertEqual(wider["manifest"]["selections"],[{"id":"a","destination":"2"},{"id":"b","destination":"library"}])
        self.assertEqual(len(wider["selected"]),2)
        self.assertLessEqual(limited["attempts"],1)
        self.assertTrue(limited["validation_budget_exhausted"])
        self.assertFalse(wider["global_optimum_verified"])
        self.assertFalse(wider["safe_to_apply"])


    def test_greedy_scenario_rejects_changed_snapshot_even_without_selected_rows(self):
        from unittest.mock import Mock
        with patch("aruba_central.combined_optimizer.placement_optimizer",
                   return_value={"rows": [], "eligible": 0, "truncated": False}), patch(
                   "aruba_central.combined_optimizer.snapshot_binding", side_effect=["before", "after"]):
            with self.assertRaisesRegex(ValueError, "Snapshot changed"):
                combined_optimization(Mock(), "capture", {})

    def test_greedy_budget_counts_all_unexamined_alternatives(self):
        from unittest.mock import Mock
        options = [{"kind": "group", "scope": str(i), "label": str(i), "unknown": 0,
                    "reference_gaps": 0, "truncated": False, "conditional_reduction": 1}
                   for i in range(5)]
        row = {"id": "a", "module": "roles", "identity": "a", "persona": "ACCESS_SWITCH",
               "action": "promote_local", "options": options}
        with patch("aruba_central.combined_optimizer.placement_optimizer",
                   return_value={"rows": [row], "eligible": 1, "truncated": False}), patch(
                   "aruba_central.combined_optimizer.snapshot_binding", return_value="binding"), patch(
                   "aruba_central.combined_optimizer.validate_selection",
                   return_value={"review_export_gates_passed": False, "possible_recipient_overlap_pairs": 0}):
            result = combined_optimization(Mock(), "capture", {}, alternative_limit=3, validation_budget=1)
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(result["skipped"][0]["unexamined_ranked_alternatives"], 4)
        self.assertTrue(result["validation_budget_exhausted"])


    def test_exact_objective_selection_differences_distinguish_none_and_absence(self):
        from aruba_central.combined_optimizer import objective_selection_differences
        from aruba_central.placement_optimizer import OBJECTIVES
        choices=[{"a":"library","b":None,"c":"2"},{"a":"library","c":"3"},{"a":"library","b":None,"c":"2"}]
        scenarios={}
        for objective, selection in zip(OBJECTIVES,choices):
            scenarios[objective]={"manifest":{"selections":[{"id":i,"destination":d} for i,d in selection.items()]},
                                  "selected":[{"id":i,"module":"roles","identity":i,"persona":"ACCESS_SWITCH"} for i in selection]}
        report=objective_selection_differences(scenarios)
        rows={r["id"]:r for r in report["rows"]}
        self.assertEqual(rows["a"]["state"],"same_exact_selection")
        self.assertEqual(rows["b"]["state"],"different_proposal_selection")
        self.assertTrue(rows["b"]["objectives"][0]["selected"])
        self.assertIsNone(rows["b"]["objectives"][0]["destination"])
        self.assertFalse(rows["b"]["objectives"][1]["selected"])
        self.assertEqual(rows["c"]["state"],"different_exact_destination")
        self.assertFalse(report["global_optimum_verified"])
        self.assertFalse(report["safe_to_apply"])
