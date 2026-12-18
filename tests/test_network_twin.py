"""Private synthetic end-to-end twin tests. No external tenant, messages or device calls."""

import asyncio
import io
import json
import tempfile
import unittest
import zipfile
from copy import deepcopy
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from xml.etree import ElementTree

from test_management_workbench_browser import served, sync_playwright
from test_operations import BASELINE, LATER, snapshots
from test_toolbox_visual_audit import audit_browser

from aruba_central import network_monitor as monitor
from aruba_central import network_telemetry as nt
from aruba_central import network_twin as twin
from aruba_central import twin_history as history
from aruba_central import twin_reports as reports
from aruba_central.config_app import Workspace
from aruba_central.local_network_view import example
from aruba_central.twin_analysis import rollback, sample_model, trace, wireless
from aruba_central.twin_maps import export_map, layout
from aruba_central.twin_view import TABS, post, resolve, screen


class GraphTests(unittest.TestCase):
    def test_network_identity_and_membership(self):
        before, _ = snapshots()
        local = example()
        first, second, third = local["devices"]
        first["serial"] = "S3"
        second["serial"] = "S4"
        third["serial"] = "WLC"
        before["operational_vlans"] = {
            "ACCESS_SWITCH": {
                "3": {
                    "status": "response_received",
                    "payload": {
                        "total": 1,
                        "items": [{"id": 120, "taggedPorts": ["1/1/49"], "untaggedPorts": []}],
                    },
                }
            }
        }
        model = twin.build(before, local)
        self.assertIn("Central +", model["nodes"]["S3"]["source"])
        self.assertEqual(twin.vlan_state(model["nodes"]["S3"], "120", "1/1/49"), "member")
        self.assertEqual(twin.vlan_state(model["nodes"]["S3"], "99", "1/1/49"), "missing")
        self.assertEqual(twin.path(model, "S3", "S4", "120"), [])
        self.assertEqual(twin.path(model, "S3", "S4"), ["S3", "S4"])
        self.assertEqual(len(model["links"]), 2)
        second["serial"] = "S3"
        model = twin.build(before, local)
        self.assertEqual(model["nodes"]["S3"]["source"], "Central")
        self.assertFalse(any("S3" in (l["a"], l["b"]) for l in model["links"]))

    def test_outage_and_parallel_paths(self):
        model = sample_model()
        self.assertEqual(twin.path(model, "DEMO2", "DEMO4", "120"), ["DEMO2", "DEMO1", "DEMO4"])
        self.assertEqual(twin.impact(model, "DEMO2", "DEMO1"), ["DEMO3", "DEMO4"])
        self.assertIn("single point", twin.resilience(model)[0][1])
        edge = model["links"][0]
        model["links"].append(dict(edge, pa="2", pb="5"))
        self.assertTrue(any(r[1] == "Parallel links" for r in twin.resilience(model)))
        model["links"].append(dict(edge, a="DEMO2", b="DEMO4"))
        self.assertEqual(twin.impact(model, "DEMO2", "DEMO1"), ["DEMO3"])
        self.assertEqual(wireless(model)[0][0][2], "1/1/16")

    def test_five_minute_incidents_and_recovery(self):
        model = sample_model()
        self.assertEqual(len(twin.incidents(model)[0]["related"]), 1)
        later = deepcopy(model)
        later["local_at"] = later["captured"] = "2026-03-06T15:00:00Z"
        later["nodes"]["DEMO1"]["events"] = []
        later["nodes"]["DEMO1"]["logs"] = {"SSH": "Unavailable"}
        self.assertEqual(twin.compare(model, later)[0][0][2], "Unverified")
        later["nodes"]["DEMO1"]["logs"] = {"SSH": "Sampled"}
        self.assertEqual(twin.compare(model, later)[0][0][2], "Absent in later sample")
        later["nodes"]["DEMO2"]["events"][0]["references"] = ["Line 1 · ERR · 2026-03-06T13:02:52Z"]
        self.assertFalse(twin.incidents(later)[0]["related"])
        with self.assertRaises(ValueError):
            twin.compare(later, model)

    def test_recovery_requires_same_instrument_and_new_measurement(self):
        def read(stamp, method, metrics):
            return twin.build(
                report={
                    "method": method,
                    "finished": stamp,
                    "devices": [{"ip": "10.0.0.1", "serial": "S1", "metrics": metrics, "neighbors": []}],
                }
            )

        old = read("2026-03-06T15:00:00Z", "SSH", {"cpu_pct": 95})
        for method, metrics, outcome in [
            ("SSH", {}, "Unverified"),
            ("SNMPv3", {"cpu_pct": 40}, "Unverified"),
            ("SSH", {"cpu_pct": 85}, "Still observed"),
            ("SSH", {"cpu_pct": 40}, "Within threshold in later sample"),
        ]:
            new = read("2026-03-07T15:00:00Z", method, metrics)
            self.assertEqual(twin.compare(old, new)[0], [("S1", "cpu_pct", outcome)])

    def test_counter_boundaries(self):
        a = {"name": "1/1/1", "discontinuity": 1, "speed_mbps": 1000, "in_octets": 10, "out_octets": 15}
        b = dict(a, in_octets=62500010)
        self.assertEqual(nt.utilization(a, b, 1), 50)
        for override in ({"name": "1/1/2"}, {"speed_mbps": 1}, {"discontinuity": 4}, {"in_octets": 1}):
            self.assertIsNone(nt.utilization(a, {**b, **override}, 1))
        m = sample_model()
        n = m["nodes"]["DEMO1"]
        n["uptime"] = 100
        n["interfaces"][0]["discontinuity"] = 1
        new = deepcopy(m)
        new["local_at"] = new["captured"] = "2026-03-08T10:00:00Z"
        new["nodes"]["DEMO1"]["uptime"] = 110
        new["nodes"]["DEMO1"]["interfaces"][0]["crc"] += 4
        self.assertEqual(twin.compare(m, new)[1][0][-1], 4)
        new["nodes"]["DEMO1"]["uptime"] = 2
        self.assertEqual(twin.compare(m, new)[1][0][-1], "Reset or unknown")

    def test_central_telemetry_exact_inventory_and_radio_coverage(self):
        from aruba_central.api_coverage import TELEMETRY_PATHS
        from aruba_central.central_telemetry import capture

        items = [
            {"inventory": {"serial": s}, "identity": {"persona": p}}
            for s, p in (("SW", "ACCESS_SWITCH"), ("AP", "CAMPUS_AP"), ("GW", "MOBILITY_GW"))
        ]
        data = {
            TELEMETRY_PATHS["switches"]: [
                {
                    "serialNumber": "SW",
                    "switchTrends": {
                        "serialNumber": "SW",
                        "systemTemperature": 42,
                        "cpuUtilization": 13,
                        "poeAvailable": 720,
                        "poeConsumption": 200,
                    },
                },
                {"serialNumber": "OTHER", "cpuUtilization": 99},
            ],
            TELEMETRY_PATHS["aps"]: [{"serialNumber": "AP", "memoryUtilization": 82, "private": "removed"}],
            TELEMETRY_PATHS["gateways"]: [{"serialNumber": "GW", "cpuUtilization": 0}],
            TELEMETRY_PATHS["radios"].replace(":serial", "AP"): [
                {"radioNumber": 0, "channelUtilization": "90", "channel": "36", "noiseFloor": "-95"},
                {"radioNumber": 1, "serialNumber": "OTHER", "channelUtilization": "99"},
            ],
        }
        client = Mock()

        def get(path, **params):
            return {"items": data[path], "count": len(data[path]), "total": len(data[path])}

        client.get.side_effect = get
        report = capture(client, items)
        self.assertNotIn("removed", json.dumps(report))
        self.assertNotIn("OTHER", json.dumps(report))
        model = twin.build({"inventory": items, "results": {}, "device_telemetry": report})
        self.assertEqual(model["nodes"]["SW"]["values"]["poe_free_w"], 520)
        self.assertEqual(model["nodes"]["GW"]["metrics"]["cpu_pct"], 0)
        self.assertEqual(model["nodes"]["AP"]["metrics"]["channel_pct"], 90)
        self.assertEqual(model["nodes"]["AP"]["radio_status"], "Partial")
        self.assertNotIn("AP", capture(client, items + [items[1]])["devices"])

    def test_topology_scope_ambiguous_ports_and_reciprocal_lldp(self):
        from aruba_central.api_coverage import TELEMETRY_PATHS
        from aruba_central.central_telemetry import capture

        path = TELEMETRY_PATHS["topology"].replace(":site-id", "12")
        devices = [
            {"inventory": {"serial": s, "siteId": 12}, "identity": {"persona": "ACCESS_SWITCH"}}
            for s in ("S3", "S4")
        ]
        edge = {
            "from": "S4",
            "to": "S3",
            "edgeType": "ETHERNET",
            "health": "Good",
            "stpState": "FORWARDING",
            "fromPortList": [{"name": "1/1/25"}],
            "toPortList": [{"name": "1/1/49"}],
        }
        client = Mock()
        links = [edge, dict(edge, to="OUTSIDE"), dict(edge, edgeType="WIRELESS")]

        def get(url, **kwargs):
            if url == path:
                return {"links": links, "siteId": 12}
            return {"total": 0, "items": []}

        client.get.side_effect = get
        report = capture(client, devices)
        self.assertEqual(len(report["links"]), 1)
        self.assertEqual(report["coverage"]["Topology · 12"], "Partial")
        local = example()
        for d, serial in zip(local["devices"], ("S3", "S4", "WLC")):
            d["serial"] = serial
        model = twin.build({"inventory": devices, "results": {}, "device_telemetry": report}, local)
        self.assertEqual(len(model["links"]), 2)
        link = next(item for item in model["links"] if "Central" in item["sources"])
        self.assertEqual(len(link["sources"]), 3)
        self.assertEqual((link["pa"], link["pb"]), ("1/1/49", "1/1/25"))
        for side in ("a", "b"):
            model["nodes"][link[side]]["vlans"]["10"] = [link["p" + side]]
        self.assertEqual(twin.path(model, "S3", "S4", "10"), ["S3", "S4"])
        link["stp"] = "BLOCKING"
        self.assertFalse(twin.path(model, "S3", "S4", "10"))
        edge["toPortList"].append({"name": "1/1/50"})
        self.assertEqual(capture(client, devices)["links"][0]["pa"], "")
        devices[1]["inventory"]["siteId"] = 13
        self.assertFalse(capture(client, devices)["links"])

    def test_large_disconnected_graph(self):
        adj = {i: {i - 1, i + 1} & set(range(5)) for i in range(5)}
        adj.update({5: {6, 7}, 6: {5, 7}, 7: {5, 6}, 8: set()})
        self.assertEqual(twin.articulation_points(adj), {1, 2, 3})
        chain = {i: {n for n in (i - 1, i + 1) if 0 <= n < 5000} for i in range(5000)}
        self.assertEqual(twin.articulation_points(chain), set(range(1, 4999)))

    def test_telemetry(self):
        class Agent:
            async def column(self, oid):
                values = {
                    nt.POWER + (2,): 740,
                    nt.POWER + (4,): 650,
                    nt.SENSOR + (1,): 8,
                    nt.HR + (3, 3, 1, 2): 88,
                    nt.HR + (2, 3, 1, 2): nt.HR + (2, 1, 2),
                }
                return ({(7,): values[oid]}, False)

            async def get(self, oids):
                return dict(zip(oids, [8, 9, 1, 485, 1] if len(oids) == 5 else [nt.HR + (2, 1, 2), 100, 39]))

        device = {}
        asyncio.run(nt.resources(Agent(), device))
        metrics = device["metrics"]
        self.assertEqual((metrics["temperature_c"], metrics["memory_pct"]), (48.5, 39))
        values, flags = nt.evaluate(
            dict(
                metrics,
                fan_failures=2,
                firmware_end_support="2025-01-01",
                certificate_expiry="2026-03-05",
                standby_ready=False,
                rssi_dbm=-78,
                roams=10,
                failed_roams=2,
            ),
            datetime(2026, 3, 1).date(),
        )
        self.assertEqual(values["poe_free_w"], 90)
        self.assertEqual(values["roam_failure_pct"], 20)
        self.assertTrue(
            {"fan_failures", "cpu_pct", "standby_ready", "certificate_expiry", "firmware_end_support"}
            <= {r[0] for r in flags}
        )
        for bad in ({"cpu_pct": 101}, {"fan_failures": True}, {"unknown": 4}, {"rssi_dbm": float("nan")}):
            with self.assertRaises(ValueError):
                nt.validated_metrics(bad)

    def test_xml_and_search(self):
        model = sample_model()
        model["nodes"]["DEMO1"]["name"] = "<script>alert(1)</script>"
        for kind in ("svg", "drawio"):
            raw = export_map(layout(model), kind)
            ElementTree.fromstring(raw)
            self.assertNotIn("<script>", raw)
        self.assertEqual(len(layout(model, search="West wing")[0]), 2)
        self.assertEqual(len(layout(model, mode="logical", vid="120")[1]), 3)

    def test_rollback_guard(self):
        before, after = snapshots()
        result = rollback(before, after, confirmed=True)
        self.assertTrue(result["changes"])
        self.assertFalse(result["safe_to_apply"])
        with self.assertRaises(ValueError):
            rollback(before, after, confirmed=False)
        after["region"] = "wrong"
        with self.assertRaises(ValueError):
            rollback(before, after, confirmed=True)

    def test_client_lookup_classification(self):
        fake = {
            "monitoring": {"status": "exact_client_observed", "fields": {"vlanId": 120}},
            "events": {
                "status": "observed",
                "rows": [{"eventName": name} for name in ("DHCP timeout", "RADIUS denial", "Roam failed")],
            },
        }
        with patch("aruba_central.client_authorization_review.investigate_client", return_value=fake) as read:
            values = trace(Mock(), {}, "aa:bb:cc:dd:ee:ff")
            self.assertTrue(read.call_args.kwargs["auto_events"])
            self.assertEqual([r[1] for r in values[-1]], ["DHCP", "Authentication", "Roaming"])


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name)
        self.w = Workspace(d.name)

    def test_private_history_and_stale_capture(self):
        report = dict(example(), id="abc", method="SSH", finished="2026-03-05T13:05:00Z")
        self.w.local_network.report = report
        source, model, _ = resolve(self.w, {"local": "abc"})
        request = dict(**source, action="save", binding=twin.digest(model))
        post(self.w, request)
        (name,) = history.files(self.path)
        self.assertEqual(history.load(self.path, name), model)
        report["id"] = "xyz"
        with self.assertRaises(ValueError):
            post(self.w, request)
        with self.assertRaises(ValueError):
            history.load(self.path, "../" + name)
        (self.path / name).write_text("{}")
        with self.assertRaises(ValueError):
            history.load(self.path, name)
        self.assertIsNone(next(history.timeline(self.path))[1])

    def test_monitor_profile_and_local_collection(self):
        p = self.path / "accounts.json"
        config = {"method": "ssh", "addresses": "10.0.0.1", "username": "reader", "platform": "cx"}
        p.write_text(json.dumps([config]))
        profile = monitor.configuration(p)
        with patch.object(
            monitor, "collect", AsyncMock(return_value=[{"ip": "10.0.0.1", "serial": "S1", "neighbors": []}])
        ) as read:
            name = monitor.collect_once(self.path, profile, {"0": {"password": "private-test"}})
            read.assert_awaited_once()
        self.assertNotIn("private-test", (self.path / name).read_text())
        self.assertEqual(history.load(self.path, name)["nodes"]["S1"]["source"], "SSH")
        for invalid in ([config, config], [dict(config, password="x")], [dict(config, addresses="0.0.0.0")]):
            p.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):
                monitor.configuration(p)

    def test_central_backups_and_tenant_continuity(self):
        profile = [
            {"method": "central", "region": "https://de1.api.central.arubanetworks.com", "username": "client"}
        ]
        before, after = snapshots()
        after["region"] = "elsewhere"
        with patch.object(monitor, "configuration_audit", side_effect=[before, after]):
            monitor.collect_once(self.path, profile, {"0": {"secret": "private"}})
            with self.assertRaises(ValueError):
                monitor.collect_once(self.path, profile, {"0": {"secret": "private"}})
        self.assertEqual(len(list(self.path.glob("config-audit-*"))), 1)

    @unittest.skipUnless(find_spec("keyring"), "Optional vault unavailable")
    def test_no_plaintext_vault(self):
        with patch("keyring.get_keyring", return_value=Mock()), self.assertRaises(ValueError):
            monitor.vault(self.path, [], "store")

    def test_reports_and_aggregate_payloads(self):
        model = sample_model()
        data = reports.render(model, "xlsx", "Example MSP")
        with zipfile.ZipFile(io.BytesIO(data)) as book:
            self.assertIn(b"Example MSP", book.read("xl/worksheets/sheet1.xml"))
            self.assertIn(b"Read coverage", book.read("xl/workbook.xml"))
            self.assertIn(b"<v>73.8</v>", book.read("xl/worksheets/sheet1.xml"))
        self.assertIn("Aruba network", reports.integration(model, "checkmk"))
        for provider in monitor.DELIVERY:
            payload = reports.integration(model, provider, "OPS")
            self.assertNotIn("Lobby AP", json.dumps(payload))
        with patch.object(monitor, "build_opener") as send:
            with self.assertRaises(ValueError):
                monitor.send({"method": "teams"}, {"webhook": "http://example.org/workflows/abc"}, {})
            send.assert_not_called()

    @unittest.skipUnless(find_spec("reportlab"), "Optional PDF renderer unavailable")
    def test_monthly_period_and_exclusive_publication(self):
        name = history.save(self.path, sample_model())
        self.assertTrue(name)
        self.assertEqual(reports.monthly(self.path, "2026-04"), 0)
        self.assertEqual(reports.monthly(self.path, "2026-03"), 1)
        pdf = self.path / "network-health-2026-03.pdf"
        data = pdf.read_bytes()
        self.assertTrue(data.startswith(b"%PDF-"))
        reports.monthly(self.path, "2026-03")
        self.assertEqual(data, pdf.read_bytes())

    def test_scheduler_authorization_and_monthly_job(self):
        from contextlib import redirect_stderr, redirect_stdout

        profile = self.path / "accounts.json"
        profile.write_text(
            json.dumps([{"method": "ssh", "platform": "cx", "username": "reader", "addresses": "10.0.0.1"}])
        )
        args = [
            "collect",
            "--directory",
            str(self.path),
            "--profile",
            str(profile),
            "--every-minutes",
            "60",
            "--monthly",
        ]
        with (
            patch.object(monitor, "vault", return_value={"0": {"password": "secret"}}) as vault,
            patch.object(monitor, "collect_once", return_value="private-sample") as collect,
            patch.object(monitor, "monthly") as monthly,
            patch.object(monitor.time, "sleep", side_effect=KeyboardInterrupt) as sleep,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            with self.assertRaises(SystemExit):
                monitor.main(args)
            vault.assert_not_called()
            with self.assertRaises(KeyboardInterrupt):
                monitor.main([*args, "--authorized"])
            collect.assert_called_once()
            monthly.assert_called_once()
            sleep.assert_called_once_with(3600)

    def test_integrations_build_vendor_requests_without_network(self):
        for config, auth, expected in [
            (
                {"method": "jira", "host": "test.atlassian.net", "username": "ops"},
                {"token": "secret"},
                "https://test.atlassian.net/rest/api/3/issue",
            ),
            (
                {"method": "servicenow", "host": "test.service-now.com"},
                {"token": "secret"},
                "https://test.service-now.com/api/now/table/incident",
            ),
            (
                {"method": "teams"},
                {"webhook": "https://demo.logic.azure.com/workflows/private"},
                "https://demo.logic.azure.com/workflows/private",
            ),
        ]:
            payload = reports.integration(sample_model(), config["method"], "OPS")
            with patch.object(monitor, "build_opener") as opener:
                opener.return_value.open.return_value.__enter__.return_value.status = 201
                monitor.send(config, auth, payload)
                req = opener.return_value.open.call_args.args[0]
                self.assertEqual((req.full_url, req.get_method()), (expected, "POST"))
                self.assertEqual(json.loads(req.data), payload)
                self.assertNotIn(b"secret", req.data)
                self.assertNotIn(b"Lobby AP", req.data)

    def test_checkmk_staleness_and_coverage(self):
        from contextlib import redirect_stdout

        args = ["checkmk", "--directory", str(self.path)]
        buf = io.StringIO()
        with redirect_stdout(buf):
            monitor.main(args)
            model = sample_model()
            model["captured"] = "2000-01-01T00:00:00Z"
            history.save(self.path, model)
            monitor.main(args)
            model["captured"] = model["local_at"] = datetime.now(UTC).isoformat()
            history.save(self.path, model)
            monitor.main(args)
        self.assertEqual([line[0] for line in buf.getvalue().splitlines()], ["3", "3", "2"])

    def test_integration_preview_and_delivery_gates(self):
        import io
        from contextlib import redirect_stderr, redirect_stdout

        name = history.save(self.path, sample_model())
        profile = self.path / "accounts.json"
        profile.write_text(
            json.dumps([{"method": "jira", "host": "test.atlassian.net", "username": "owner", "project": "OPS"}])
        )
        args = ["--directory", str(self.path), "--profile", str(profile), "--sample", name, "--service", "jira"]
        buf = io.StringIO()
        with (
            patch.object(monitor, "vault", return_value={"0": {"token": "hidden"}}),
            patch.object(monitor, "send") as send,
            redirect_stdout(buf),
            redirect_stderr(io.StringIO()),
        ):
            monitor.main(["preview", *args])
            with self.assertRaises(SystemExit):
                monitor.main(["send", *args])
            send.assert_not_called()
            confirmation = buf.getvalue().split()[-1]
            monitor.main(["send", *args, "--confirm-send", confirmation])
            send.assert_called_once()
            self.assertNotIn("hidden", buf.getvalue())

    def test_teams_confirmation_is_bound_to_secret_workflow(self):
        from contextlib import redirect_stderr, redirect_stdout

        name = history.save(self.path, sample_model())
        profile = self.path / "accounts.json"
        profile.write_text(json.dumps([{"method": "teams"}]))
        args = ["--directory", str(self.path), "--profile", str(profile), "--sample", name, "--service", "teams"]
        buf = io.StringIO()
        secrets = [
            {"0": {"webhook": "https://demo.logic.azure.com/workflows/" + k}} for k in ("private1", "private2")
        ]
        with (
            patch.object(monitor, "vault", side_effect=secrets),
            patch.object(monitor, "send") as send,
            redirect_stdout(buf),
            redirect_stderr(io.StringIO()),
        ):
            monitor.main(["preview", *args])
            self.assertNotIn("private1", buf.getvalue())
            with self.assertRaises(SystemExit):
                monitor.main(["send", *args, "--confirm-send", buf.getvalue().split()[-1]])
            send.assert_not_called()

    def test_all_views_offline(self):
        before, after = snapshots()
        (self.path / BASELINE).write_text(json.dumps(before))
        (self.path / LATER).write_text(json.dumps(after))
        with patch.object(monitor.Central, "get", side_effect=AssertionError("unexpected live request")):
            for tab in TABS:
                html = screen(self.w, {"snapshot": LATER, "tab": tab})
                self.assertIn("Network twin", html)
            self.assertIn(
                "Download private recovery plan",
                screen(self.w, {"snapshot": LATER, "tab": "change", "previous": BASELINE, "confirmed": "yes"}),
            )


@unittest.skipUnless(sync_playwright, "Browser unavailable")
class TwinBrowserTests(unittest.TestCase):
    def test_digital_twin(self):
        with tempfile.TemporaryDirectory() as d, served(Workspace(d)) as root, sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                view = browser.new_page(viewport={"width": 390, "height": 844})
                view.set_default_timeout(10000)
                view.goto(root + "network-twin")
                view.get_by_text("Try example", exact=True).click()
                view.get_by_label("Zoom in").click()
                view.get_by_text("Fit map").click()
                view.locator('select[name="start"]').select_option("DEMO2")
                view.locator('select[name="end"]').select_option("DEMO4")
                view.locator('select[name="down"]').select_option("DEMO1")
                view.locator('input[name="vlan"]:visible').last.fill("120")
                view.get_by_role("button", name="Analyze", exact=True).click()
                view.get_by_text("West wing → Campus core → Lobby AP").wait_for()
                self.assertIn("including 1 AP", view.content())
                self.assertLessEqual(view.evaluate("document.documentElement.scrollWidth"), 390)
                for fmt in ("svg", "drawio", "xlsx"):
                    response = view.request.get(root + "network-twin?example=1&export=" + fmt)
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    self.assertIn("attachment", response.headers["content-disposition"])
                downloads = {
                    "SVG": "private-topology.svg",
                    "draw.io": "private-topology.drawio",
                    "Download XLSX": "private-network-health.xlsx",
                }
                if find_spec("reportlab"):
                    downloads["Download PDF"] = "private-network-health.pdf"
                for label, filename in downloads.items():
                    with view.expect_download() as downloaded:
                        view.get_by_role("link", name=label, exact=True).click()
                    self.assertEqual(downloaded.value.suggested_filename, filename)
                    data = Path(downloaded.value.path()).read_bytes()
                    if filename.endswith(".xlsx"):
                        with zipfile.ZipFile(io.BytesIO(data)) as book:
                            self.assertIsNone(book.testzip())
                    elif filename.endswith(".pdf"):
                        self.assertTrue(data.startswith(b"%PDF-"))
                    else:
                        ElementTree.fromstring(data)
                view.get_by_role("link", name="Wireless", exact=True).click()
                view.get_by_role("heading", name="Observed AP connections").wait_for()
                for name, capture in zip((BASELINE, LATER), snapshots()):
                    Path(d, name).write_text(json.dumps(capture), encoding="utf-8")
                view.goto(
                    root + "network-twin?tab=change&confirmed=yes&snapshot=" + LATER + "&previous=" + BASELINE
                )
                with view.expect_download() as recovery:
                    view.get_by_role("link", name="Download private recovery plan").click()
                self.assertEqual(recovery.value.suggested_filename, "private-rollback-review.json")
                self.assertFalse(json.loads(Path(recovery.value.path()).read_bytes())["safe_to_apply"])
            finally:
                browser.close()

    def test_follow_latest_stays_active_only_between_monitoring_views(self):
        from urllib.parse import parse_qs, urlencode, urlsplit

        one_at, two_at, three_at = [f"2099-01-02T03:0{i}:05Z" for i in (4, 5, 6)]
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as other_d:
            directory, other_directory = Path(d), Path(other_d)

            def save(path, timestamp):
                return history.save(path, dict(sample_model(), local_at=timestamp))

            original = save(directory, one_at)
            foreign = save(other_directory, "2099-06-02T08:18:05Z")
            workspace, other = Workspace(d), Workspace(other_d)
            with served(workspace) as root, served(other) as other_root, sync_playwright() as pw:
                browser = audit_browser(pw)
                context = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                tab = context.new_page()
                tab.set_default_timeout(5000)
                blocked = []

                def local_only(route):
                    request = route.request
                    if request.method == "GET" and urlsplit(request.url).netloc in {
                        urlsplit(root).netloc, urlsplit(other_root).netloc,
                    }:
                        route.continue_()
                    else:
                        blocked.append(request.method)
                        route.abort()

                def args(url):
                    return parse_qs(urlsplit(url).query)

                def view(name):
                    tab.get_by_role("navigation", name="Network views").get_by_role("link", name=name, exact=True).click()

                context.route("**/*", local_only)
                follow = tab.get_by_role("link", name="Follow latest · 60s", exact=True)
                pause = tab.get_by_role("link", name="Pause updates", exact=True)
                try:
                    self.assertEqual(tab.goto(root + "network-twin").status, 200)
                    self.assertEqual(pause.count(), 0)
                    follow.click()
                    self.assertEqual(args(pause.get_attribute("href"))["sample"], [original])
                    next_sample = save(directory, two_at)
                    view("Health")
                    self.assertEqual(args(tab.url), {"follow": ["1"], "tab": ["health"]})
                    self.assertIn(two_at, tab.locator(".tw-wrap").inner_text())
                    for label in ("Wireless", "Incidents", "Map"):
                        view(label)
                        self.assertEqual(args(tab.url)["follow"], ["1"])
                        self.assertNotIn("sample", args(tab.url))
                        self.assertTrue(pause.is_visible())
                    export = tab.get_by_role("link", name="Download XLSX", exact=True)
                    self.assertEqual(args(export.get_attribute("href")), {"sample": [next_sample], "export": ["xlsx"]})
                    current = save(directory, three_at)
                    tab.reload()
                    self.assertIn(three_at, tab.locator(".tw-wrap").inner_text())
                    pause.click()
                    self.assertEqual(args(tab.url), {"sample": [current], "tab": ["map"]})
                    view("Health")
                    self.assertEqual(args(tab.url), {"sample": [current], "tab": ["health"]})
                    self.assertEqual(pause.count(), 0)

                    follow.click()
                    tab.locator(".tw-sources summary").click()
                    tab.locator('.tw-sources select[name="sample"]').select_option(original)
                    tab.get_by_role("button", name="Open sample", exact=True).click()
                    self.assertEqual(args(tab.url), {"sample": [original]})
                    self.assertIn(one_at, tab.locator(".tw-wrap").inner_text())
                    self.assertEqual(pause.count(), 0)
                    tab.goto(root + "network-twin?" + urlencode({"sample": original, "follow": "1"}))
                    self.assertIn(one_at, tab.locator(".tw-wrap").inner_text())
                    self.assertEqual(pause.count(), 0)
                    raw = {p.name: p.read_bytes() for p in directory.iterdir()}
                    other_raw = {p.name: p.read_bytes() for p in other_directory.iterdir()}
                    for label in ("History", "Changes", "Client trace"):
                        follow.click()
                        view(label)
                        self.assertEqual(args(tab.url)["sample"], [current])
                        self.assertNotIn("follow", args(tab.url))
                        self.assertEqual(pause.count(), 0)
                        view("Map")
                        self.assertEqual(args(tab.url)["sample"], [current])
                        self.assertEqual(pause.count(), 0)
                    with self.subTest("following stays in its own workspace"):
                        follow.click()
                        sibling = context.new_page()
                        self.assertEqual(sibling.goto(other_root + "network-twin").status, 200)
                        self.assertFalse(sibling.get_by_role("link", name="Pause updates", exact=True).count())
                        self.assertEqual(args(sibling.get_by_role("link", name="Download XLSX", exact=True).get_attribute("href")),
                                         {"sample": [foreign], "export": ["xlsx"]})
                        self.assertTrue(pause.is_visible())
                    self.assertEqual({p.name: p.read_bytes() for p in directory.iterdir()}, raw)
                    self.assertEqual({p.name: p.read_bytes() for p in other_directory.iterdir()}, other_raw)
                    self.assertFalse(workspace.local_network.state()["running"])
                    self.assertFalse(other.local_network.state()["running"])
                    self.assertFalse(blocked)
                finally:
                    browser.close()
