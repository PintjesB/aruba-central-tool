import json
import tempfile
import unittest
from pathlib import Path
from aruba_central.switch_security_review import switch_security_review, field_observation
from test_consolidation import fixture


class SwitchSecurityReviewTests(unittest.TestCase):
    def fixture(self):
        data = fixture()
        entry = data["results"]["ACCESS_SWITCH"]
        row = next(r for r in entry["modules"]["layer2-vlan"]["scope_results"] if r["scope"] == "3")
        row["local_view"]["profiles"]["10"]["dynamic-arp-inspection"] = {}
        row["effective_view"]["profiles"]["10"]["dynamic-arp-inspection"] = {"enable": False}
        data["keyed_profile_details"] = {"profiles": {"ACCESS_SWITCH": {"3": {"layer2-vlan": {"10": {
            "effective": {"status": "identity_observed", "profile": {"vlan": 10, "dynamic-arp-inspection": {"enable": True}}}}}}}}}
        return data

    def test_literal_states_and_independent_conflict(self):
        data = self.fixture()
        report = switch_security_review(data, "ACCESS_SWITCH", "3")
        row = next(r for r in report["rows"] if r["module"] == "layer2-vlan" and r["identity"] == "10" and r["field"] == "dynamic-arp-inspection")
        self.assertEqual(row["observations"]["local"]["collection"]["state"], "empty_object")
        self.assertEqual(row["observations"]["effective"]["collection"]["value"], {"enable": False})
        self.assertEqual(row["observations"]["effective"]["individual"]["value"], {"enable": True})
        self.assertTrue(row["conflict"])
        self.assertFalse(report["operational_protection_verified"])
        self.assertFalse(report["safe_to_apply"])
        self.assertEqual(field_observation({}, "x"), {"state": "not_returned"})
        self.assertEqual(field_observation({"x": None}, "x"), {"state": "null_returned", "value": None})
        self.assertEqual(field_observation({"x": False}, "x")["state"], "shape_unqualified")
        with self.assertRaises(ValueError):
            switch_security_review(data, "ACCESS_SWITCH", "1")

    def test_workspace_and_filter(self):
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(self.fixture()))
            w = Workspace(directory)
            self.assertIn("Review switch security", w.scopes({"snapshot": name}))
            html = w.scopes({"snapshot": name, "mode": "security", "persona": "ACCESS_SWITCH",
                             "device": "3", "security_state": "conflict"})
            self.assertIn("Exact security setting evidence", html)
            self.assertIn("Individual read conflict", html)
            self.assertIn("False", html)
            self.assertIn("True", html)
            self.assertIn("No operational or security compliance verdict", html)


    def test_anonymous_security_evidence_counts_do_not_export_private_values(self):
        from aruba_central.switch_security_review import anonymous_switch_security_review
        bundle = self.fixture()
        bundle["results"]["ACCESS_SWITCH"]["scopes"][2]["name"] = "PRIVATE-DEVICE"
        result = anonymous_switch_security_review(bundle)
        self.assertEqual(result["switches_reviewed"], 3)
        self.assertEqual(result["conflicting_field_observations"], 1)
        self.assertTrue(any(row["field"] == "dynamic-arp-inspection" and
                            row["state"] == "settings_observed" for row in result["observations"]))
        self.assertNotIn("PRIVATE-DEVICE", json.dumps(result))
        self.assertFalse(result["operational_protection_verified"])

    def test_default_shows_observations_and_conflicts_but_all_remains_available(self):
        from aruba_central.config_app import Workspace
        with tempfile.TemporaryDirectory() as directory:
            name="config-audit-example.json"
            (Path(directory)/name).write_text(json.dumps(self.fixture()))
            workspace=Workspace(directory)
            query={"snapshot":name,"mode":"security","persona":"ACCESS_SWITCH","device":"3"}
            html=workspace.scopes(query)
            all_html=workspace.scopes({**query,"security_state":""})
            self.assertIn('value="all" selected',html)
            self.assertIn("Individual read conflict",html)
            self.assertIn('<details class="security-family-evidence" open>',html)
            self.assertEqual(html.count(">Open profile</a>"),all_html.count(">Open profile</a>"))
            self.assertIn("Data notes", html)
            self.assertIn("A returned object does not establish enabled protection.", html)

