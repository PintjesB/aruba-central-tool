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
