"""The launch screen describes only evidence actually present in this workspace."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aruba_central.config_app import Workspace
from aruba_central.local_network_view import example, render_network
from test_consolidation import fixture


class AuditWorkspaceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Workspace(directory.name)
        self.capture = Path(directory.name) / "config-audit-campus.json"

    def test_empty_launch_has_direct_local_and_offline_routes_without_credentials(self):
        html = self.workspace.home().split("<main ", 1)[1].split("</main>", 1)[0]
        self.assertIn('aria-label="Audit source"', html)
        self.assertLess(html.index("local-network?method=ssh&amp;platform=wlc"), html.index('name="client_id"'))
        self.assertIn("local-network?example=1", html)
        self.assertIn("config-audit-*.json", html)
        self.assertNotIn("customer-assessment-xlsx", html)

    def test_incomplete_capture_keeps_counts_and_recovery_not_broken_shortcuts(self):
        bundle = fixture()
        bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][0].pop("effective_view")
        self.capture.write_text(json.dumps(bundle), encoding="utf-8")
        summary = self.workspace.snapshot_overview(self.capture.name)
        self.assertFalse(summary["findings_available"])
        html = self.workspace.home().split("<main ", 1)[1].split("</main>", 1)[0]
        self.assertIn(f'{summary["qualified_count"]} of {summary["coverage_count"]} module reads', html)
        self.assertIn("Detailed review unavailable", html)
        self.assertIn('href="#snapshot-collection"', html)
        self.assertNotIn('metric-link', html)
        self.assertNotIn("assessment?snapshot=", html)
        self.assertNotIn('class="dashboard-tasks"', html)
        self.assertNotIn("data-tool-launcher", html)

    def test_no_module_reads_is_not_clean_coverage(self):
        self.capture.write_text(json.dumps(dict(fixture(), results={})), encoding="utf-8")
        html = self.workspace.home()
        self.assertIn("No module reads recorded", html)
        self.assertNotIn("0 incomplete or unavailable", html)

    def test_controller_entry_does_not_retarget_previous_switches(self):
        self.workspace.local_network.report = dict(example(), id="local", method="SNMPv3", finished="test")
        with patch("aruba_central.local_ssh.available", return_value=True):
            html = render_network(self.workspace, {"method": "ssh", "platform": "wlc"})
        self.assertIn("Previous local result", html)
        self.assertEqual(html.split("<textarea", 1)[1].split(">", 1)[1].split("</textarea>", 1)[0], "")
        self.assertIn('value="wlc" selected', html)

    def test_sidebar_and_palette_only_offer_reachable_tools_on_legacy_data(self):
        bundle = fixture()
        bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][0].pop("effective_view")
        self.capture.write_text(json.dumps(bundle), encoding="utf-8")
        for html in (self.workspace.home(), render_network(self.workspace, {"snapshot": self.capture.name})):
            self.assertIn('data-nav="Local network"', html)
            self.assertIn('data-nav="Overview"', html)
            for label in ("Configuration assessment", "Find devices and profiles", "Configuration field search"):
                self.assertNotIn(f'data-nav="{label}"', html)

    def test_platform_only_change_cannot_retarget_previous_switches(self):
        self.workspace.local_network.report = dict(example(), id="local", method="SSH", platform="cx", finished="test")
        with patch("aruba_central.local_ssh.available", return_value=True):
            html = render_network(self.workspace, {"platform": "wlc"})
        self.assertIn("Previous local result", html)
        self.assertEqual(html.split("<textarea", 1)[1].split(">", 1)[1].split("</textarea>", 1)[0], "")

    def test_local_deep_link_never_borrows_a_different_tabs_capture(self):
        bundle = fixture()
        other = self.capture.with_name("config-audit-other.json")
        other.write_text(json.dumps(bundle), encoding="utf-8")
        bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][0].pop("effective_view")
        self.capture.write_text(json.dumps(bundle), encoding="utf-8")
        context = {"snapshot": self.capture.name, "method": "ssh", "platform": "wlc"}
        for step in ("cold", "other tab"):
            with self.subTest(step=step):
                if step != "cold":
                    self.workspace.home({"snapshot": self.capture.name})
                    self.workspace.home({"snapshot": other.name})
                html = render_network(self.workspace, context)
                self.assertNotIn('data-nav="Configuration assessment"', html)
                self.assertIn("method=snmp&amp;snapshot=config-audit-campus.json", html)
                self.assertIn("example=1&amp;snapshot=config-audit-campus.json", html)
                self.assertIn("?snapshot=config-audit-campus.json#saved-snapshots", html)
