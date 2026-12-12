"""Ephemeral OS keyring round trip on the GitHub-hosted Windows runner only."""

import os
import secrets
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aruba_central import network_monitor as monitor


class WindowsVaultTests(unittest.TestCase):
    def test_workspace_isolation_rotation_and_deletion(self):
        profile = [{"method": "central", "region": "https://de1.api.central.arubanetworks.com", "username": "ci"}]
        with tempfile.TemporaryDirectory() as temp:
            folders = [Path(temp) / name for name in ("first", "second")]
            for directory in folders:
                directory.mkdir()
            values = {}
            try:
                for directory in [*folders, folders[0]]:
                    value = secrets.token_hex(32)
                    with (
                        patch.object(sys.stdin, "isatty", return_value=True),
                        patch.object(monitor.getpass, "getpass", return_value=value),
                    ):
                        monitor.vault(directory, profile, "store")
                    values[directory] = value
                    for location, expected in values.items():
                        stored = monitor.vault(location, profile, "read")
                        self.assertTrue(secrets.compare_digest(stored["0"]["secret"], expected))
                    self.assertFalse(list(directory.iterdir()))
                with self.assertRaises(ValueError):
                    monitor.vault(folders[0], [dict(profile[0], username="another")], "read")
            finally:
                for directory in values:
                    monitor.vault(directory, profile, "forget")
            for directory in folders:
                with self.assertRaises(ValueError):
                    monitor.vault(directory, profile, "read")


if __name__ == "__main__":
    if not (
        sys.platform == "win32"
        and os.getenv("GITHUB_ACTIONS") == "true"
        and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
    ):
        raise SystemExit("Requires a GitHub-hosted Windows runner")
    unittest.main()
