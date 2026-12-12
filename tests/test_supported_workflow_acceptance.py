"""Offline functional entry-point acceptance with partial Central data."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
from urllib.request import urlopen

from aruba_central.config_app import Workspace
from aruba_central.workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
from test_toolbox_visual_audit import synthetic_bundle
from test_management_workbench_browser import served
from test_switch_security_review import SwitchSecurityReviewTests


def catalog_entries():
    return [entry for _, group in NAVIGATION for entry in group] + list(WORKBENCHES) + list(QUICK_WORKBENCHES)


class SupportedWorkflowAcceptanceTests(unittest.TestCase):
    def test_all_catalogued_workflows_open_offline_with_partial_capture(self):
        bundle = synthetic_bundle()
        entry = bundle["results"]["ACCESS_SWITCH"]
        # Keep positive observations while simulating unsuccessful optional reads.
        for module in entry["modules"].values():
            for record in module["scope_results"]:
                if record["scope"] == "5":
                    record["effective_view"] = {"status": "request_rejected", "http_error": 403,
                                                "profiles": {}, "count_confirmed": False}
        from aruba_central.api_coverage import ReadCoverage
        bundle["api_read_coverage"] = ReadCoverage(None).report()
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            snapshot = Path(directory) / name
            snapshot.write_text(json.dumps(bundle), encoding="utf-8")
            before = snapshot.read_bytes()
            with patch("aruba_central.central_tool.Central._request",
                       side_effect=AssertionError("Saved-capture route must not call Central")) as request:
                with served(Workspace(directory)) as address:
                    for route, label, _, _, _, params in catalog_entries():
                        with self.subTest(tool=label):
                            target = address + ("report" if route == "find" else route)
                            with urlopen(target + "?" + urlencode({"snapshot": name, **params}), timeout=20) as response:
                                self.assertEqual(response.status, 200)
                                self.assertEqual(response.headers.get("Cache-Control"), "no-store")
                                html = response.read().decode("utf-8")
                                self.assertIn("<h1", html)
                                self.assertNotIn("<h1>Invalid request</h1>", html)
                request.assert_not_called()
            self.assertEqual(snapshot.read_bytes(), before)

    def test_all_observations_filter_is_available_via_http(self):
        bundle = SwitchSecurityReviewTests().fixture()
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(bundle), encoding="utf-8")
            params = {"snapshot": name, "mode": "security", "persona": "ACCESS_SWITCH", "device": "3"}
            with served(Workspace(directory)) as address:
                def get(**extra):
                    with urlopen(address + "scopes?" + urlencode({**params, **extra}), timeout=20) as response:
                        return response.read().decode("utf-8")
                useful = get()
                all_rows = get(security_state="all")
                self.assertIn('value="all" selected', all_rows)
                self.assertLess(useful.count(">Open profile</a>"), all_rows.count(">Open profile</a>"))
                self.assertIn("Individual read conflict", useful)
