"""Saved replacement CLI exercised with two private, fictional snapshots."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_consolidation import fixture


PERSONA = "ACCESS_SWITCH"
ROOT = Path(__file__).resolve().parents[1]
CONFIRM = "--confirm-same-tenant"


def captures():
    first = fixture()
    first.update(region="sample", captured_at="2026-03-15T10:00:00+00:00")
    entry = first["results"][PERSONA]
    for scope in entry["scopes"]:
        if scope["kind"] == "device":
            scope["metadata"] = {"scopeId": scope["id"], "serial": "MOCK-" + scope["id"]}
    first["inventory"] = [{"inventory": deepcopy(s["metadata"])} for s in entry["scopes"] if s["kind"] == "device"]
    first["results"][PERSONA]["modules"] = {"layer2-vlan": entry["modules"]["layer2-vlan"]}
    for row in entry["modules"]["layer2-vlan"]["scope_results"]:
        for side in ("effective_view", "local_view"):
            if row[side]["status"] == "list_parsed":
                row[side]["count_confirmed"] = True
    second = deepcopy(first)
    second["captured_at"] = "2026-03-15T10:20:00+00:00"
    scope = second["results"][PERSONA]["scopes"][2]
    scope.update(name="Replacement switch")
    for metadata in (scope["metadata"], second["inventory"][0]["inventory"]):
        metadata["serial"] = "MOCK-REPLACEMENT"
    return first, second


def layer2(bundle):
    return bundle["results"][PERSONA]["modules"]["layer2-vlan"]["scope_results"][2]


class SwitchReplacementTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.old, self.new, self.out = (self.root / f"{n}.json" for n in ("before", "after", "result"))

    def run_cli(self, old, new=None, *, extra=(), output=None, expected=0):
        self.old.write_text(json.dumps(old), encoding="utf-8")
        args = [str(self.old), "--persona", PERSONA]
        if new is not None:
            self.new.write_text(json.dumps(new), encoding="utf-8")
            args += ["--after", str(self.new), "--source", "3", "--target", "3"]
        args += [*extra, "--output", str(output or self.out)]
        originals = {p: p.read_bytes() for p in (self.old, self.new) if p.exists()}
        result = subprocess.run([sys.executable, "-B", "-m", "aruba_central.switch_replacement", *args],
                                cwd=ROOT, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected == 1:
            self.assertIn("Replacement review not written:", result.stderr)
        for path, data in originals.items():
            self.assertEqual(path.read_bytes(), data)
        if expected or output:
            return result
        if os.name == "posix":
            self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        return json.loads(self.out.read_text(encoding="utf-8"))

    def test_lists_only_inventory_bound_native_scopes(self):
        a, _ = captures()
        a["inventory"].append({"inventory": {"scopeID": "3", "serialNumber": "OTHER"}})
        a["results"][PERSONA]["scopes"].append({"id": 5, "kind": "device", "metadata": {"serial": "MOCK-5"}})
        result = self.run_cli(a, extra=("--list-switches",))
        self.assertEqual(result["switches"], [{"id": "4", "name": "Switch B", "serial": "MOCK-4"}])
        self.assertEqual(result["central_api_requests"], 0)

    def test_effective_difference_and_unchanged_local_evidence_are_distinct(self):
        a, b = captures()
        layer2(b)["effective_view"]["profiles"]["10"]["name"] = "SECRET_SETTING_VALUE"
        report = self.run_cli(a, b, extra=(CONFIRM,))
        self.assertEqual(report["continuity"]["common_other_serial_count"], 2)
        self.assertIs(report["continuity"]["same_tenant_verified"], False)
        self.assertIs(report["safe_to_apply"], False)
        row = report["modules"]["layer2-vlan"]
        self.assertEqual(row["local"]["state"], "match")
        self.assertEqual(row["effective"]["state"], "different")
        self.assertEqual(row["effective"]["changes"], [
            {"identity": "10", "status": "changed", "fields": [{"kind": "value_difference", "path": ["name"]}]}])
        self.assertNotIn("SECRET_SETTING_VALUE", self.out.read_text(encoding="utf-8"))
        self.assertEqual(report["modules"]["portchannels"]["effective"]["state"], "unresolved")

    def test_observed_changes_survive_mixed_capture_but_match_does_not(self):
        a, b = captures()
        b["collection_checkpoint"] = {"mixed_capture_times": True}
        layer2(b)["effective_view"]["profiles"]["10"]["name"] = "CHANGED"
        report = self.run_cli(a, b, extra=(CONFIRM,))
        self.assertIs(report["mixed_capture_times"], True)
        row = report["modules"]["layer2-vlan"]
        self.assertEqual(row["local"]["state"], "unresolved")
        self.assertEqual(row["effective"]["state"], "different")
        self.assertIs(row["effective"]["gaps"], True)

    def test_rejects_bad_continuity_chronology_confirmation_and_same_serial(self):
        for case in ("no-other-serial", "no-confirmation", "region", "global", "same-time", "same-serial", "naive-time"):
            with self.subTest(case=case):
                a, b = captures()
                if case == "no-other-serial":
                    for i in (1, 2):
                        b["inventory"][i]["inventory"]["serial"] += "-OTHER"
                if case == "region": b["region"] = "other"
                if case == "global": b["results"][PERSONA]["scopes"][0]["id"] = "99"
                if case == "same-time": b["captured_at"] = a["captured_at"]
                if case == "same-serial":
                    b["inventory"][0]["inventory"]["serial"] = "mock-3"
                    b["results"][PERSONA]["scopes"][2]["metadata"]["serial"] = "mock-3"
                if case == "naive-time": b["captured_at"] = "2026-03-15T10:20:00"
                self.run_cli(a, b, extra=() if case == "no-confirmation" else (CONFIRM,), expected=1)
                self.assertFalse(self.out.exists())

    def test_ambiguous_raw_aliases_do_not_hide_competing_inventory(self):
        for aliases in ({"scopeId":"999","scopeID":3,"serial":"OTHER"},
                        {"scopeId":"999","serial":"OTHER","serialNumber":"mock-replacement"},
                        {"scopeId":3,"serial":"OTHER"}, {"scopeId":"3","serial":"MOCK-REPLACEMENT"}):
            with self.subTest(aliases=aliases):
                a, b = captures()
                b["inventory"].append({"inventory": aliases})
                self.run_cli(a, b, extra=(CONFIRM,), expected=1)
                self.assertFalse(self.out.exists())

    def test_ambiguous_numeric_observation_has_no_false_match(self):
        a, b = captures()
        row = deepcopy(layer2(b))
        row["scope"] = 3
        b["results"][PERSONA]["modules"]["layer2-vlan"]["scope_results"].insert(0, row)
        report = self.run_cli(a, b, extra=(CONFIRM,))
        self.assertEqual(report["modules"]["layer2-vlan"]["effective"]["state"], "unresolved")

    def test_refuses_overwriting_report_or_source(self):
        a, b = captures()
        self.out.write_bytes(b"existing private output")
        for path in (self.old, self.new, self.out):
            with self.subTest(path=path):
                self.run_cli(a, b, extra=(CONFIRM,), output=path, expected=1)
        self.assertEqual(self.out.read_bytes(), b"existing private output")


if __name__ == "__main__":
    unittest.main()
