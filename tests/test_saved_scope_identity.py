"""Saved scope IDs must not create confident placement or break offline views."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from aruba_central.architecture_report import architecture_report
from aruba_central.bulk_review import source_recipient_evidence
from aruba_central.consolidation import placement_evidence, placement_index, profile_recommendations, scope_memberships
from aruba_central.scope_topology import scope_topology, scope_topology_options
from test_consolidation import fixture


class SavedScopeIdentityTests(unittest.TestCase):
    @staticmethod
    def bundle(*extra):
        scopes = [{"id": "1", "kind": "global", "name": "Global"},
                  {"id": "20", "kind": "site", "name": "SYNTHETIC-EAST", "metadata": {"id": 2}},
                  {"id": "30", "kind": "device", "name": "SYNTHETIC-SW", "metadata": {"siteId": 2}},
                  *extra]
        return {"results": {"ACCESS_SWITCH": {"scopes": scopes, "modules": {}}},
                "schema": 1, "kind": "configuration_audit"}

    def test_numeric_scope_aliases_cannot_create_exact_placement_recipients(self):
        for kind in ("site", "group", "collection"):
            with self.subTest(kind=kind):
                entry = self.bundle({"id": 20, "kind": kind, "metadata": {"id": 3}})["results"]["ACCESS_SWITCH"]
                scopes = entry["scopes"]
                destination = [{"scope": "20", "effective": "same", "kind": "site"}]
                self.assertEqual(placement_evidence(scopes, [{"scope": "30"}], {}, destination), [])
                self.assertIsNone(scope_memberships(scopes)["30"]["site"])
                recipients = placement_index(scopes)[3]
                self.assertEqual(recipients["20"], (set(), {"30"}))
                self.assertEqual(recipients[20], (set(), {"30"}))

    def test_reports_collapse_device_aliases_as_ambiguous_without_new_membership(self):
        data = self.bundle({"id": 20, "kind": "site", "name": "SYNTHETIC-WEST", "metadata": {"id": 3}},
                           {"id": 30, "kind": "device", "name": "SYNTHETIC-ALIAS", "metadata": {"siteId": 3}})
        before = deepcopy(data)
        with patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")):
            architecture = architecture_report(data)["functions"][0]
            topology = scope_topology(data, "ACCESS_SWITCH", selected="20")
        self.assertEqual(data, before)
        self.assertEqual(architecture["ambiguous_scopes"], 2)
        self.assertEqual(architecture["scope_counts"], {"global": 1})
        self.assertEqual(architecture["devices"], [{"scope": "30", "name": "30", "identity_state": "ambiguous",
                                                   "membership": dict.fromkeys(("global", "site", "group", "collection"))}])
        self.assertEqual(topology["cohort"], {"scope_state": "ambiguous_scope", "known": [],
                                              "uncertain": [{"id": "30", "name": "30"}]})
        self.assertEqual(len([node for node in topology["nodes"] if node["id"] == "20"]), 1)
        self.assertFalse(topology["safe_to_apply"])
        entry = data["results"]["ACCESS_SWITCH"]
        self.assertEqual(scope_topology_options(entry), [("1", "Global"), ("20", "20"), ("30", "30")])
        for selector in ("30", 30):
            self.assertEqual(source_recipient_evidence(entry, [{"scope": selector, "kind": "device"}]),
                             {"known": [], "unknown": [{"scope": "30", "name": "30"}]})
        entry["scopes"].reverse()
        self.assertEqual(architecture_report(data)["functions"][0], architecture)
        self.assertEqual(scope_topology(data, "ACCESS_SWITCH", selected="20"), topology)

    def test_malformed_scope_ids_are_not_recipients_or_colliding_python_keys(self):
        for invalid in (True, False, None, 20.0, [], {}, -1):
            with self.subTest(invalid=invalid):
                data = self.bundle({"id": invalid, "kind": "device", "name": "INVALID-SYNTHETIC",
                                    "metadata": {"siteId": 2}})
                entry = data["results"]["ACCESS_SWITCH"]
                scopes = entry["scopes"]
                scopes[0]["id"] = 1  # True == 1 in an untyped Python dictionary.
                self.assertEqual(scope_memberships(scopes)["30"]["global"], 1)
                self.assertEqual(list(scope_memberships(scopes)), ["30"])
                _, scope_index, _, recipients = placement_index(scopes)
                self.assertEqual(set(scope_index), {1, "20", "30"})
                self.assertEqual(recipients[1], (set(), {"30"}))
                self.assertEqual(recipients["20"], (set(), {"30"}))
                for selector, kind in ((invalid, "device"), (1, "global")):
                    evidence = source_recipient_evidence(entry, [{"scope": selector, "kind": kind}])
                    self.assertEqual(evidence, {"known": [], "unknown": [
                        {"scope": "30", "name": "SYNTHETIC-SW"}]})
                arch = architecture_report(data)["functions"][0]
                topo = scope_topology(data, "ACCESS_SWITCH", selected="1")
                self.assertEqual(arch["unverified_scope_records"], 1)
                self.assertEqual(topo["unverified_scope_records"], 1)
                self.assertEqual(topo["cohort"]["known"], [])
                self.assertNotIn("INVALID-SYNTHETIC", json.dumps((arch, topo)))
                self.assertFalse(topo["safe_to_apply"])

    def test_malformed_competing_destination_does_not_restore_distinct_site(self):
        data = self.bundle({"id": None, "kind": "site", "metadata": {"id": 2}})
        scopes = data["results"]["ACCESS_SWITCH"]["scopes"]
        self.assertIsNone(scope_memberships(scopes)["30"]["site"])
        function = architecture_report(data)["functions"][0]
        self.assertIsNone(function["devices"][0]["membership"]["site"])
        self.assertEqual(function["unverified_scope_records"], 1)

    def test_zero_site_and_distinct_selector_spelling(self):
        data = self.bundle({"id": 41, "kind": "collection", "metadata": {"id": 8}},
                           {"id": "020", "kind": "site", "metadata": {"id": 3}},
                           {"id": "31", "kind": "device", "metadata": {"siteId": "03"}})
        scopes = data["results"]["ACCESS_SWITCH"]["scopes"]
        members = scope_memberships(scopes)
        self.assertEqual(members["30"]["site"], "20")
        self.assertEqual(members["31"]["site"], "020")
        site = scopes[1]
        site["id"] = 0
        site["metadata"]["collectionId"] = 8
        self.assertEqual(scope_memberships(scopes)["30"],
                         {"global": "1", "site": 0, "group": None, "collection": 41})
        for sid, device in (("0", "30"), ("020", "31"), ("41", "30")):
            graph = scope_topology(data, "ACCESS_SWITCH", selected=sid)
            self.assertEqual([row["id"] for row in graph["cohort"]["known"]], [device])

    def test_consolidation_advice_excludes_only_ambiguous_or_mismatched_source(self):
        for situation in ("scope alias", "observation alias", "both", "wrong recorded kind", "wrong raw selector"):
            with self.subTest(situation=situation):
                data = fixture()
                entry = data["results"]["ACCESS_SWITCH"]
                source = next(scope for scope in entry["scopes"] if scope["id"] == "3")
                records = entry["modules"]["layer2-vlan"]["scope_results"]
                record = next(item for item in records if item["scope"] == "3")
                if situation in ("scope alias", "both"):
                    entry["scopes"].append({**deepcopy(source), "id": 3, "name": "SYNTHETIC-ALIAS"})
                if situation in ("observation alias", "both"):
                    records.append({**deepcopy(record), "scope": 3})
                if situation == "wrong recorded kind":
                    record["scope_kind"] = "site"
                if situation == "wrong raw selector":
                    record["scope"] = 3
                report = profile_recommendations(data)
                used = {str(item["scope"]) for row in report if row["module"] == "layer2-vlan" for item in row["sources"]}
                self.assertIn("4", used)
                self.assertNotIn("3", used)
                self.assertTrue(all(not row["safe_to_apply"] for row in report))

    def test_unknown_placement_source_or_destination_is_order_independent(self):
        scopes = self.bundle()["results"]["ACCESS_SWITCH"]["scopes"]
        valid = {"scope": "20", "effective": "same", "kind": "site"}
        exact = placement_evidence(scopes, [{"scope": "30"}], {}, [valid])
        self.assertEqual(exact[0]["membership_status"], "exact_observed_recipient_set")
        for missing in ("deleted", None, [], {}, True):
            with self.subTest(missing=missing):
                unknown_source = {"scope": missing}
                known_source = {"scope": "30"}
                unknown_ref = {**valid, "scope": missing}
                for sources in ([known_source, unknown_source], [unknown_source, known_source]):
                    for destinations in ([valid, unknown_ref], [unknown_ref, valid]):
                        report = placement_evidence(scopes, sources, {}, destinations)
                        self.assertEqual(len(report), 1)
                        self.assertEqual(report[0]["membership_status"], "additional_or_unknown_recipients")
                        self.assertEqual(report[0]["unknown_membership"], [
                            {"scope": "30", "name": "SYNTHETIC-SW"}])

    def test_workspace_and_download_keep_healthy_evidence_without_invalid_selectors(self):
        from io import BytesIO
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from zipfile import ZipFile

        from aruba_central.config_app import Workspace
        from aruba_central.private_xlsx import architecture_xlsx

        data = self.bundle(*({"id": value, "kind": "device", "name": "INVALID-SYNTHETIC"}
                             for value in (True, None, [], {})))
        data["results"]["ACCESS_SWITCH"]["scopes"][0]["id"] = 1
        with TemporaryDirectory() as directory:
            name = "config-audit-synthetic.json"
            path = Path(directory) / name
            saved_bytes = json.dumps(data).encode()
            path.write_bytes(saved_bytes)
            with patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")):
                workspace = Workspace(directory)
                loaded = workspace.reviewed_snapshot(name)
                inventory = workspace.assessment({"snapshot": name, "mode": "architecture"})
                topology = workspace.scopes({"snapshot": name, "mode": "topology", "selected": "1"})
                report = architecture_report(loaded)
                with ZipFile(BytesIO(architecture_xlsx(report))) as workbook:
                    pages = [workbook.read(n).decode() for n in workbook.namelist() if n.startswith("xl/worksheets/")]
            self.assertEqual(path.read_bytes(), saved_bytes)
        for output in (inventory, topology, *pages):
            self.assertNotIn("INVALID-SYNTHETIC", output)
        self.assertIn("Unverified scope records: 4", inventory)
        self.assertIn("Unverified scope records: 4", topology)
        self.assertIn('<option value="1" selected>Global</option>', topology)
        self.assertIn("SYNTHETIC-SW", inventory)
        self.assertIn("SYNTHETIC-SW", topology)
        self.assertIn("Unverified scope records: ACCESS_SWITCH", pages[0])
