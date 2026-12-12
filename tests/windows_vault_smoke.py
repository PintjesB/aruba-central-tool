"""Ephemeral OS keyring round trip on the GitHub-hosted Windows runner only."""

import io
import json
import os
import secrets
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from aruba_central import network_monitor as monitor


class WindowsVaultTests(unittest.TestCase):
    def test_two_monitor_cycles_from_native_vault(self):
        from test_monitor_commissioning import PROFILE, REFERENCE, responses

        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            config = directory / "accounts.json"
            config.write_text(json.dumps(PROFILE))
            expected = directory / "ref.json"
            expected.write_text(json.dumps(REFERENCE))
            args = ["--directory", temp, "--profile", str(config)]
            secret = secrets.token_hex(32)
            with (
                patch.object(sys.stdin, "isatty", return_value=True),
                patch.object(monitor.getpass, "getpass", return_value=secret),
            ):
                monitor.main(["store", *args])
            try:
                buf = io.StringIO()
                cycles = []

                def advance(seconds):
                    self.assertEqual(seconds, 300)
                    cycles.append(seconds)
                    if len(cycles) == 2:
                        raise KeyboardInterrupt

                def synthetic(client, path, **params):
                    return responses(not cycles)(client, path, **params)

                with (
                    patch.object(monitor.Central, "get", synthetic),
                    patch.object(monitor.Central, "_request", side_effect=AssertionError("network disabled")),
                    patch.object(monitor.time, "sleep", side_effect=advance),
                    redirect_stdout(buf),
                ):
                    monitor.main(["preflight", *args])
                    with self.assertRaises(KeyboardInterrupt):
                        monitor.main(["collect", *args, "--authorized", "--every-minutes", "5"])
                    monitor.main(["verify", *args, "--expectations", str(expected)])
                self.assertEqual(len(monitor.history.files(directory)), 2)
                self.assertNotIn(secret, buf.getvalue())
                for file in directory.glob("*.json"):
                    self.assertNotIn(secret, file.read_text(encoding="utf-8"))
            finally:
                monitor.main(["forget", *args])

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
                    self.assertEqual(monitor.preflight(directory, profile), [])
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
