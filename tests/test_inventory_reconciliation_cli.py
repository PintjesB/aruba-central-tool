"""Offline-only acceptance for reconciling a customer CSV with a saved snapshot."""
import contextlib
import csv
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aruba_central.central_tool import main


def capture():
    return {"schema": 1, "kind": "configuration_audit", "inventory": [
        {"inventory": {"serialNumber": "DEMO-1", "deviceName": "Switch A", "siteId": 2, "model": "CX"}},
        {"inventory": {"serial": "DEMO-2", "deviceName": "Spare"}}],
        "results": {"SWITCH": {"scopes": [{"id": "2", "kind": "site", "name": "Office"}]}}}


class CompareInventoryCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.snapshot = self.directory / "capture.json"
        self.snapshot.write_text(json.dumps(capture()), encoding="utf-8")
        self.assets = self.directory / "assets.csv"
        self.out = self.directory / "report.csv"

    def run_cli(self, value):
        self.assets.write_bytes(value.encode("utf-8"))
        args = ["app", "compare-inventory", str(self.snapshot), str(self.assets), "--output", str(self.out)]
        with patch("sys.argv", args), patch("aruba_central.central_tool.Central", side_effect=AssertionError("network")), \
             contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()):
            return main(), stdout.getvalue()

    def rows(self):
        with self.out.open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_reads_only_and_refuses_existing_destination(self):
        value = "\ufeffserial_number,name,site,model\ndemo-1,Switch A,Office,CX\nNOT-CAPTURED,=Demo,,\n"
        original = self.snapshot.read_bytes()
        code, stdout = self.run_cli(value)
        self.assertEqual(code, 0)
        self.assertNotIn("DEMO-1", stdout)
        self.assertEqual(self.snapshot.read_bytes(), original)
        self.assertEqual(self.assets.read_bytes(), value.encode())
        found = {row["Result"]: row for row in self.rows()}
        self.assertEqual(set(found), {"match","asset_only","captured_only"})
        self.assertEqual(found["asset_only"]["Asset name"], "'=Demo")
        if os.name == "posix": self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        previous = self.out.read_bytes()
        self.assertNotEqual(self.run_cli("serial\nDEMO-2")[0], 0)
        self.assertEqual(self.out.read_bytes(), previous)

    def test_mismatch_unavailable_duplicate_and_ambiguous_evidence(self):
        data = capture()
        data["inventory"] += [{"inventory":{"serial":"DUP","deviceName":"X"}}] * 2
        data["inventory"] += [{"inventory":{"serial":"CONFLICT","serialNumber":"OTHER"}}]
        self.snapshot.write_text(json.dumps(data))
        text = "serial,name,model\nDEMO-1,Changed,CX\nDEMO-2,Spare,M\nDUP,,\nEXCEL,,\nexcel,,"
        self.assertEqual(self.run_cli(text)[0], 0)
        found = self.rows()
        self.assertEqual([r["Result"] for r in found].count("duplicate_serial"), 2)
        lookup = {r["Result"]:r for r in found}
        self.assertIn("model: unavailable", lookup["unresolved"]["Review"])
        self.assertIn("name: different", lookup["different"]["Review"])
        self.assertIn("captured_serial_unknown",lookup)

    def test_conflicting_site_mapping_never_restores_a_clean_match(self):
        for i, names in enumerate((("North", "South"), ("Office", "South"), ("Office", ""))):
            with self.subTest(names=names):
                self.out = self.directory / f"ambiguous-{i}.csv"
                data = capture()
                data["inventory"][0]["inventory"]["siteName"] = "Office"
                data["results"]["SWITCH"]["scopes"] = [
                    {"id": sid, "kind": "site", "name": label, "metadata": {"id": 2}}
                    for sid, label in zip(("site-A", "site-B"), names)
                ]
                self.snapshot.write_text(json.dumps(data))
                self.assertEqual(self.run_cli("serial,site\nDEMO-1,Office")[0], 0)
                hit = next(row for row in self.rows() if row["Asset serial"] == "DEMO-1")
                self.assertEqual(hit["Result"], "unresolved")
                self.assertIn("site: unavailable", hit["Review"])
                self.out.unlink()

    def test_duplicate_scope_id_is_unresolved_but_direct_only_site_is_valid(self):
        for i, (scopes, expected) in enumerate((
                ([{"id": "2", "kind": "site", "name": name} for name in ("North", "South")], "unresolved"),
                ([], "match"),
                ([{"id": "2", "kind": "site", "name": "Office"}], "match"))):
            with self.subTest(scopes=scopes):
                self.out = self.directory / f"source-{i}.csv"
                data = capture()
                data["inventory"][0]["inventory"]["siteName"] = "Office"
                data["results"]["SWITCH"]["scopes"] = scopes
                self.snapshot.write_text(json.dumps(data))
                original = self.snapshot.read_bytes()
                self.assertEqual(self.run_cli("serial,site\nDEMO-1,Office")[0], 0)
                hit = next(row for row in self.rows() if row["Asset serial"] == "DEMO-1")
                self.assertEqual(hit["Result"], expected)
                self.assertEqual(self.snapshot.read_bytes(), original)

    def test_invalid_inputs_leave_no_output(self):
        for value in ("", "serial,name\n", "name\nSwitch", "serial,name\nONE", "serial,serial\nX,X",
                      "serial,name\nA,\0demo", "serial\n"+"x"*(128*1024)):
            with self.subTest(value=value[:32]):
                self.assertNotEqual(self.run_cli(value)[0], 0)
                self.assertFalse(self.out.exists())
        for data in ({}, {"kind":"configuration_audit","schema":1,"results":{}},
                     {**capture(),"inventory":"unreadable"}, {**capture(),"results":{"SWITCH":{}}},
                     {**capture(),"schema":True}):
            with self.subTest(keys=list(data)):
                self.snapshot.write_text(json.dumps(data))
                self.assertNotEqual(self.run_cli("serial\nDEMO-1")[0], 0)
                self.assertFalse(self.out.exists())
