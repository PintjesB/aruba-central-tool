import html
import json
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from aruba_central.config_app import Workspace
from test_group_review import group_fixture


def export_query(page):
    match = re.search(r'href="([^"]+)">Export private review JSON</a>', page)
    if not match:
        raise AssertionError("Missing export link")
    return {key: values[-1] for key, values in parse_qs(urlsplit(html.unescape(match.group(1))).query).items()}


def payload(page):
    return json.loads(html.unescape(re.search(r'data-private-report="([^"]+)"', page).group(1)))


class ManagementReviewExportTests(unittest.TestCase):
    def test_assignment_report_is_bound_to_selection_and_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            path = Path(directory) / name
            bundle = group_fixture()
            path.write_text(json.dumps(bundle))
            w = Workspace(directory)
            query = {"snapshot": name, "mode": "plan", "persona": "ACCESS_SWITCH",
                     "module": "layer2-vlan", "identity": "30", "scope_ids": "7,6"}
            request = export_query(w.assignments(query))
            exported = payload(w.assignments(request))
            self.assertEqual(exported["kind"], "library-assignment-review")
            self.assertEqual(exported["selection"]["scope_ids"], "6,7")
            self.assertFalse(exported["safe_to_apply"])
            self.assertFalse(exported["complete"])
            self.assertEqual(exported["central_api_requests"], 0)
            self.assertIn("dependencies", exported["report"])
            with self.assertRaises(ValueError):
                w.assignments({**request, "scope_ids": "6"})
            with self.assertRaises(ValueError):
                w.assignments({**request, "binding": "invalid"})
            path.write_text(json.dumps(bundle) + "\n")
            with self.assertRaises(ValueError):
                w.assignments(request)

    def test_group_report_preserves_review_and_rejects_changed_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(group_fixture()))
            w = Workspace(directory)
            query = {"snapshot": name, "mode": "groups", "persona": "ACCESS_SWITCH",
                     "group": "7", "device": "3", "proposed_name": "Source"}
            request = export_query(w.scopes(query))
            exported = payload(w.scopes(request))
            self.assertEqual(exported["kind"], "device-group-review")
            self.assertEqual(exported["report"]["movement"]["source"], "6")
            self.assertTrue(exported["report"]["rename"]["conflicts"])
            self.assertFalse(exported["safe_to_apply"])
            with self.assertRaises(ValueError):
                w.scopes({**request, "proposed_name": "Other"})
            with self.assertRaises(ValueError):
                w.scopes({**request, "group": "6"})
