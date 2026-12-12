"""Private event, protocol and worklist tests. All network traffic stays on loopback."""

import asyncio
import json
import secrets
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urljoin

from test_management_workbench_browser import served, sync_playwright
from test_operations import BASELINE, snapshots
from test_toolbox_visual_audit import audit_browser

from aruba_central import local_ssh as ssh
from aruba_central.central_tool import APIError
from aruba_central.config_app import Workspace
from aruba_central.local_network import validate_form
from aruba_central.log_review import health_tasks
from aruba_central.log_tasks_view import collect_tasks, post_task, render_tasks
from aruba_central.network_events import EVENTS_PATH, capture_events

NOW = datetime(2026, 3, 5, 15, tzinfo=UTC)
EVENT = {
    "serialNumber": "CX1",
    "timeAt": "2026-03-05T13:02:24.124Z",
    "sourceType": "Switch",
    "eventIdentifier": "test-1",
    "eventId": "45",
    "severity": "negative",
    "eventName": "Link down",
    "description": "Interface 1/1/49 secret-string",
}
INVENTORY = [{"inventory": {"siteId": 20, "serial": "CX1"}}]


def profile():
    return {
        "action": "ssh",
        "platform": "cx",
        "addresses": "10.1.1.1",
        "username": "reader",
        "password": secrets.token_hex(18),
        "authorized": "yes",
    }


class LogTests(unittest.TestCase):
    def test_scoped_pagination_deduplication_and_minimization(self):
        client = Mock()
        client.get.side_effect = [
            {
                "events": [EVENT, dict(EVENT, eventIdentifier="test-2", severity="positive")],
                "count": 2,
                "total": 3,
                "next": "abc",
            },
            {"events": [dict(EVENT, eventIdentifier="test-3")], "count": 1, "total": 3},
        ]
        result = capture_events(client, INVENTORY, now=NOW)
        self.assertEqual((result["status"], result["checked"]), ("Observed", 3))
        (task,) = result["tasks"]
        self.assertEqual((task["count"], task["device"], task["port"]), (2, "CX1", "1/1/49"))
        self.assertNotIn("secret-string", json.dumps(result))
        self.assertEqual(client.get.call_args.args, (EVENTS_PATH,))
        params = client.get.call_args.kwargs
        self.assertEqual(params["next"], "abc")
        self.assertEqual(params["context-identifier"], "20")
        self.assertEqual(params["start-at"], "2026-03-04T14:59:59.000Z")

    def test_exclude_untrusted_or_unattributed_records(self):
        client = Mock()
        rows = [
            EVENT,
            EVENT,
            dict(EVENT, eventIdentifier="b", siteId=99),
            dict(EVENT, eventIdentifier="c", sourceType="Wired Client"),
            dict(EVENT, eventIdentifier="d", timeAt="2025-01-01T10:00:00Z"),
            dict(EVENT, eventIdentifier="e", serial="CX2"),
            {},
            None,
        ]
        client.get.return_value = {"events": rows, "total": len(rows), "next": "same"}
        result = capture_events(client, INVENTORY, now=NOW)
        self.assertEqual(result["status"], "Partial")
        self.assertEqual(result["tasks"][0]["count"], 1)
        self.assertEqual(client.get.call_count, 2)
        client.get.reset_mock()
        result = capture_events(client, INVENTORY * 2, now=NOW)
        client.get.assert_not_called()
        self.assertEqual(result["unscoped"], 2)
        client.get.side_effect = APIError("events", 403)
        self.assertEqual(capture_events(client, INVENTORY)["sites"][0]["status"], "HTTP 403")
        client.get.side_effect = APIError("events", 429)
        with self.assertRaises(APIError):
            capture_events(client, INVENTORY)

    def test_scope_and_malformed_pages_are_visible(self):
        client = Mock()
        scoped = [
            dict(INVENTORY[0], identity={"persona": "SWITCH"}),
            {"inventory": {"serial": "WLC1", "siteId": 99}, "identity": {"persona": "GW"}},
        ]
        client.get.return_value = {"events": [EVENT], "count": True, "total": 1}
        result = capture_events(client, scoped, now=NOW, persona="SWITCH")
        self.assertEqual(len(result["sites"]), 1)
        self.assertEqual(result["sites"][0]["site"], "20")
        self.assertEqual(result["status"], "Partial")
        self.assertEqual(result["tasks"], [])
        client.get.return_value = {"events": [], "count": 0, "total": 0}
        self.assertEqual(capture_events(client, scoped, now=NOW)["status"], "Observed")

    def test_health_conflicts_and_request_scope(self):
        raw = {"serial": "wrong", "activeIssues": ["private"]}
        bundle = {"configuration_health": {"active_issues": {"CX1": {"status": "response_received", "raw": raw}}}}
        self.assertEqual(health_tasks(bundle), [])
        raw.pop("serial")
        (task,) = health_tasks(bundle)
        self.assertIn("request scope only", task["references"][0])
        self.assertNotIn("private", json.dumps(task))

    def test_central_workflow_expiry_and_storage(self):
        before, _ = snapshots()
        client = Mock()
        client.get.return_value = {"events": [EVENT], "count": 1, "total": 1}
        before["network_events"] = capture_events(client, INVENTORY, now=NOW)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, BASELINE)
            path.write_text(json.dumps(before))
            workspace = Workspace(d)
            _, _, rows = collect_tasks(workspace, "", BASELINE)
            (task,) = rows
            form = {
                "snapshot": BASELINE,
                "key": task["key"],
                "state": "reviewed",
                "note": "<done>",
                "offset": "0",
                "previous": "",
                "q": "",
            }
            post_task(workspace, form)
            html = render_tasks(Workspace(d), {"snapshot": BASELINE})
            self.assertIn("&lt;done&gt;", html)
            self.assertNotIn("<done>", html)
            before.pop("network_events")
            path.write_text(json.dumps(before))
            with self.assertRaises(ValueError):
                post_task(workspace, form)
            self.assertIn("Refresh from Overview", render_tasks(workspace, {}))

    def test_ssh_profiles_and_non_error_lines(self):
        for bad in (
            {"platform": "custom"},
            {"authorized": "no"},
            {"password": ""},
            {"command": "unsupported"},
            {"username": "bad\nname"},
        ):
            with self.assertRaises(ValueError):
                validate_form({**profile(), **bad})
        row = {"neighbors": []}
        ssh.system(row, "wlc", "ArubaOS (MODEL: Aruba7205), Version 8.11.0.0\nWLC1 uptime is 5 days")
        self.assertEqual(row["model"], "Aruba7205")
        ssh.neighbors(row, "wlc", "GE0/0/1 00:0b:86:6a:25:40 B:R GE0/0/17 105")
        self.assertEqual(row["neighbors"][0]["remote_port"], "GE0/0/17")
        row = {"neighbors": []}
        ssh.neighbors(row, "switch", "1 | 001122-334455 1/1/1 port-desc System")
        self.assertEqual(row["neighbors"][0]["chassis_key"], "4:001122334455")
        for line in (
            "Mar 12 12:00:00 sys <123456> <ERR> DHCP failed",
            "W 03/11/26 12:00:01 00345 DHCP timeout",
            "Event|312|LOG_ERR|DHCP request failed",
        ):
            logs = ssh.logs("test", "example", line + "\n<INFO> 0 errors\nI 03/11/26 12:00:00 DHCP recovered")
            self.assertEqual(logs["tasks"][0]["category"], "dhcp")
            self.assertEqual(len(logs["tasks"]), 1)
        self.assertEqual(ssh.logs("test", "example", "unsupported")["status"], "Unavailable")
        ssh.system(
            row,
            "switch",
            "Software revision : WC.16.11   Base MAC Addr : 000011-223344\n"
            "ROM Version : 1.0   Serial Number  : S55",
        )
        self.assertEqual((row["software"], row["serial"]), ("WC.16.11", "S55"))
        result = ssh.logs("test", "example", "0 errors\nLOG_ERR Authentication failure on port:1/1/5")
        self.assertEqual(result["checked"], 1)
        self.assertEqual((result["tasks"][0]["category"], result["tasks"][0]["port"]), ("auth", "1/1/5"))

    def test_paged_cli_and_partial_disconnect(self):
        from unittest.mock import AsyncMock

        process = Mock()
        process.stdout.read = AsyncMock(
            side_effect=[b"Event|12|LOG_ERR|Fan failure\r\n-- More --", b"\r\ncore# \r\n"]
        )
        body, prompt = asyncio.run(ssh.response(process, "core#"))
        self.assertEqual(prompt, "core#")
        self.assertIn("Fan failure", body)
        process.stdin.write.assert_called_once_with(b" ")
        process.stdout.read = AsyncMock(side_effect=[b"LOG_WARN PoE fault\nLOG_ERR incomplete", b""])
        body, prompt = asyncio.run(ssh.response(process, "core#"))
        self.assertIsNone(prompt)
        review = ssh.logs("10.0.0.1", "example", body, truncated=True)
        self.assertEqual((review["status"], review["checked"]), ("Partial", 1))


@unittest.skipUnless(ssh.available(), "Optional SSH dependency unavailable")
class EncryptedSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_pinned_server_and_changed_key_before_password(self):
        import asyncssh

        key = asyncssh.generate_private_key("ssh-ed25519")
        commands, auth = [], []
        form = profile()

        class Server(asyncssh.SSHServer):
            def password_auth_supported(self):
                return True

            def validate_password(self, username, password):
                auth.append(username)
                return password == form["password"]

        async def shell(process):
            process.stdout.write("core# ")
            for data in (
                "Hostname : Core\nSerial Number : CX1\n",
                "Chassis-ID : 02:00:00:00:00:01\n",
                "Port : 1/1/49\nNeighbor Chassis-Name : Edge\nNeighbor Chassis-ID : 02:00:00:00:00:02\nNeighbor Port-ID : 1/1/1\n",
                "2026-03-05T13:02:24Z Event|100|LOG_ERR|Port 1/1/49 link down private-log\n",
            ):
                commands.append((await process.stdin.readline()).strip())
                process.stdout.write(data + "core# ")
            await process.stdin.read()

        connect = asyncssh.connect
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "known_hosts")
            async with asyncssh.listen(
                "127.0.0.1",
                0,
                server_factory=Server,
                server_host_keys=[key],
                process_factory=shell,
                line_editor=False,
            ) as server:

                def loopback(address, port, **kwargs):
                    self.assertEqual((address, port), (form["addresses"], 22))
                    return connect("127.0.0.1", server.get_port(), **kwargs)

                with (
                    patch.object(ssh, "known_hosts", return_value=path),
                    patch.object(asyncssh, "connect", loopback),
                ):
                    for host_key in (key, asyncssh.generate_private_key("ssh-ed25519")):
                        path.write_text(
                            f"[127.0.0.1]:{server.get_port()} " + host_key.export_public_key().decode()
                        )
                        result = await ssh.read_device(form["addresses"], form)
                        if host_key is key:
                            self.assertEqual(commands, list(ssh.COMMANDS["cx"]))
                            self.assertEqual(result["name"], "Core")
                            self.assertEqual(result["lldp"], "Observed")
                            self.assertEqual(result["logs"]["tasks"][0]["port"], "1/1/49")
                            self.assertNotIn("private-log", json.dumps(result))
                            self.assertNotIn(form["password"], json.dumps(result))
                        else:
                            self.assertIn("changed SSH host key", result["error"])
                    self.assertEqual(auth, ["reader"])


@unittest.skipUnless(sync_playwright, "Browser unavailable")
class WorkflowTests(unittest.TestCase):
    def test_private_local_edits_and_reopen(self):
        form = profile()

        async def fake(address, credentials):
            return {
                "ip": address,
                "name": "Core",
                "neighbors": [],
                "lldp": "Unavailable",
                "logs": ssh.logs(address, "show events -r", "LOG_CRIT Fan failure"),
            }

        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(ssh, "available", return_value=True),
            patch.object(ssh, "read_device", fake),
            served(Workspace(d)) as root,
            sync_playwright() as pw,
        ):
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(viewport={"width": 390, "height": 844})
                tab.set_default_timeout(10000)
                tab.goto(root + "local-network")
                tab.get_by_role("link", name="SSH", exact=True).click()
                for key in ("addresses", "username", "password"):
                    tab.locator(f'[name="{key}"]').fill(form[key])
                tab.get_by_role("checkbox", name="I have permission").check()
                tab.get_by_role("button", name="Collect inventory and LLDP").click()
                tab.get_by_role("link", name="Review log tasks (1)").click()
                self.assertIn("Check hardware health", tab.content())
                self.assertNotIn(form["password"], tab.content())
                tab.set_viewport_size({"width": 320, "height": 844})
                tab.get_by_text("1 record", exact=True).click()
                evidence = tab.locator("#tasks tbody td").nth(2)
                steps = tab.locator("#tasks tbody td").nth(1)
                self.assertGreaterEqual(evidence.bounding_box()["y"], steps.bounding_box()["y"] + steps.bounding_box()["height"] - 1)
                tab.set_viewport_size({"width": 390, "height": 844})
                for status in ("reviewed", "open"):
                    tab.get_by_text("Edit task", exact=True).click()
                    tab.locator(".log-edit select").select_option(status)
                    tab.get_by_label("Work note").fill("Recheck fan")
                    with tab.expect_navigation():
                        tab.get_by_role("button", name="Save task").click()
                    self.assertIn("Recheck fan", tab.content())
                    self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), 390)
                export = tab.get_by_role("link", name="Download all tasks as JSON").get_attribute("href")

                with tab.expect_download() as downloaded:
                    tab.get_by_role("link", name="Download all tasks as JSON").click()
                self.assertEqual(downloaded.value.suggested_filename, "private-log-tasks.json")
                data = json.loads(Path(downloaded.value.path()).read_bytes())
                self.assertEqual(data, tab.request.get(urljoin(root, export)).json())
                self.assertEqual(data["tasks"][0]["state"], "open")
                self.assertEqual(data["tasks"][0]["note"], "Recheck fan")
                self.assertNotIn(form["password"], json.dumps(data))
                href = tab.url
                tab.get_by_role("link", name="View network map").click()
                tab.get_by_role("button", name="Clear results").click()
                tab.get_by_label("Management IPs").wait_for()
                self.assertEqual(tab.request.get(href).status, 400)
                self.assertEqual(list(Path(d).iterdir()), [])
            finally:
                browser.close()
