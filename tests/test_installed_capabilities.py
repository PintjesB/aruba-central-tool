"""The installed capabilities command is exact about availability, and never collects."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SECRET = "MOCK_DO_NOT_READ_OR_PRINT_INSTALLATION_SECRET"
GUARD = """
import runpy, sys
from unittest.mock import patch
def deny_socket(event, args):
    if event.startswith("socket."):
        raise AssertionError("Unexpected socket activity from capability inventory.")
sys.addaudithook(deny_socket)
sys.argv[0] = "aruba_central"
with patch("aruba_central.central_tool.Central", side_effect=AssertionError("Unexpected Central client.")):
    runpy.run_module("aruba_central", run_name="__main__")
"""


def cli(*args):
    return subprocess.run([sys.executable, "-B", "-S", "-c", GUARD, *args], cwd=ROOT, timeout=8,
                          capture_output=True, text=True, env={**os.environ, "CENTRAL_CLIENT_SECRET": SECRET})


class InstalledCapabilityTests(unittest.TestCase):
    def report(self):
        result = cli("capabilities")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(SECRET, result.stdout)
        self.assertNotIn(str(ROOT), result.stdout)
        return json.loads(result.stdout)

    def test_inventory_runs_without_transport_and_uses_actual_registries(self):
        data = self.report()
        from aruba_central.central_tool import build_cli
        from aruba_central.workspace_catalog import NAVIGATION, QUICK_WORKBENCHES, WORKBENCHES

        _, commands = build_cli()
        self.assertEqual({row["name"] for row in data["commands"]}, set(commands.choices))
        self.assertEqual(data["workspace_catalog"]["navigation_entries"],
                         sum(len(entries) for _, entries in NAVIGATION))
        self.assertEqual(data["workspace_catalog"]["workbenches"], len(WORKBENCHES))
        self.assertEqual(data["workspace_catalog"]["quick_workbenches"], len(QUICK_WORKBENCHES))
        self.assertEqual(data["workspace_catalog"]["navigation_labels"],
                         [entry[1] for _, entries in NAVIGATION for entry in entries])
        self.assertEqual(data["workspace_catalog"]["workbench_labels"], [entry[1] for entry in WORKBENCHES])
        self.assertEqual(data["workspace_catalog"]["quick_workbench_labels"],
                         [entry[1] for entry in QUICK_WORKBENCHES])
        self.assertEqual(data["kind"], "installed_toolbox_capabilities")
        self.assertFalse(data["live_environment_verified"])
        self.assertFalse(data["production_write_authorized"])
        self.assertEqual(data["central_api_requests"], 0)

    def test_saved_dependency_input_is_not_mislabeled_as_offline(self):
        commands = {row["name"]: row for row in self.report()["commands"]}
        for name in ("compare-inventory", "report", "review-audit", "review-config", "capabilities"):
            self.assertEqual(commands[name]["mode"], "offline")
        for name in ("dependencies", "config-audit", "inventory", "scan", "scan-all", "audit"):
            self.assertEqual(commands[name]["mode"], "live_read_required")
        self.assertEqual(commands["app"]["mode"], "offline_with_optional_live_reads")
        self.assertFalse(commands["app"]["live_verified_by_this_report"])

    def test_command_aliases_are_grouped_and_unknown_mode_is_not_offline(self):
        from aruba_central.capability_inventory import command_contracts
        choices = argparse.ArgumentParser().add_subparsers(dest="command")
        choices.add_parser("review", aliases=["legacy-review"]).set_defaults(capability_mode="offline")
        choices.add_parser("new-unclassified").set_defaults(capability_mode="misleading_value")
        rows = {row["name"]: row for row in command_contracts(choices.choices)}
        self.assertEqual(set(rows), {"review", "new-unclassified"})
        self.assertEqual(rows["review"]["aliases"], ["legacy-review"])
        self.assertEqual(rows["new-unclassified"]["mode"], "unknown")
        self.assertFalse(rows["new-unclassified"]["live_verified_by_this_report"])

    def test_branch_record_is_pinned_and_presence_does_not_assert_live_coverage(self):
        data = self.report()
        sidecars = {row["module"]: row for row in data["selected_module_entrypoints"]}
        for short in ("site_comparison", "switch_replacement", "coverage_diagnostics"):
            row = sidecars["aruba_central." + short]
            self.assertTrue(row["package_module_present"])
            self.assertEqual(row["mode"], "offline")
            self.assertFalse(row["live_verified_by_this_report"])
        self.assertEqual(sidecars["aruba_central.vlan_change"]["mode"], "restricted_lab_only")
        branch = data["branch_comparison"]
        self.assertEqual(branch["main_reference"], "435b7cb67679367ac0661cc906712ddda041f14e")
        self.assertEqual(branch["qualification_reference"], "95e1829ee3e818bd36129798045c96951ea06974")
        for row in branch["qualification_only_at_these_refs"]:
            self.assertFalse(row["present_at_main_reference"])
            self.assertTrue(row["present_at_qualification_reference"])
            self.assertEqual(row["package_modules_present_now"],
                             all(importlib.util.find_spec(m) is not None for m in row["modules"]))
            self.assertFalse(row["live_verified_by_this_report"])
        self.assertEqual({row["id"] for row in branch["qualification_only_at_these_refs"]},
                         {"network_twin_workspace", "operations_workspace"})

    def test_private_export_is_exclusive_and_equivalent_to_stdout(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "private-capabilities.json"
            result = cli("capabilities", "--output", str(path))
            self.assertEqual(result.returncode, 0, result.stderr)
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            initial = path.read_bytes()
            self.assertEqual(json.loads(initial), self.report())
            self.assertEqual(cli("capabilities", "--output", str(path)).returncode, 1)
            self.assertEqual(path.read_bytes(), initial)
