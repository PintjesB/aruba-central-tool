"""Offline-only SSH collector and local controller workflow regression checks."""

import asyncio
import json
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from test_management_workbench_browser import served, sync_playwright
from test_toolbox_visual_audit import audit_browser

from aruba_central import local_ssh as ssh
from aruba_central.config_app import Workspace
from aruba_central.local_network import collect
from aruba_central.local_network_view import post_network, render_network

VERSION = "ArubaOS (MODEL: Aruba7205), Version 8.11.0.0\nWLC1 uptime is 5 days"
FORM = {"action": "ssh", "addresses": "10.0.0.1", "platform": "wlc",
        "username": "sample-reader", "password": "sample-password", "authorized": "yes"}


def capture(*answers):
    """Provide canned prompt/command replies, without any real SSH transport."""
    process = Mock()
    process.stdin = Mock()
    connection = Mock(create_process=AsyncMock(return_value=process))

    @asynccontextmanager
    async def connected(*args, **kwargs):
        yield connection

    fake = Mock(connect=connected, HostKeyNotVerifiable=KeyError, PermissionDenied=PermissionError, Error=OSError)
    with (patch.dict(sys.modules, {"asyncssh": fake}),
          patch.object(ssh, "known_hosts", return_value=Mock(is_file=lambda: True)),
          patch.object(ssh, "response", AsyncMock(side_effect=[("", "(WLC) #"), *answers]))):
        data = asyncio.run(ssh.read_device(FORM["addresses"], FORM))
    sent = [call.args[0].decode().strip() for call in process.stdin.write.call_args_list]
    return data, sent


def partial_fixture():
    return capture((VERSION, "#"), ("% Access denied: private-device-text", "#"),
                   ("% Unknown command: private-device-text", "#"), ("LOG_ERR DHCP failure private-log", "#"))


class ControllerEvidenceTests(unittest.TestCase):
    def test_denied_unsupported_and_sampled_are_independent(self):
        item, sent = partial_fixture()
        self.assertEqual(sent, list(ssh.COMMANDS["wlc"]))
        self.assertEqual([x["command"] for x in item["checks"]], sent)
        self.assertEqual([x["state"] for x in item["checks"]], ["Read", "Denied", "Unsupported", "Read"])
        self.assertEqual(item["model"], "Aruba7205")
        self.assertEqual(item["lldp"], "Unavailable")
        self.assertEqual(item["logs"]["checked"], 1)
        for private in ("private-device-text", "private-log", FORM["password"], FORM["username"]):
            self.assertNotIn(private, json.dumps(item))

    def test_incomplete_reply_stops_and_records_remaining_command_as_not_run(self):
        item, sent = capture((VERSION, "#"), ("Serial Number: TEST-A", "#"),
                             ("GE0/0/1 00:0b:86:6a:25:40 B:R GE0/0/17 105", None))
        self.assertEqual(sent, list(ssh.COMMANDS["wlc"][:3]))
        self.assertEqual([x["state"] for x in item["checks"]], ["Read", "Read", "Partial", "Not run"])
        self.assertEqual(item["lldp"], "Incomplete")
        self.assertIn("interrupted", item["warning"].lower())
        self.assertEqual(item["logs"]["checked"], 0)

    def test_timeout_marks_only_attempted_reads(self):
        item, sent = capture((VERSION, "#"), TimeoutError())
        self.assertEqual(sent, list(ssh.COMMANDS["wlc"][:2]))
        self.assertEqual([x["state"] for x in item["checks"]], ["Read", "Partial", "Not run", "Not run"])
        self.assertIn("interrupted", item["warning"].lower())

    def test_empty_vs_incomprehensible_vs_confirmed_zero(self):
        item, _ = capture((VERSION, "#"), ("show inventory\r\n", "#"), ("Total neighbors: 0", "#"),
                          ("show log system 100\nrejected firmware format", "#"))
        self.assertEqual([x["state"] for x in item["checks"]],
                         ["Read", "No output", "No rows returned", "Not recognized"])
        self.assertEqual(item["logs"]["status"], "Unavailable")
        self.assertNotIn("rejected firmware format", json.dumps(item))

    def test_denial_clues_are_not_inferred_from_log_text(self):
        item, _ = capture((VERSION, "#"), ("Serial Number: TEST-A", "#"),
                          ("Total neighbors: 0", "#"), ("Mar 12 12:00:00 sys <123456> <ERR> access denied", "#"))
        self.assertEqual(item["checks"][-1]["state"], "Read")
        self.assertEqual(item["logs"]["checked"], 1)

    def test_controller_inventory_cannot_be_confirmed_by_version_or_prompt_echo(self):
        for reply, state in ((VERSION, "Not recognized"), ("(WLC) #show inventory", "No output"),
                             ("Hostname: WLC", "Not recognized"), ("Serial Number: TEST-A", "Read")):
            with self.subTest(reply=reply):
                item, _ = capture((VERSION, "#"), (reply, "#"), ("Total neighbors: 0", "#"),
                                  ("LOG_INFO Happy", "#"))
                self.assertEqual(item["checks"][1]["state"], state)

    def test_device_failure_stays_in_the_denominator_without_assuming_commands_ran(self):
        complete, _ = capture((VERSION, "#"), ("Serial Number: TEST-A", "#"),
                              ("Total neighbors: 0", "#"), ("LOG_INFO Happy", "#"))
        with patch.object(ssh, "read_device", side_effect=[complete, RuntimeError("private-device-text")]):
            rows = asyncio.run(collect(["10.0.0.1", "10.0.0.2"], FORM, lambda: None))
        with tempfile.TemporaryDirectory() as d:
            w = Workspace(d)
            w.local_network.report = dict(id="test", method="SSH", platform="wlc", finished="test-time",
                                          devices=rows, observations=[])
            html = render_network(w, {})
        self.assertIn("1/2 devices with gaps", html)
        self.assertNotIn("private-device-text", html)
        self.assertEqual(rows[1]["role"], "Controller")
        self.assertEqual([x["state"] for x in rows[1]["checks"]], ["Unknown"] * 4)

    def test_ambiguous_lldp_payloads_do_not_prove_a_zero_count(self):
        for reply in ("GE0/0/1 malformed-row\nTotal neighbors: 0", "Message: No neighbors observed last time",
                      "Total entries: 0 (unverified)", "Total neighbors: 0\nTotal neighbors: 2",
                      "No LLDP neighbors found.\nTotal entries: 1"):
            with self.subTest(reply=reply):
                item, _ = capture((VERSION, "#"), ("Serial Number: TEST-A", "#"),
                                  (reply, "#"), ("LOG_INFO Happy", "#"))
                self.assertEqual(item["lldp"], "Incomplete")
                self.assertNotEqual(item["checks"][2]["state"], "No rows returned")

    def test_controller_count_must_agree_with_parsed_neighbors(self):
        peer = "GE0/0/1 00:0b:86:6a:25:40 B:R GE0/0/17 105"
        for count, state in ((0, "Partial"), (1, "Read"), (2, "Partial")):
            with self.subTest(count=count):
                item, _ = capture((VERSION, "#"), ("Serial Number: TEST-A", "#"),
                                  (f"{peer}\nTotal neighbors: {count}", "#"), ("LOG_INFO Happy", "#"))
                self.assertEqual(item["checks"][2]["state"], state)
                self.assertEqual(len(item["neighbors"]), 1)

    def test_credential_free_failed_refresh_does_not_confuse_previous_report_with_new_run(self):
        with tempfile.TemporaryDirectory() as d:
            w = Workspace(d)
            w.local_network.report = dict(id="old", method="SSH", platform="wlc", finished="previous-time",
                                          devices=[partial_fixture()[0]], observations=[])
            w.local_network.error = "Collection stopped."
            html = render_network(w, {})
            self.assertIn("Showing the previous collection", html)
            self.assertIn("previous-time", html)
            self.assertNotIn(FORM["password"], html)

    def test_controller_choice_survives_validation_without_replaying_secrets(self):
        with tempfile.TemporaryDirectory() as d, patch.object(ssh, "available", return_value=True):
            workspace = Workspace(d)
            html = post_network(workspace, {**FORM, "addresses": "invalid-target"})
            self.assertIn('value="wlc" selected', html)
            self.assertIn('role="alert"', html)
            for private in (FORM["username"], FORM["password"]):
                self.assertNotIn(private, html)
            self.assertFalse(workspace.local_network.running)
            self.assertIsNone(workspace.local_network.report)

    def test_no_dependency_needed_for_demo_or_scope_preview(self):
        with tempfile.TemporaryDirectory() as d, patch.object(ssh, "available", return_value=False), \
                patch.object(ssh, "read_device") as read:
            workspace = Workspace(d)
            start = render_network(workspace, {"method": "ssh", "platform": "wlc"})
            self.assertIn("show version", start)
            self.assertIn("requirements-local.txt", start)
            self.assertNotIn('name="password"', start)
            sample = render_network(workspace, {"example": "1"})
            self.assertIn('id="ssh-evidence"', sample)
            self.assertIn("No devices contacted", sample)
            read.assert_not_called()


@unittest.skipUnless(sync_playwright, "Browser dependency unavailable")
class ControllerEvidenceBrowserTests(unittest.TestCase):
    def test_from_start_to_review_retry_and_clear(self):
        fixture, _ = partial_fixture()

        async def fake(address, credentials):
            self.assertEqual(credentials["platform"], "wlc")
            return dict(fixture, name="<script>untrusted</script>")

        with (tempfile.TemporaryDirectory() as d, patch.object(ssh, "available", return_value=True),
              patch.object(ssh, "read_device", side_effect=fake) as read,
              served(Workspace(d)) as root, sync_playwright() as pw):
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(viewport={"width": 390, "height": 844})
                tab.set_default_timeout(7000)
                tab.goto(root + "local-network")
                tab.get_by_role("link", name="Audit a controller").click()
                self.assertEqual(tab.get_by_label("Platform").input_value(), "wlc")
                self.assertIn("show log system 100", tab.locator("main").text_content())
                read.assert_not_called()
                for key in ("addresses", "username", "password"):
                    tab.locator(f'[name="{key}"]').fill(FORM[key])
                tab.get_by_role("checkbox", name="I have permission").check()
                tab.get_by_role("button", name="Collect inventory and LLDP").click()
                tab.locator("#ssh-evidence").wait_for()
                panel = tab.locator("#ssh-evidence")
                self.assertIn("Denied", panel.inner_text())
                self.assertIn("Unsupported", panel.inner_text())
                self.assertIn("show inventory", panel.inner_text())
                self.assertNotIn("private-device-text", tab.content())
                self.assertNotIn("<script>untrusted", tab.content())
                self.assertNotIn(FORM["password"], tab.content())
                self.assertNotIn(FORM["username"], tab.content())
                summary = panel.locator("summary").first
                summary.focus()
                summary.press("Enter")
                self.assertFalse(panel.locator("details").first.evaluate("n => n.open"))
                summary.press("Space")
                self.assertTrue(panel.locator("details").first.evaluate("n => n.open"))
                tab.get_by_text("Start another collection", exact=True).click()
                self.assertEqual(tab.get_by_label("Platform").input_value(), "wlc")
                self.assertEqual(tab.locator('[name="password"]').input_value(), "")
                self.assertFalse(tab.get_by_role("checkbox", name="I have permission").is_checked())
                for w in (320, 390, 768, 1440):
                    for mode in ("light", "dark"):
                        tab.set_viewport_size({"width": w, "height": 844})
                        tab.evaluate("m => document.documentElement.dataset.theme = m", mode)
                        self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), w + 1)
                tab.get_by_role("button", name="Clear results").click()
                self.assertEqual(tab.locator("#ssh-evidence").count(), 0)
                read.assert_awaited_once()
                self.assertEqual(list(Path(d).iterdir()), [])
            finally:
                browser.close()
