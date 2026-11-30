import unittest
from aruba_central.practical_review_view import command, qualified_device_choices, powershell_literal
from test_configuration_history import snapshot


class PracticalReviewTests(unittest.TestCase):
    def test_command_exact_scope_and_literal_paths(self):
        cmd = command("C:/A's `$(test)", "capture.json", "device", "ACCESS_SWITCH", "3", "layer2-vlan")
        self.assertIn("'C:/A''s `$(test)'", cmd)
        self.assertIn("--scope '3' --module 'layer2-vlan'", cmd)
        self.assertIn("--get-budget 150", cmd)
        self.assertIn("--operational", cmd)
        self.assertNotIn("--operational", command("local", "capture.json", "device", "CAMPUS_AP", "3", "roles"))
        self.assertIn("--pick-client", command("local", "capture.json", "client", "ACCESS_SWITCH", "3"))
        self.assertIn("--preview $preview", command("local", "capture.json", "migration"))
        self.assertNotIn("--apply", cmd)
    def test_choices_exclude_duplicate_and_invalid_scopes(self):
        bundle = snapshot()
        self.assertEqual(len(qualified_device_choices(bundle)["ACCESS_SWITCH"]), 3)
        scopes = bundle["results"]["ACCESS_SWITCH"]["scopes"]
        scopes.append(dict(scopes[2]))
        self.assertNotIn("3", dict(qualified_device_choices(bundle)["ACCESS_SWITCH"]))
    def test_guided_page_requires_selection(self):
        import json
        import tempfile
        from pathlib import Path
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(snapshot()))
            w = Workspace(directory)
            base = {"snapshot": name, "mode": "practical"}
            self.assertIn("Select the required captured context", w.scopes(base))
            html = w.scopes({**base, "persona": "ACCESS_SWITCH", "scope": "3", "module": "layer2-vlan"})
            self.assertIn("Run bounded review locally", html)
            self.assertIn("--get-budget 150", html)
            with self.assertRaises(ValueError):
                w.scopes({**base, "persona": "ACCESS_SWITCH", "scope": "999"})
