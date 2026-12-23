"""Tools explain themselves and start from captured choices, not typed IDs."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from aruba_central.config_app import Workspace
from aruba_central.tool_start import choice_field, referenced_start, vlan_rows
from aruba_central.workspace_catalog import NAVIGATION, QUICK_WORKBENCHES, WORKBENCHES
from test_toolbox_visual_audit import synthetic_bundle

NAME = "config-audit-example.json"


def view(profiles, status="list_parsed"):
    return {"status": status, "profiles": profiles}


class ToolStartTests(unittest.TestCase):
    def workspace(self, directory, bundle=None):
        (Path(directory) / NAME).write_text(json.dumps(bundle or synthetic_bundle()))
        return Workspace(directory)

    def test_every_tool_heading_matches_its_name_and_says_what_it_answers(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = self.workspace(directory)
            routes = {"scopes": workspace.scopes, "compare": workspace.comparison, "advanced": workspace.advanced,
                      "library": workspace.library, "assignments": workspace.assignments, "report": workspace.report,
                      "assessment": workspace.assessment, "drift": workspace.drift}
            for route, label, _, purpose, _, params in (*WORKBENCHES, *QUICK_WORKBENCHES):
                if label == "Customer report":  # A printable document with its own cover title.
                    continue
                with self.subTest(label=label):
                    html = routes[route]({"snapshot": NAME, **params})
                    self.assertIn(f"<h1>{label}</h1>", html)
                    self.assertIn(f'<p class="page-lead">{purpose}</p>', html)
        labels = [entry[1] for _, entries in NAVIGATION for entry in entries]
        labels += [entry[1] for entry in (*WORKBENCHES, *QUICK_WORKBENCHES)]
        self.assertEqual(len(labels), len(set(labels)))

    def test_vlan_list_counts_only_readable_devices(self):
        entry = {"scopes": [{"id": "1", "kind": "device"}, {"id": "2", "kind": "device"}, {"id": "3", "kind": "device"},
                            {"id": "9", "kind": "site"}],
                 "modules": {"layer2-vlan": {"scope_results": [
                     {"scope": "1", "effective_view": view({"100": {"name": "Voice"}, "20": {"name": "Staff"}, "bad": {}, "4095": {}})},
                     {"scope": "2", "effective_view": view({"20": {"name": "Users"}})},
                     {"scope": "3", "effective_view": view({"20": {}}, "request_rejected")},
                     {"scope": "9", "effective_view": view({"30": {}})}]}}}
        rows, unread = vlan_rows(entry)
        self.assertEqual(rows, [("20", ["Staff", "Users"], 2), ("100", ["Voice"], 1)])
        self.assertEqual(unread, 1)
        with tempfile.TemporaryDirectory() as directory:
            html = self.workspace(directory).scopes({"snapshot": NAME, "mode": "vlan-lifecycle"})
        self.assertIn("1 device had no readable VLAN list and is not counted.", html)

    def test_picker_keeps_an_unlisted_value_and_falls_back_to_typing(self):
        html = choice_field("identity", "Profile", "gone", [("a", "a")], placeholder="Choose")
        self.assertIn("gone (not in this snapshot view)", html)
        self.assertIn(" selected", html)
        self.assertIn(" required", html)
        self.assertIn("<input", choice_field("identity", "Profile", "", []))
        self.assertIn("<input", choice_field("identity", "Profile", "", [("a", "a")], by_hand=True))
        self.assertNotIn("<script>", choice_field("identity", "Profile", "", [("<script>", "<script>")]))

    def test_impact_starts_with_the_most_used_profiles(self):
        def ref(source, target):
            return {"source_module": "roles", "source": source, "target_module": "layer2-vlan", "target": target}
        html = referenced_start("/x/", NAME, [ref("a", "10"), ref("a", "10"), ref("a", "20"), ref("b", "20"), ref("c", None)])
        self.assertEqual(re.findall(r"<strong>(VLAN \d+)</strong></a></td><td>VLANs</td><td>(\d+)", html), [("VLAN 20", "2"), ("VLAN 10", "1")])

    def test_reloading_a_context_drops_names_it_does_not_contain(self):
        bundle = synthetic_bundle()
        bundle["library"]["modules"]["policies"] = view({"library-policy": {"name": "library-policy"}})
        with tempfile.TemporaryDirectory() as directory:
            workspace = self.workspace(directory, bundle)
            query = {"snapshot": NAME, "workflow": "flow", "persona": "ACCESS_SWITCH", "identity": "library-policy"}
            self.assertNotIn("library-policy", workspace.advanced({**query, "operation": "context"}))
            self.assertIn("library-policy", workspace.advanced({**query, "edit": "1"}))
            matrix = workspace.scopes({"snapshot": NAME, "mode": "prospective", "operation": "context", "device": "missing"})
            self.assertNotIn("missing", matrix.split("<main", 1)[1].split("</form>", 1)[0])

    def test_single_assignment_reload_never_opens_the_review(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = self.workspace(directory)
            html = workspace.assignments({"snapshot": NAME, "mode": "plan", "persona": "ACCESS_SWITCH", "module": "roles",
                                          "identity": "not-a-role", "scope_ids": "6", "operation": "context"})
            self.assertIn("Choose a profile and where it should apply", html)
            self.assertNotIn("not-a-role", html.split("<main", 1)[1])


if __name__ == "__main__":
    unittest.main()
