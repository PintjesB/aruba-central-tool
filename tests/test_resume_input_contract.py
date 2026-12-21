"""Invalid resume requests must not initialize a Central client or query inventory."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aruba_central import central_tool


class ResumeInputContractTests(unittest.TestCase):
    def test_cli_requires_checkpoint_before_connection(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root) / "new.json"
            with patch.object(central_tool.sys, "argv",
                              ["aruba", "config-audit", "--output", str(out), "--resume"]), \
                 patch.object(central_tool, "Central", side_effect=AssertionError("unexpected client")), \
                 contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit) as stopped:
                    central_tool.main()
            self.assertEqual(stopped.exception.code, 2)
            self.assertIn("--resume requires --checkpoint", stderr.getvalue())
            self.assertFalse(out.exists())

    def test_programmatic_resume_rejects_missing_path_before_inventory_reads(self):
        with patch.object(central_tool, "inventory", side_effect=AssertionError("unexpected inventory read")):
            with self.assertRaisesRegex(ValueError, "explicit checkpoint path"):
                central_tool.configuration_audit(object(), resume=True)
