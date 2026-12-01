import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from aruba_central.customer_report_export import export_customer_reports
from test_consolidation import fixture


class CustomerReportExportTests(unittest.TestCase):
    def test_export_saved_capture_without_live_client_or_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            capture = root / "config-audit-example.json"
            capture.write_text(json.dumps(fixture()), encoding="utf-8")
            before = capture.read_bytes()
            output = root / "reports"
            with patch("aruba_central.central_tool.Central.get", side_effect=AssertionError("Unexpected Central GET")):
                report = export_customer_reports(root, output, snapshot=capture.name)
            self.assertTrue(report["same_capture_verified"])
            self.assertEqual(report["central_api_requests"], 0)
            self.assertFalse(report["operator_usability_verified"])
            self.assertIn("Network configuration assessment", (output / "customer-assessment.html").read_text(encoding="utf-8"))
            with ZipFile(output / "customer-assessment.xlsx") as archive:
                self.assertIsNone(archive.testzip())
            self.assertEqual(capture.read_bytes(), before)
            with self.assertRaises(FileExistsError):
                export_customer_reports(root, output)
