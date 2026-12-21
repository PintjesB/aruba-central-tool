"""Operator-facing comparison of sites in a synthetic saved configuration audit."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_consolidation import fixture
from aruba_central import site_comparison


def pair():
    capture = fixture()
    entry = capture["results"]["ACCESS_SWITCH"]
    entry["scopes"].append({"id": "12", "kind": "site", "name": "Target", "metadata": {"id": 120}})
    for record in entry["modules"]["layer2-vlan"]["scope_results"]:
        for side in ("effective_view", "local_view"):
            if record[side]["status"] == "list_parsed":
                record[side]["count_confirmed"] = True
    copy = deepcopy(next(r for r in entry["modules"]["layer2-vlan"]["scope_results"] if r["scope"] == "2"))
    copy["scope"] = "12"
    entry["modules"]["layer2-vlan"]["scope_results"].append(copy)
    return capture


class SiteComparisonTests(unittest.TestCase):
    def exercise(self, source, *extra):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        input_path = Path(tmp.name) / "capture.json"
        report = Path(tmp.name) / "review.json"
        input_path.write_text(json.dumps(source), encoding="utf-8")
        previous = input_path.read_bytes()
        args = [str(input_path), "--persona", "ACCESS_SWITCH", *extra, "--output", str(report)]
        with patch("aruba_central.central_tool.Central", side_effect=AssertionError("network")):
            code = site_comparison.main(args)
        self.assertEqual(input_path.read_bytes(), previous)
        if code:
            self.assertFalse(report.exists())
            return code, {}
        if os.name == "posix": self.assertEqual(report.stat().st_mode & 0o777, 0o600)
        content = report.read_bytes()
        self.assertNotEqual(site_comparison.main(args), 0)
        self.assertEqual(report.read_bytes(), content)
        return code, json.loads(content)

    def test_scoped_sites_and_validated_comparison(self):
        capture = pair()
        code, sites = self.exercise(capture, "--list-sites")
        self.assertEqual(code, 0)
        self.assertTrue({"2", "12"} <= {r["id"] for r in sites["sites"]})
        for case, expected in (("matching", "match"), ("changed", "different"), ("unproven", "unresolved"),
                               ("mixed", "unresolved"), ("wrong-kind", "unresolved")):
            with self.subTest(case=case):
                bundle = deepcopy(capture)
                target = bundle["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]
                if case == "changed": target["effective_view"]["profiles"]["10"]["name"] = "Changed"
                if case == "unproven": target["effective_view"].pop("count_confirmed")
                if case == "mixed": bundle["collection_checkpoint"] = {"mixed_capture_times": True}
                if case == "wrong-kind": target["scope_kind"] = "device"
                code, report = self.exercise(bundle, "--reference", "2", "--target", "12", "--checks", "vlans")
                self.assertEqual(code, 0)
                self.assertEqual(report["rows"][0]["state"], expected)
                self.assertIs(report["safe_to_apply"], False)
                self.assertEqual(report["central_api_requests"], 0)

    def test_invalid_ids_are_not_selectable_even_if_evidence_agrees(self):
        for sid in (None, True, "", "  ", "not-a-site", "１２", 12):
            with self.subTest(sid=sid):
                data = pair()
                data["results"]["ACCESS_SWITCH"]["scopes"][-1]["id"] = sid
                data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"][-1]["scope"] = sid
                code, sites = self.exercise(data, "--list-sites")
                self.assertEqual(code, 0)
                self.assertNotIn(str(sid), [row["id"] for row in sites["sites"]])
                self.assertNotEqual(self.exercise(data, "--reference", "2", "--target", str(sid), "--checks", "vlans")[0], 0)

    def test_aliases_do_not_hide_duplicate_scope_or_observations(self):
        data = pair()
        site = data["results"]["ACCESS_SWITCH"]["scopes"][-1]
        data["results"]["ACCESS_SWITCH"]["scopes"].extend([deepcopy(site), {**site, "id":12}])
        self.assertNotEqual(self.exercise(data,"--reference","2","--target","12","--checks","vlans")[0],0)
        code, sites = self.exercise(data, "--list-sites")
        self.assertEqual(code,0)
        self.assertNotIn("12",[r["id"] for r in sites["sites"]])
        data = pair()
        observations = data["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
        alternative = deepcopy(observations[-1])
        alternative["scope"] = 12
        alternative["effective_view"]["profiles"]["10"]["name"] = "Conflict"
        for order in ("first", "last"):
            with self.subTest(order=order):
                candidate = deepcopy(data)
                evidence = candidate["results"]["ACCESS_SWITCH"]["modules"]["layer2-vlan"]["scope_results"]
                evidence.insert(0 if order == "first" else len(evidence),alternative)
                code, report = self.exercise(candidate,"--reference","2","--target","12","--checks","vlans")
                self.assertEqual(code,0)
                self.assertEqual(report["rows"][0]["state"],"unresolved")

    def test_device_counts_keep_ambiguous_identity_rows_out_of_site_totals(self):
        for ids, expected, unqualified in (([None], 0, 1), (["50", 50], 0, 2),
                                           (["50","50"], 0, 2), (["50","51"], 2, 0)):
            with self.subTest(ids=ids):
                bundle = pair()
                entry = bundle["results"]["ACCESS_SWITCH"]
                entry["scopes"].extend({"kind": "device", "id": sid, "metadata": {"siteId": 120}} for sid in ids)
                code, report = self.exercise(bundle,"--reference","2","--target","12","--checks","vlans")
                self.assertEqual(code,0)
                self.assertEqual(report["rows"][0]["devices"],expected)
                self.assertEqual(report["unqualified_device_scope_rows"],unqualified)
                self.assertEqual(report["rows"][0]["state"],"match")

    def test_refuses_ambiguous_or_unqualified_scope_and_malformed_capture(self):
        capture = pair()
        for data, target in ((capture,"2"),(capture,"999"),({}, "12"),({**capture,"schema":True},"12")):
            self.assertNotEqual(self.exercise(data,"--reference","2","--target",target,"--checks","vlans")[0],0)
        dup=deepcopy(capture)
        dup["results"]["ACCESS_SWITCH"]["scopes"].append(deepcopy(dup["results"]["ACCESS_SWITCH"]["scopes"][-1]))
        self.assertNotEqual(self.exercise(dup,"--reference","2","--target","12","--checks","vlans")[0],0)
