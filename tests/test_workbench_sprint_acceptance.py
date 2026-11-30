import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.workbench_sprint_acceptance import workbench_acceptance,policy_sample,nac_sample
from test_consolidation import fixture


class WorkbenchSprintAcceptanceTests(unittest.TestCase):
    def test_existing_capture_report_generation_and_zero_network_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            path=Path(directory)/name
            path.write_text(json.dumps(fixture()))
            before=path.read_bytes()
            report=workbench_acceptance(directory,name)
            self.assertEqual(path.read_bytes(),before)
            self.assertTrue(report["same_capture_verified"])
            self.assertEqual(report["central_api_requests"],0)
            self.assertEqual(report["central_mutations"],0)
            self.assertEqual(report["optimization"]["objectives"],3)
            self.assertTrue(report["customer_report"]["worksheet_totals_reconciled"])
            self.assertFalse(report["customer_report"]["actual_user_usability_verified"])
            self.assertFalse(report["safe_to_apply"])
            self.assertFalse(report["live_semantics_verified"])
            for private in ("Switch A","Local repeat","config-audit-example.json"):
                self.assertNotIn(private,json.dumps(report))

    def test_policy_sample_retains_action_evidence_without_body(self):
        bundle={"results":{},"library":{"modules":{"policies":{"status":"list_parsed","profiles":{"PRIVATE-POLICY":{
            "name":"PRIVATE-POLICY","type":"POLICY_TYPE_SECURITY","security-policy":{"type":"SECURITY_POLICY_TYPE_DEFAULT",
            "policy-rule":[{"action":{"type":"ALLOW","PRIVATE-FIELD":True}},{"action":{"type":"DENY"}}]}}}}}}}
        report=policy_sample(bundle)
        self.assertEqual(report["policy_bodies"],1)
        self.assertEqual(report["action_evidence"],{"additional_action_fields":1,"literal_action_type_observed":1})
        self.assertNotIn("PRIVATE",json.dumps(report))
