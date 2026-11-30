import unittest,tempfile
from pathlib import Path
from unittest.mock import Mock,patch
from aruba_central.engineering_projects import create_project,list_projects,project_review,delete_project

class ProjectTests(unittest.TestCase):
    def test_validated_record_stays_local_and_stale_selection_is_unqualified(self):
        with tempfile.TemporaryDirectory() as d:
            workspace=Mock(directory=Path(d))
            manifest={"snapshot":"capture","selections":[{"id":"a","destination":"library"}]}
            with patch("aruba_central.engineering_projects.validate_selection",return_value={"review_export_gates_passed":True}):
                record=create_project(workspace,"Plan","Notes",manifest)
                self.assertEqual(list_projects(d),[record])
                self.assertEqual(project_review(workspace,record)["state"],"review_gates_passed")
            with patch("aruba_central.engineering_projects.validate_selection",side_effect=ValueError):
                self.assertEqual(project_review(workspace,record)["state"],"snapshot_or_selection_unverified")
            self.assertFalse(record["safe_to_apply"])
            delete_project(d,record["id"])
            self.assertEqual(list_projects(d),[])
            with self.assertRaises(ValueError):delete_project(d,"../other")

    def test_invalid_manifest_rejected_before_validation_or_write(self):
        with tempfile.TemporaryDirectory() as d:
            workspace=Mock(directory=Path(d))
            with patch("aruba_central.engineering_projects.validate_selection") as validate:
                for manifest in ({"value":float("nan")},{"value":"😀"*4000}):
                    with self.assertRaises(ValueError):create_project(workspace,"Plan","",manifest)
                validate.assert_not_called()
            self.assertEqual(list(Path(d).iterdir()),[])

    def test_revisions_preserve_parent_and_validate_independently(self):
        with tempfile.TemporaryDirectory() as d:
            workspace=Mock(directory=Path(d))
            with patch("aruba_central.engineering_projects.validate_selection",return_value={"review_export_gates_passed":True}) as validate:
                parent=create_project(workspace,"Original","Old",{"snapshot":"a"})
                child=create_project(workspace,"Revision","New",{"snapshot":"b"},parent=parent["id"])
                self.assertEqual(child["parent"],parent["id"])
                self.assertEqual(validate.call_count,2)
                self.assertIn(parent,list_projects(d))
                self.assertIn(child,list_projects(d))
                with self.assertRaises(ValueError):create_project(workspace,"Invalid","",{},parent="0"*32)
                self.assertEqual(validate.call_count,2)
                delete_project(d,parent["id"])
                self.assertEqual(list_projects(d),[child])

    def test_project_comparison_requires_exact_binding_and_reports_selection_changes(self):
        from aruba_central.engineering_projects import compare_projects
        def record(selection,binding="same"):
            return {"manifest":{"snapshot":"a","snapshot_binding":binding,"selections":[{"id":i,"destination":d} for i,d in selection]}}
        with patch("aruba_central.engineering_projects.validate_selection",return_value={"review_export_gates_passed":True}):
            before=record([("a",None),("b","library")])
            after=record([("b","2"),("c",None)])
            result=compare_projects(Mock(),before,after)
            self.assertEqual(result["counts"],{"removed":1,"destination_changed":1,"added":1})
            self.assertFalse(result["safe_to_apply"])
            self.assertEqual(compare_projects(Mock(),before,record([],"other"))["state"],"different_snapshot_bindings")
        with patch("aruba_central.engineering_projects.validate_selection",side_effect=ValueError):
            self.assertEqual(compare_projects(Mock(),before,after)["state"],"selection_unverified")

    def test_revision_lineage_reports_missing_parents_and_cycles(self):
        from aruba_central.engineering_projects import revision_lineage
        records=[{"id":"a"},{"id":"b","parent":"a"},{"id":"c","parent":"b"}]
        report=revision_lineage(records,"c")
        self.assertEqual(report["state"],"complete")
        self.assertEqual([r["id"] for r in report["chain"]],["a","b","c"])
        self.assertEqual(revision_lineage(records[1:],"c")["state"],"missing_parent")
        records[0]["parent"]="c"
        self.assertEqual(revision_lineage(records,"c")["state"],"cycle")
        with self.assertRaises(ValueError):revision_lineage(records,"unknown")

    def test_project_detail_reconstructs_once_and_preserves_blocked_validation(self):
        with patch("aruba_central.review_manifest.selection_with_plan",return_value=({"review_export_gates_passed":False},None)) as selection:
            result=project_review(Mock(),{"manifest":{}},include_plan=True)
            self.assertEqual(result["state"],"review_blocked")
            self.assertIsNone(result["plan"])
            selection.assert_called_once()
