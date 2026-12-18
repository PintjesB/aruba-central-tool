"""Private inventory fixtures. No physical devices or management networks are contacted."""
import asyncio
import json
import os
import secrets
import socket
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from test_management_workbench_browser import served, sync_playwright
from test_toolbox_visual_audit import audit_browser

from aruba_central import local_snmp as snmp
from aruba_central.config_app import Workspace
from aruba_central.local_network import (
    LocalNetwork,
    collect,
    targets,
    topology,
    validate_form,
)
from aruba_central.local_network_view import example


def form():
    return {"action": "collect", "addresses": "10.0.0.1, 10.0.0.2", "username": "local-test",
                "algorithm": "sha256", "auth": secrets.token_hex(12), "privacy": secrets.token_hex(12), "authorized": "yes"}


class LocalNetworkTests(unittest.TestCase):
    def test_explicit_private_list_only(self):
        self.assertEqual(targets(" 10.1.1.1;172.31.0.1\n10.1.1.1,192.168.10.2"),
                         ["10.1.1.1", "172.31.0.1", "192.168.10.2"])
        for bad in ("", "10.0.0.1/24", "192.168.1.1:161", "localhost", "::1", "127.0.0.1",
                    "169.254.169.254", "192.0.2.1", "224.0.0.1", "10.1.1.1,172.32.0.1",
                    ",".join(f"10.1.0.{i}" for i in range(1, 34))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                targets(bad)
        for override in ({"authorized": "no"}, {"algorithm": "guess"}, {"auth": ""}, {"extra": ""}):
            with self.assertRaises(ValueError):
                validate_form({**form(), **override})

    def test_ambiguous_names_and_chassis_do_not_create_links(self):
        devices = example()["devices"]
        for device in devices:
            device["name"] = "same"
        self.assertEqual(topology(devices)[0]["target"], devices[1]["ip"])
        devices[2]["chassis_key"] = devices[1]["chassis_key"]
        self.assertTrue(all(not p["target"] for p in topology(devices)[:3]))
        self.assertEqual(topology(devices)[0]["identity"], "ambiguous")
        self.assertFalse(snmp.identifier(4, bytes(6))[1])

    def test_unavailable_optional_tables_keep_system_identity(self):
        class Partial:
            async def get(self, oids):
                if oids[0][:len(snmp.SYSTEM)] == snmp.SYSTEM:
                    return {oid: b"Controller" if oid[-2] == 5 else None for oid in oids}
                raise snmp.Unavailable()

            async def column(self, *args):
                raise snmp.Unavailable()

        row = {"neighbors": []}
        asyncio.run(snmp.inventory(Partial(), row))
        self.assertEqual(row["name"], "Controller")
        self.assertEqual(row["lldp"], "Unavailable")
        self.assertNotIn("serial", row)

    def test_expired_lldp_row_does_not_create_a_phantom_link(self):
        class Changing:
            async def get(self, oids):
                return {oid: b"new" for oid in oids}

            async def column(self, prefix):
                return {(10, 4, 8): b"previous"}, False

        row = {"neighbors": []}
        asyncio.run(snmp.lldp(Changing(), row))
        self.assertEqual(row, {"neighbors": [], "lldp": "Incomplete", "chassis": "new", "chassis_key": ""})

    def test_missing_packages_still_allow_sample_without_central(self):
        with tempfile.TemporaryDirectory() as d, served(Workspace(d)) as root, patch.object(snmp, "available", return_value=False):
            with urlopen(root + "local-network", timeout=5) as response:
                body = response.read()
                self.assertIn(b"requirements-local.txt", body)
                self.assertNotIn(b'name="privacy"', body)
            with urlopen(root + "local-network?example=1&focus=2", timeout=5) as response:
                body = response.read()
                self.assertIn(b"Reported by other devices (1)", body)
                self.assertIn(b"No rows returned", body)

    def test_request_isolation_and_sanitized_errors(self):
        seen = []
        profile = form()
        async def fake(address, credentials):
            seen.append(address)
            if len(seen) == 1:
                return example()["devices"][0]
            raise ValueError(credentials["auth"])
        with patch.object(snmp, "read_device", fake):
            devices = asyncio.run(collect(validate_form(profile), profile, lambda: None))
        self.assertEqual(seen, ["10.0.0.1", "10.0.0.2"])
        self.assertIn("error", devices[1])
        self.assertNotIn(profile["auth"], json.dumps(devices))
        network = LocalNetwork()
        network.running = True
        with self.assertRaises(ValueError):
            network.start(form())

    def test_session_protection_and_no_background_collection_on_get(self):
        with tempfile.TemporaryDirectory() as d, served(Workspace(d)) as root, patch.object(snmp, "read_device") as read:
            endpoint = root + "local-network"
            with urlopen(endpoint + "?example=1", timeout=4) as response:
                self.assertIn(b"Sample data", response.read())
            for origin in ("https://different.example", "http://" + urlsplit(root).netloc):
                request = Request(endpoint, data=urlencode({**form(), "csrf": "invalid"}).encode(),
                                  headers={"Origin": origin})
                with self.assertRaises(HTTPError) as caught:
                    urlopen(request, timeout=4)
                self.assertEqual(caught.exception.code, 403)
            read.assert_not_called()


@unittest.skipUnless(snmp.available(), "Optional local SNMP packages unavailable")
class ProtocolTests(unittest.TestCase):
    def test_protocol_exceptions_are_not_system_data(self):
        from pysnmp.proto.rfc1905 import endOfMibView, noSuchInstance, noSuchObject
        for value in (endOfMibView, noSuchInstance, noSuchObject):
            self.assertIsNone(snmp.primitive(value))

    def test_authenticated_udp_with_synthetic_agent(self):
        asyncio.run(self.exchange())

    async def exchange(self):
        from pysnmp.carrier.asyncio.dgram import udp
        from pysnmp.entity import config
        from pysnmp.entity.engine import SnmpEngine
        from pysnmp.entity.rfc3413 import cmdrsp, context
        from pysnmp.hlapi.v3arch.asyncio import UdpTransportTarget
        from pysnmp.proto.rfc1902 import Integer32, OctetString, TimeTicks
        from pysnmp.proto.rfc1905 import endOfMibView, noSuchInstance

        profile = form()
        agent = SnmpEngine()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        endpoint = sock.getsockname()
        try:
            config.add_transport(agent, udp.DOMAIN_NAME, udp.UdpTransport().open_server_mode(sock=sock))
            config.add_v3_user(agent, profile["username"], config.USM_AUTH_HMAC192_SHA256, profile["auth"],
                               config.USM_PRIV_CFB128_AES, profile["privacy"])
            mib = {
                snmp.SYSTEM + (1, 0): OctetString("Synthetic switch"),
                snmp.SYSLOG + (3, 17): Integer32(3),
                snmp.SYSLOG + (5, 17): OctetString("2026-03-05T13:02:24Z"),
                snmp.SYSLOG + (11, 17): OctetString("Interface 1/1/27 link down private-message"),
                snmp.SYSTEM + (5, 0): OctetString("Test core"),
                snmp.SYSTEM + (3, 0): TimeTicks(9400),
                snmp.LOCAL + (1, 0): Integer32(4),
                snmp.LOCAL + (2, 0): OctetString(bytes.fromhex("020000000001")),
                snmp.LOCAL + (7, 1, 2, 27): Integer32(5),
                snmp.LOCAL + (7, 1, 3, 27): OctetString("1/1/27"),
                snmp.ENTITY + (5, 11): Integer32(3),
                snmp.ENTITY + (11, 11): OctetString("TEST-SERIAL"),
                snmp.ENTITY + (13, 11): OctetString("CX example"),
            }
            for column, value in ((4, Integer32(4)), (5, OctetString(bytes.fromhex("020000000002"))),
                                  (6, Integer32(5)), (7, OctetString("0/0/1")), (9, OctetString("Test WLC"))):
                mib[snmp.REMOTE + (column, 81, 27, 4)] = value

            class SyntheticMib:
                def read_variables(self, *args, **kwargs):
                    return [(oid, mib.get(tuple(oid), noSuchInstance)) for oid, _ in args]

                def read_next_variables(self, *args, **kwargs):
                    return [next(((key, mib[key]) for key in sorted(mib) if key > tuple(oid)),
                                 (oid, endOfMibView)) for oid, _ in args]

            ctx = context.SnmpContext(agent)
            ctx.unregister_context_name(b"")
            ctx.register_context_name(b"", SyntheticMib())
            cmdrsp.GetCommandResponder(agent, ctx)
            cmdrsp.BulkCommandResponder(agent, ctx)
            create = UdpTransportTarget.create

            async def loopback(target, **kwargs):
                self.assertEqual(target, ("10.0.0.1", 161))
                return await create(endpoint, **kwargs)

            with patch.object(UdpTransportTarget, "create", loopback):
                row = await snmp.read_device("10.0.0.1", profile)
            self.assertEqual(row["name"], "Test core")
            self.assertEqual(row["serial"], "TEST-SERIAL")
            self.assertEqual(row["uptime_seconds"], 94)
            self.assertEqual(row["logs"]["tasks"][0]["port"], "1/1/27")
            self.assertIn("2026-03-05T13:02:24", row["logs"]["tasks"][0]["references"][0])
            self.assertNotIn("private-message", json.dumps(row))
            self.assertEqual(row["lldp"], "Observed")
            peer, = row["neighbors"]
            self.assertEqual((peer["name"], peer["local_port"], peer["remote_port"]),
                             ("Test WLC", "1/1/27", "0/0/1"))
            self.assertEqual(peer["chassis"], "02:00:00:00:00:02")
        finally:
            agent.close_dispatcher()
            sock.close()


@unittest.skipUnless(sync_playwright, "Browser dependency unavailable")
class LocalNetworkBrowserTests(unittest.TestCase):
    def test_from_empty_workspace_to_export_and_clear(self):
        profile = form()
        async def synthetic(ip, credentials):
            await asyncio.sleep(.2)
            result = example()["devices"][int(ip[-1]) - 1]
            result["ip"] = ip
            result["description"] = "<em>untrusted switch label</em>"
            return result
        with tempfile.TemporaryDirectory() as d, patch.object(snmp, "available", return_value=True), \
                patch.object(snmp, "read_device", synthetic), served(Workspace(d)) as root, sync_playwright() as pw:
            browser = audit_browser(pw)
            try:
                tab = browser.new_page(viewport={"width": 390, "height": 844}, accept_downloads=True)
                tab.set_default_timeout(8000)
                tab.goto(root)
                tab.get_by_role("link", name="Read local switches and controllers without Central").click()
                tab.get_by_role("link", name="Explore a sample map").click()
                tab.locator(".net-peers").get_by_role("link", name="West wing").click()
                self.assertIn("West wing", tab.locator(".net-node").inner_text())
                tab.get_by_text("Back to Local network").click()
                for key in ("addresses", "username", "auth", "privacy"):
                    tab.locator(f'[name="{key}"]').fill(profile[key])
                tab.get_by_role("checkbox", name="I have permission").check()
                tab.get_by_role("button", name="Collect inventory and LLDP").click()
                tab.locator("#network-map").wait_for()
                self.assertIn("Lobby AP", tab.locator(".net-peers").inner_text())
                self.assertNotIn("<em>untrusted", tab.content())
                self.assertNotIn(profile["privacy"], tab.content())
                self.assertNotIn(profile["auth"], tab.url)
                self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), 390)
                link = tab.get_by_role("link", name="Download private JSON")
                href = link.get_attribute("href")
                with tab.expect_download() as downloaded:
                    link.click()
                self.assertEqual(downloaded.value.suggested_filename, "private-local-network.json")
                body = Path(downloaded.value.path()).read_text()
                self.assertNotIn(profile["auth"], body)
                self.assertEqual(len(json.loads(body)["observations"]), 4)
                tab.get_by_role("button", name="Clear results").click()
                tab.get_by_label("Management IPs").wait_for()
                self.assertEqual(tab.request.get(urljoin(root, href)).status, 400)
                self.assertEqual(list(Path(d).iterdir()), [])
            finally:
                browser.close()


    def test_controller_collection_preserves_the_explicit_saved_snapshot(self):
        from aruba_central import local_ssh
        from test_toolbox_visual_audit import synthetic_bundle
        older="config-audit-selected.json"
        latest="config-audit-latest.json"
        release=Event()
        calls=[]
        async def synthetic(ip, credentials):
            calls.append((ip,credentials["platform"]))
            if not await asyncio.to_thread(release.wait, 10):
                raise RuntimeError("Synthetic controller did not finish")
            self.assertNotIn("snapshot",credentials)
            return {**example()["devices"][-1],"ip":ip,"name":"Synthetic controller result"}
        async def synthetic_snmp(ip, credentials):
            calls.append((ip,"snmp"))
            self.assertNotIn("snapshot",credentials)
            return {**example()["devices"][0],"ip":ip,"name":"Synthetic SNMP result"}
        with tempfile.TemporaryDirectory() as d:
            raw={}
            for filename,age in ((older,100),(latest,200)):
                raw[filename]=json.dumps({**synthetic_bundle(),"tenant_name":filename}).encode()
                path=Path(d)/filename
                path.write_bytes(raw[filename])
                os.utime(path,(age,age))
            with (patch.object(local_ssh,"available",return_value=True),
                  patch.object(local_ssh,"read_device",synthetic),
                  patch.object(snmp,"available",return_value=True),
                  patch.object(snmp,"read_device",synthetic_snmp),
                  served(Workspace(d)) as root, sync_playwright() as pw):
                browser=audit_browser(pw)
                tab=browser.new_page(viewport={"width":390,"height":844})
                tab.set_default_timeout(6000)
                blocked=[]
                def local_fixture(route):
                    req=route.request
                    target=urlsplit(req.url)
                    if target.netloc==urlsplit(root).netloc and (
                            req.method=="GET" or req.method=="POST" and target.path.endswith("/local-network")):
                        route.continue_()
                    else:
                        blocked.append(req.method)
                        route.abort()
                tab.route("**/*",local_fixture)
                pinned=lambda href: parse_qs(urlsplit(href).query).get("snapshot")
                saved_link=lambda: tab.get_by_role("link",name="Saved snapshots",exact=True)
                def open_controller():
                    self.assertEqual(tab.goto(root+"?"+urlencode({"snapshot":older})).status,200)
                    tab.get_by_role("link",name="Local controller",exact=True).click()
                    self.assertEqual(pinned(saved_link().get_attribute("href")),[older])
                def submit(device):
                    tab.get_by_label("Management IPs").fill(device)
                    tab.get_by_label("SSH username").fill("fixture-user")
                    tab.get_by_label("SSH password").fill("fixture-password")
                    tab.get_by_role("checkbox",name="I have permission").check()
                    tab.get_by_role("button",name="Collect inventory and LLDP").click()
                try:
                    open_controller()
                    submit("not-an-address")
                    self.assertIn("Enter individual IPv4 addresses",tab.get_by_role("alert").inner_text())
                    self.assertEqual(tab.get_by_label("Management IPs").input_value(),"not-an-address")
                    self.assertEqual(tab.get_by_label("SSH password").input_value(),"")
                    self.assertEqual(calls,[])
                    with self.subTest(stage="validation retry"):
                        self.assertEqual(pinned(saved_link().get_attribute("href")),[older])
                    open_controller()
                    submit("10.0.0.7")
                    refresh=tab.get_by_role("link",name="Refresh status")
                    refresh.wait_for()
                    with self.subTest(stage="manual status refresh"):
                        self.assertEqual(pinned(refresh.get_attribute("href")),[older])
                        refresh.click()
                    release.set()
                    tab.get_by_role("heading",name="Network map").wait_for()
                    self.assertIn("Synthetic controller result",tab.locator("#network-map").inner_text())
                    self.assertEqual(calls,[("10.0.0.7","wlc")])
                    with self.subTest(stage="completed result"):
                        self.assertEqual(pinned(tab.url),[older])
                        self.assertEqual(pinned(saved_link().get_attribute("href")),[older])
                    tab.get_by_role("button",name="Clear results").click()
                    self.assertEqual(tab.locator("#network-map").count(),0)
                    self.assertFalse(blocked)
                    with self.subTest(stage="clear and go back"):
                        self.assertEqual(pinned(saved_link().get_attribute("href")),[older])
                        saved_link().click()
                        self.assertEqual(tab.locator('.snapshot-picker select').input_value(),older)
                    with self.subTest(stage="SNMP source switch"):
                        open_controller()
                        tab.get_by_role("link",name="SNMPv3",exact=True).click()
                        test_form={**form(),"addresses":"10.0.0.8"}
                        for field in ("addresses","username","auth","privacy"):
                            tab.locator(f'.net-form [name="{field}"]').fill(test_form[field])
                        tab.get_by_role("checkbox",name="I have permission").check()
                        tab.get_by_role("button",name="Collect inventory and LLDP").click()
                        tab.get_by_role("heading",name="Network map").wait_for()
                        self.assertIn("Synthetic SNMP result",tab.locator("#network-map").inner_text())
                        self.assertEqual(pinned(saved_link().get_attribute("href")),[older])
                        self.assertEqual(calls,[("10.0.0.7","wlc"),("10.0.0.8","snmp")])
                        self.assertFalse(blocked)
                finally:
                    release.set()
                    browser.close()
            self.assertEqual({filename:Path(d,filename).read_bytes() for filename in raw},raw)

    def test_expired_local_map_link_requires_explicit_latest_collection_selection(self):
        from test_toolbox_visual_audit import synthetic_bundle
        snapshot="config-audit-pinned.json"
        def report(identity,label):
            return {"id":identity,"finished":"2026-01-02T00:00:00+00:00","method":"SNMPv3",
                    "devices":[{**example()["devices"][0],"name":label,"neighbors":[]}],"observations":[]}
        previous=report("a"*32,"Synthetic first map")
        latest=report("b"*32,"Synthetic replacement map")
        with tempfile.TemporaryDirectory() as d:
            raw=json.dumps(synthetic_bundle()).encode()
            Path(d,snapshot).write_bytes(raw)
            workspace=Workspace(d)
            with workspace.local_network.lock:
                workspace.local_network.report=previous
            with served(workspace) as root,sync_playwright() as pw:
                browser=audit_browser(pw)
                tab=browser.new_page(viewport={"width":390,"height":844},accept_downloads=True)
                tab.set_default_timeout(5000)
                blocked=[]
                def local_only(route):
                    req=route.request
                    if req.method=="GET" and urlsplit(req.url).netloc==urlsplit(root).netloc:
                        route.continue_()
                    else:
                        blocked.append(req.method)
                        route.abort()
                tab.route("**/*",local_only)
                try:
                    self.assertEqual(tab.goto(root+"local-network?"+urlencode({"snapshot":snapshot})).status,200)
                    original=tab.locator("#local-inventory").get_by_role("link",name="Synthetic first map")
                    old_link=original.get_attribute("href")
                    self.assertEqual(parse_qs(urlsplit(old_link).query)["capture"],[previous["id"]])
                    original.press("Enter")
                    self.assertIn("Synthetic first map",tab.locator("#network-map").inner_text())
                    self.assertTrue(tab.get_by_role("button",name="Clear results").is_visible())
                    with workspace.local_network.lock:
                        workspace.local_network.report=latest
                    tab.reload()
                    self.assertIn("That map is no longer available",tab.get_by_role("alert").inner_text())
                    self.assertEqual(tab.locator("#network-map").count(),0,"Old map URL rendered the replacement")
                    self.assertEqual(tab.get_by_role("button",name="Clear results").count(),0)
                    self.assertEqual(tab.get_by_role("link",name="Download private JSON").count(),0)
                    self.assertNotIn("Synthetic replacement map",tab.content())
                    recovery=tab.get_by_role("link",name="Open latest local collection")
                    self.assertEqual(parse_qs(urlsplit(recovery.get_attribute("href")).query),{"snapshot":[snapshot]})
                    recovery.press("Enter")
                    self.assertIn("Synthetic replacement map",tab.locator("#network-map").inner_text())
                    self.assertTrue(tab.get_by_role("button",name="Clear results").is_visible())
                    with tab.expect_download() as downloaded:
                        tab.get_by_role("link",name="Download private JSON").click()
                    self.assertEqual(json.loads(Path(downloaded.value.path()).read_text()),latest)
                    self.assertEqual(workspace.local_network.state()["report"],latest)
                    with workspace.local_network.lock:
                        workspace.local_network.report=None
                    self.assertEqual(tab.goto(urljoin(root,old_link)).status,200)
                    fallback=tab.get_by_role("link",name="Return to local network")
                    self.assertEqual(parse_qs(urlsplit(fallback.get_attribute("href")).query),{"snapshot":[snapshot]})
                    self.assertEqual(tab.locator("#network-map").count(),0)
                    self.assertFalse(blocked)
                finally:
                    browser.close()
            self.assertEqual(Path(d,snapshot).read_bytes(),raw)
