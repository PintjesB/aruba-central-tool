"""Commissioning checks use fixed synthetic inputs and never contact live services."""

import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from aruba_central import central_tool as central
from aruba_central import network_checks as checks
from aruba_central import network_monitor as monitor
from aruba_central import twin_history
from aruba_central.api_coverage import EVENTS_PATH, TELEMETRY_PATHS
from aruba_central.network_twin import compare, impact, path
from aruba_central.twin_analysis import sample_model
from aruba_central.twin_reports import integration

PROFILE = [{"method": "central", "region": "https://de1.api.central.arubanetworks.com", "username": "fixture"}]
REFERENCE = {
    "devices": [
        {"serial": "CX1", "site": "Synthetic", "source": "Central", "metrics": ["cpu_pct"]},
        {"serial": "CX2", "role": "Switch"},
        {"serial": "AP1", "metrics": ["channel_pct"]},
    ],
    "links": [
        {"a": "CX2", "pa": "1/1/1", "b": "CX1", "pb": "1/1/2", "vlan": "120"},
        {"a": "CX2", "pa": "1/1/2", "b": "AP1", "pb": "eth0"},
    ],
}


def page(items):
    return {"items": items, "count": len(items), "total": len(items)}


def responses(first):
    def get(client, route, **params):
        if route == central.INVENTORY:
            return page(
                [
                    {
                        "siteId": 20,
                        "siteName": "Synthetic",
                        "deviceFunction": role,
                        "deviceName": s,
                        "serialNumber": s,
                        "scopeId": i,
                    }
                    for i, (s, role) in enumerate(
                        [("CX1", "Access Switch"), ("CX2", "Access Switch"), ("AP1", "Campus AP")], 10
                    )
                ]
            )
        if route.endswith("/global"):
            return {"scopeId": 1}
        if route.endswith("/sites"):
            return page([{"id": 20, "scopeId": 2, "scopeName": "Synthetic"}])
        if route.endswith("/config-assignments"):
            return {"config-assignment": []}
        if route.endswith("/scope-maps"):
            return {"scope-map": []}
        if route == EVENTS_PATH:
            rows = (
                [
                    {
                        "serialNumber": "CX1",
                        "sourceType": "Switch",
                        "eventIdentifier": "fixture1",
                        "eventId": "45",
                        "severity": "negative",
                        "eventName": "Link down",
                        "description": "Interface 1/1/2 private-body",
                        "timeAt": (datetime.now(UTC) - timedelta(minutes=3)).isoformat(),
                    }
                ]
                if first
                else []
            )
            return {"events": rows, "count": len(rows), "total": len(rows)}
        if route == TELEMETRY_PATHS["switches"]:
            return page(
                [
                    {"serialNumber": s, "switchTrends": {"cpuUtilization": 90 if first and s == "CX1" else 5}}
                    for s in ("CX1", "CX2")
                ]
            )
        if route.endswith("/vlans") and "network-monitoring" in route:
            return page([{"id": 120, "taggedPorts": ["1/1/1", "1/1/2"], "untaggedPorts": []}])
        if route == TELEMETRY_PATHS["aps"]:
            return page([{"serialNumber": "AP1", "memoryUtilization": 50}])
        if route.endswith("/AP1/radios"):
            return page([{"radioNumber": 1, "band": "5GHz", "channel": "36", "channelUtilization": "42"}])
        if route.endswith("/topology/20"):
            return {
                "siteId": 20,
                "links": [
                    {
                        "from": s,
                        "to": t,
                        "edgeType": "ETHERNET",
                        "fromPortList": [{"name": "1/1/2"}],
                        "toPortList": [{"name": p}],
                    }
                    for s, t, p in [("CX1", "CX2", "1/1/1"), ("CX2", "AP1", "eth0")]
                ],
            }
        return page([])

    return get


class CommissioningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.profile = self.directory / "profile.json"
        self.profile.write_text(json.dumps(PROFILE))
        self.reference = self.directory / "expected.json"
        self.reference.write_text(json.dumps(REFERENCE))
        self.args = ["--directory", temp.name, "--profile", str(self.profile)]
        self.verify_args = ["verify", *self.args, "--expectations", str(self.reference)]

    def test_two_independent_captures_and_bad_mapping(self):
        with (
            patch.object(central.Central, "_request", side_effect=AssertionError("unexpected network")),
            redirect_stdout(io.StringIO()),
        ):
            models = []
            for first in (True, False):
                with patch.object(central.Central, "get", responses(first)):
                    name = monitor.collect_once(self.directory, PROFILE, {"0": {"secret": "synthetic-secret"}})
                models.append(twin_history.load(self.directory, name))
            with patch.object(monitor, "vault", side_effect=AssertionError("offline check opened vault")):
                monitor.main(self.verify_args)
            self.assertEqual(len(list(self.directory.glob("config-audit-*"))), 2)
            self.assertEqual(path(models[1], "CX1", "CX2", "120"), ["CX1", "CX2"])
            self.assertEqual(impact(models[1], "CX1", "CX2"), ["AP1"])
            self.assertEqual(
                {c[2] for c in compare(*models)[0]}, {"Absent in later sample", "Within threshold in later sample"}
            )
            for file in self.directory.glob("*.json"):
                self.assertNotIn("synthetic-secret", file.read_text())
                self.assertNotIn("private-body", file.read_text())
            bad = json.loads(self.reference.read_text())
            bad["links"][0]["vlan"] = "119"
            bad["links"][1]["pb"] = "wrong"
            bad["devices"][0]["serial"] = "PRIVATE"
            bad["links"][0]["b"] = "PRIVATE"
            self.reference.write_text(json.dumps(bad))
            buf = io.StringIO()
            with redirect_stderr(buf), self.assertRaises(SystemExit):
                monitor.main(self.verify_args)
            self.assertNotIn("PRIVATE", buf.getvalue())
            self.assertIn("device 1 identity", buf.getvalue())
            self.assertIn("link 2 port pair", buf.getvalue())

    def test_invalid_reference_and_bad_vlan(self):
        with self.assertRaises(ValueError):
            checks.read_reference(self.profile)
        data = json.loads(self.reference.read_text())
        data["devices"].append(data["devices"][0])
        self.reference.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            checks.read_reference(self.reference)
        model = sample_model()
        link = model["links"][0]
        self.assertIn("link 1 VLAN", checks.check_reference(model, ([], [dict(link, vlan="42")])))

    def test_stale_mixed_time_incomplete_and_corrupt_samples(self):
        model = sample_model()
        model["captured"] = datetime.now(UTC).isoformat()
        model["local_at"] = (datetime.now(UTC) - timedelta(days=2)).isoformat()
        name = twin_history.save(self.directory, model)
        buf = io.StringIO()
        with redirect_stdout(buf):
            monitor.main(["checkmk", *self.args])
            (self.directory / name).write_text("{}")
            monitor.main(["checkmk", *self.args])
        self.assertEqual([s[0] for s in buf.getvalue().splitlines()], ["3", "3"])
        for n in model["nodes"].values():
            n.update(score=100, flags=[], events=[], logs={"SSH": "Sampled"}, lldp_status="Observed")
        self.assertEqual(integration(model, "checkmk")[0], "0")
        model["coverage"] = {"switches": "HTTP 403"}
        self.assertEqual(integration(model, "checkmk")[0], "1")

    def test_repeated_snapshot_and_profile_mismatch(self):
        model = sample_model()
        now = datetime.now(UTC)
        model.update(
            monitor=monitor.digest(PROFILE),
            monitor_started=(now - timedelta(seconds=2)).isoformat(),
            captured=now.isoformat(),
            local_at=now.isoformat(),
        )
        for _ in range(2):
            twin_history.save(self.directory, model)
        ref = checks.read_reference(self.reference)
        failures = checks.verify(self.directory, PROFILE, ref, 15)
        self.assertIn("Sources did not advance across two separate collections", failures)
        self.assertIn("Sample 1 collection profile mismatch", checks.verify(self.directory, [], ref, 15))

    def test_preflight_sanitizes_errors_and_leaves_no_files(self):
        before = set(self.directory.iterdir())
        with patch.object(monitor, "vault", side_effect=ValueError("private-error")):
            failures = monitor.preflight(self.directory, PROFILE)
            self.assertTrue(failures)
            self.assertNotIn("private-error", str(failures))
        with (
            patch.object(monitor, "vault", return_value={"0": {"secret": "test"}}),
            redirect_stdout(io.StringIO()),
        ):
            monitor.main(["preflight", *self.args])
        self.assertEqual(set(self.directory.iterdir()), before)

    @unittest.skipUnless(find_spec("asyncssh"), "Optional SSH package unavailable")
    def test_ssh_preflight_requires_each_host_key(self):
        import asyncssh

        config = [{"method": "ssh", "username": "reader", "platform": "cx", "addresses": "10.0.0.1,10.0.0.2"}]
        key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        hosts = self.directory / "hosts"
        hosts.write_text("10.0.0.1 " + key)
        with (
            patch("aruba_central.local_ssh.known_hosts", return_value=hosts),
            patch.object(monitor, "vault", side_effect=lambda *a: {"0": {"password": "secret"}}),
            patch.object(asyncssh, "connect", side_effect=AssertionError("live SSH")),
        ):
            self.assertTrue(monitor.preflight(self.directory, config))
            hosts.write_text("10.0.0.1,10.0.0.2 " + key)
            self.assertFalse(monitor.preflight(self.directory, config))

    def test_one_delivery_under_concurrent_submissions(self):
        cfg = {"method": "servicenow", "host": "test.service-now.com"}
        model = sample_model()

        def attempt(_):
            try:
                monitor.deliver_once(self.directory, model, cfg, {"token": "private-token"}, {})
                return True
            except SystemExit:
                return False

        with patch.object(monitor, "send") as send, ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(attempt, range(8))), 1)
            send.assert_called_once()
        receipts = list(self.directory.glob("network-delivery-*"))
        self.assertEqual(len(receipts), 2)
        for f in receipts:
            self.assertNotIn("private-token", f.read_text())

    def test_unconfirmed_delivery_is_not_replayed(self):
        args = [
            self.directory,
            sample_model(),
            {"method": "teams"},
            {"webhook": "https://demo.logic.azure.com/workflows/test"},
            {},
        ]
        with patch.object(monitor, "send", side_effect=TimeoutError) as send:
            with self.assertRaises(TimeoutError):
                monitor.deliver_once(*args)
            with self.assertRaises(SystemExit):
                monitor.deliver_once(*args)
            send.assert_called_once()
