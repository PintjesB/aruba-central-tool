import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from aruba_central.private_files import checkpoint_collection_lock, publish_text, workspace_collection_lock


class PrivateFileTests(unittest.TestCase):
    def test_os_serializes_collections_across_processes(self):
        child = (
            "import sys\n"
            "from pathlib import Path\n"
            "from aruba_central.private_files import WorkspaceBusyError, workspace_collection_lock\n"
            "try:\n"
            "    with workspace_collection_lock(Path(sys.argv[1])):\n"
            "        pass\n"
            "except WorkspaceBusyError:\n"
            "    sys.exit(75)\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            command = [sys.executable, "-c", child, directory]
            with workspace_collection_lock(path):
                result = subprocess.run(command, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 75, result.stderr.decode(errors="replace"))
            subprocess.run(command, check=True, timeout=15)

    def test_publication_is_exclusive_with_no_partial_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            publish_text(path, "initial\n")
            with self.assertRaises(FileExistsError):
                publish_text(path, "replacement\n")
            self.assertEqual(path.read_text(encoding="utf-8"), "initial\n")
            self.assertEqual(list(path.parent.iterdir()), [path])
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_cli_rejects_an_in_use_checkpoint_before_connecting(self):
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / "collection.db"
            output = Path(directory) / "audit.json"
            command = [sys.executable, "-m", "aruba_central", "config-audit",
                       "--checkpoint", str(checkpoint), "--resume", "--output", str(output)]
            with checkpoint_collection_lock(checkpoint):
                result = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 1)
            self.assertIn("Another collection is already using this checkpoint", result.stderr)
            self.assertFalse(output.exists())
            self.assertFalse(checkpoint.exists())
            with checkpoint_collection_lock(checkpoint):
                pass
