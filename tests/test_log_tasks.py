"""Private event, protocol and worklist tests. All network traffic stays on loopback."""

import asyncio
import json
import os
import secrets
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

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
    def test_retired_log_identities_are_bounded_and_stay_in_one_workspace(self):
        from threading import Thread
        from aruba_central.local_network import ExpiredLocalCollection, LocalNetwork, MAX_RETIRED_LOCAL_IDS

        network, other = LocalNetwork(), LocalNetwork()
        identities, threads = [], []

        def track_thread(*args, **kwargs):
            worker = Thread(*args, **kwargs)
            threads.append(worker)
            return worker

        # Only the local in-memory collector's successful publication path runs.
        with patch("aruba_central.local_network.collect", return_value=[]), patch(
            "aruba_central.local_network.Thread", side_effect=track_thread
        ):
            for i in range(MAX_RETIRED_LOCAL_IDS + 2):
                network.start(profile())
                threads[-1].join(timeout=3)
                self.assertFalse(threads[-1].is_alive())
                current = network.state()["report"]["id"]
                identities.append(current)
                self.assertEqual(network.log_state(current)[0]["id"], current)
                if i:
                    with self.assertRaises(ExpiredLocalCollection):
                        network.log_state(identities[-2])
            with patch("aruba_central.local_network.collect", side_effect=RuntimeError("fixture failure")):
                network.start(profile())
                threads[-1].join(timeout=3)
                self.assertFalse(threads[-1].is_alive())
                self.assertEqual(network.log_state(current)[0]["id"], current)

        for owner, capture in ((network, identities[0]), (other, identities[-2])):
            with self.assertRaises(ValueError) as unknown:
                owner.log_state(capture)
            self.assertNotIsInstance(unknown.exception, ExpiredLocalCollection)
        network.clear(current)
        with self.assertRaises(ExpiredLocalCollection):
            network.log_state(current)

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
            with self.assertRaisesRegex(ValueError, "Invalid log task update"):
                post_task(workspace, {**form, "return_snapshot": "elsewhere"})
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
                self.assertEqual(tab.request.get(href).status, 410)
                self.assertEqual(list(Path(d).iterdir()), [])
            finally:
                browser.close()

    def test_local_log_navigation_keeps_central_return_separate_from_evidence(self):
        from aruba_central.local_network_view import example
        from test_toolbox_visual_audit import synthetic_bundle

        older, newer = "config-audit-pinned-old.json", "config-audit-latest-new.json"
        identity = "c" * 32
        device = {**example()["devices"][0], "name": "Synthetic local device", "neighbors": []}
        device["logs"] = ssh.logs(
            device["ip"], "show events -r", "\n".join(f"LOG_CRIT <{10000 + i}> Fan failure" for i in range(51))
        )
        local_report = {
            "id": identity, "finished": "2026-01-02T00:00:00+00:00", "method": "SNMPv3",
            "devices": [device], "observations": [],
        }
        with tempfile.TemporaryDirectory() as d:
            raw = {}
            for name, mtime in ((older, 100), (newer, 200)):
                raw[name] = json.dumps({**synthetic_bundle(), "tenant_name": name}).encode()
                path = Path(d, name)
                path.write_bytes(raw[name])
                os.utime(path, (mtime, mtime))
            workspace = Workspace(d)
            with workspace.local_network.lock:
                workspace.local_network.report = local_report
            baseline = workspace.local_network.state()
            with served(workspace) as root, sync_playwright() as pw:
                browser = audit_browser(pw)
                context = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True)
                tab, sibling = context.new_page(), context.new_page()
                tab.set_default_timeout(5000)
                sibling.set_default_timeout(5000)
                blocked = []

                def local_only(route):
                    request = route.request
                    target = urlsplit(request.url)
                    if target.netloc == urlsplit(root).netloc and (
                        request.method == "GET" or request.method == "POST" and target.path.endswith("/log-tasks")
                    ):
                        route.continue_()
                    else:
                        blocked.append(request.method)
                        route.abort()

                def params(url):
                    return parse_qs(urlsplit(url).query)

                def open_logs(page, selected):
                    url = root + "local-network?" + urlencode({"snapshot": selected})
                    self.assertEqual(page.goto(url).status, 200)
                    link = page.get_by_role("link", name="Review log tasks (51)")
                    self.assertEqual(params(link.get_attribute("href")),
                                     {"local": [identity], "return_snapshot": [selected]})
                    link.click()

                tab.context.route("**/*", local_only)
                try:
                    open_logs(tab, older)
                    open_logs(sibling, newer)
                    self.assertIn("Check hardware health", tab.locator("#tasks").inner_text())
                    tab.get_by_label("Search tasks").fill("Synthetic local device")
                    tab.get_by_role("button", name="Filter", exact=True).click()
                    self.assertEqual(params(tab.url)["return_snapshot"], [older])
                    self.assertEqual(params(tab.url)["local"], [identity])
                    self.assertNotIn("snapshot", params(tab.url))
                    tab.get_by_role("link", name="Next 50").click()
                    self.assertEqual(params(tab.url)["offset"], ["50"])
                    self.assertEqual(params(tab.url)["return_snapshot"], [older])
                    device_url = tab.get_by_role("link", name=device["ip"], exact=True).get_attribute("href")
                    self.assertEqual(params(device_url), {"capture": [identity], "snapshot": [older], "focus": ["0"]})
                    self.assertEqual(urlsplit(device_url).fragment, "network-map")
                    tab.get_by_text("Edit task", exact=True).click()
                    tab.get_by_label("Work note").fill("Synthetic local-only note")
                    with tab.expect_navigation() as response:
                        tab.get_by_role("button", name="Save task").click()
                    self.assertEqual(response.value.status, 200)
                    self.assertEqual(params(tab.url)["return_snapshot"], [older])
                    self.assertEqual(params(tab.url)["local"], [identity])
                    self.assertEqual(params(tab.url)["offset"], ["50"])
                    tab.get_by_role("link", name="Previous 50").click()
                    self.assertEqual(params(tab.url)["return_snapshot"], [older])
                    export = tab.get_by_role("link", name="Download all tasks as JSON")
                    self.assertEqual(params(export.get_attribute("href")), {"local": [identity], "download": ["1"]})
                    with tab.expect_download() as downloaded:
                        export.click()
                    payload = json.loads(Path(downloaded.value.path()).read_bytes())
                    self.assertEqual(payload["source"], {"local": identity})
                    self.assertEqual(len(payload["tasks"]), 51)
                    self.assertEqual(payload["tasks"][-1]["note"], "Synthetic local-only note")
                    back = tab.get_by_role("link", name="View network map")
                    self.assertEqual(params(back.get_attribute("href")), {"capture": [identity], "snapshot": [older]})
                    back.click()
                    self.assertIn("Synthetic local device", tab.locator("#network-map").inner_text())
                    open_logs(tab, older)
                    for page, selected in ((sibling, newer), (tab, older)):
                        page.get_by_role("link", name="Central snapshot", exact=True).click()
                        self.assertEqual(page.locator(".snapshot-picker select").input_value(), selected)
                        self.assertNotIn("Synthetic local-only note", page.content())
                    local_state = workspace.local_network.state()
                    self.assertEqual(local_state.pop("notes"),
                                     {payload["tasks"][-1]["key"]: {"state": "open", "note": "Synthetic local-only note"}})
                    self.assertEqual(local_state, {k: v for k, v in baseline.items() if k != "notes"})
                    self.assertFalse(blocked)
                finally:
                    browser.close()
            self.assertEqual({path.name: path.read_bytes() for path in Path(d).iterdir()}, raw)

    def test_expired_local_log_bookmark_offers_only_explicit_same_workspace_recovery(self):
        from aruba_central.local_network_view import example
        from test_toolbox_visual_audit import synthetic_bundle

        selected = "config-audit-pinned-for-log-bookmark.json"

        def report(identity, label):
            device = {**example()["devices"][0], "name": label, "neighbors": []}
            device["logs"] = ssh.logs(device["ip"], "show events -r", "LOG_CRIT Fan failure")
            return {"id": identity, "finished": "2026-01-02T00:00:00+00:00", "method": "SSH",
                    "devices": [device], "observations": []}

        first = report("1" * 32, "First synthetic local logs")
        second = report("2" * 32, "Replacement synthetic local logs")
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as other_d:
            raw = json.dumps(synthetic_bundle()).encode()
            Path(d, selected).write_bytes(raw)
            workspace, other = Workspace(d), Workspace(other_d)
            with workspace.local_network.lock:
                workspace.local_network.report = first
            with other.local_network.lock:
                other.local_network.report = {**second, "id": "3" * 32}
            with served(workspace) as root, served(other) as other_root, sync_playwright() as pw:
                browser = audit_browser(pw)
                context = browser.new_context(viewport={"width": 390, "height": 844})
                tab = context.new_page()
                tab.set_default_timeout(5000)

                def local_only(route):
                    request = route.request
                    if request.method == "GET" and urlsplit(request.url).netloc in {
                        urlsplit(root).netloc, urlsplit(other_root).netloc,
                    }:
                        route.continue_()
                    else:
                        route.abort()

                context.route("**/*", local_only)
                try:
                    tab.goto(root + "local-network?" + urlencode({"snapshot": selected}))
                    tab.get_by_role("link", name="Review log tasks (1)").click()
                    bookmark = tab.url
                    self.assertIn("First synthetic local logs", tab.locator("#tasks").inner_text())
                    export = urljoin(root, tab.get_by_role("link", name="Download all tasks as JSON").get_attribute("href"))
                    edit = tab.locator(".log-edit").evaluate("form => Object.fromEntries(new FormData(form))")
                    workspace.local_network.clear(first["id"])
                    fresh = context.new_page()
                    self.assertEqual(fresh.goto(bookmark).status, 410)
                    self.assertIn("no longer available", fresh.get_by_role("alert").inner_text())
                    self.assertEqual(fresh.locator("#tasks").count(), 0)
                    self.assertNotIn(first["id"], fresh.content())
                    self.assertNotIn("First synthetic local logs", fresh.content())
                    local_link = fresh.get_by_role("link", name="Open Local network", exact=True)
                    central_link = fresh.get_by_role("link", name="Return to Central snapshot", exact=True)
                    self.assertEqual(parse_qs(urlsplit(local_link.get_attribute("href")).query), {"snapshot": [selected]})
                    self.assertEqual(parse_qs(urlsplit(central_link.get_attribute("href")).query), {"snapshot": [selected]})
                    self.assertIsNone(workspace.local_network.state()["report"])
                    with workspace.local_network.lock:
                        workspace.local_network.report = second
                    self.assertEqual(fresh.reload().status, 410)
                    self.assertNotIn(second["id"], fresh.content())
                    self.assertNotIn("Replacement synthetic local logs", fresh.content())
                    self.assertEqual(fresh.get_by_role("link", name="Download all tasks as JSON").count(), 0)
                    self.assertEqual(fresh.get_by_role("button", name="Save task").count(), 0)
                    unverified = "config-audit-does-not-exist.json"
                    with workspace.local_network.lock:
                        workspace.local_network.running = True
                    try:
                        self.assertEqual(fresh.goto(root + "log-tasks?" + urlencode({
                            "local": first["id"], "return_snapshot": unverified,
                        })).status, 410)
                        self.assertNotIn(unverified, fresh.content())
                        self.assertNotIn(second["id"], fresh.content())
                        self.assertEqual(parse_qs(urlsplit(local_link.get_attribute("href")).query), {})
                        self.assertEqual(central_link.count(), 0)
                        self.assertTrue(workspace.local_network.state()["running"])
                    finally:
                        with workspace.local_network.lock:
                            workspace.local_network.running = False
                    self.assertEqual(fresh.goto(bookmark).status, 410)
                    central_link.click()
                    self.assertEqual(fresh.locator(".snapshot-picker select").input_value(), selected)
                    fresh.goto(bookmark)
                    local_link.click()
                    self.assertIn("Replacement synthetic local logs", fresh.locator("#network-map").inner_text())
                    self.assertEqual(fresh.request.get(export).status, 400)
                    edit["note"] = "Must not be saved"
                    parts = urlsplit(root)
                    origin = f"{parts.scheme}://{parts.netloc}"
                    self.assertEqual(fresh.request.post(root + "log-tasks", form=edit, headers={"Origin": origin}).status, 400)
                    self.assertEqual(fresh.request.post(root + "log-tasks", form={**edit, "csrf": "wrong"},
                                                        headers={"Origin": origin}).status, 403)
                    for target, identity in ((root, "unknown"), (root, "4" * 32), (other_root, first["id"])):
                        self.assertEqual(fresh.goto(target + "log-tasks?" + urlencode({"local": identity})).status, 400)
                        self.assertEqual(fresh.get_by_role("link", name="Open Local network", exact=True).count(), 0)
                    self.assertEqual(workspace.local_network.state()["report"], second)
                    self.assertEqual(workspace.local_network.state()["notes"], {})
                    self.assertFalse(workspace.local_network.state()["running"])
                finally:
                    browser.close()
            self.assertEqual({path.name: path.read_bytes() for path in Path(d).iterdir()}, {selected: raw})
            self.assertEqual(list(Path(other_d).iterdir()), [])
