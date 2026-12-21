import json
import os
import stat
import subprocess
import sys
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

    @unittest.skipUnless(os.name == "posix", "POSIX creation modes")
    def test_summary_and_engineering_exports_request_owner_only_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            capture = root / "config-audit-example.json"
            capture.write_text(json.dumps(fixture()), encoding="utf-8")
            output = root / "reports"
            # Child-only umask, so this test never alters the runner's other threads.
            subprocess.run(
                [sys.executable, "-B", "-m", "aruba_central.customer_report_export",
                 "--directory", str(root), "--output", str(output), "--detailed"],
                cwd=Path(__file__).resolve().parents[1], umask=0o022,
                check=True, capture_output=True, text=True,
            )
            files = sorted(output.iterdir())
            self.assertIn("customer-assessment.xlsx", [p.name for p in files])
            self.assertIn("engineering-assessment.html", [p.name for p in files])
            self.assertTrue(any(p.name.startswith("engineering-assessment") and p.suffix == ".xlsx" for p in files))
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o700)
            for path in files:
                with self.subTest(filename=path.name):
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
