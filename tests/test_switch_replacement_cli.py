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
                for body in row[side]["profiles"].values():
                    body["enable"] = True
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

    def test_keyed_vlan_by_id_closes_only_its_own_side_and_detects_a_change(self):
        a, b = captures()
        for bundle, enable in ((a, True), (b, False)):
            layer2(bundle)["effective_view"]["profiles"]["10"].pop("enable")
            raw = {"vlan": 10, "enable": enable}
            bundle["vlan_instance_details"] = {PERSONA: {"3": {"10": {
                "effective": {"status": "observed", "profile": raw, "raw": raw},
            }}}}
        changed = self.run_cli(a, b, extra=(CONFIRM,))["modules"]["layer2-vlan"]
        self.assertEqual(changed["effective"]["state"], "different")
        self.assertFalse(changed["effective"]["gaps"])
        self.assertEqual(changed["effective"]["changes"], [
            {"identity": "10", "status": "changed", "fields": [{"kind": "value_difference", "path": ["enable"]}]}])
        self.assertEqual(changed["local"]["state"], "match")

    def test_incomplete_or_contradictory_vlan_instance_evidence_is_not_a_match(self):
        for case in ("missing", "rejected", "wrong-identity", "contradicts", "counted-absent"):
            with self.subTest(case=case):
                a, b = captures()
                layer2(b)["effective_view"]["profiles"]["10"].pop("enable")
                if case != "missing":
                    raw = {"vlan": 11 if case == "wrong-identity" else 10, "enable": True}
                    detail = {"status": "observed", "profile": raw, "raw": raw}
                    if case == "contradicts": raw["name"] = "Source conflict"
                    if case == "rejected": detail = {"status": "request_rejected", "http_error": 403}
                    if case == "counted-absent":
                        layer2(b)["effective_view"]["profiles"].pop("10")
                    b["vlan_instance_details"] = {PERSONA: {"3": {"10": {"effective": detail}}}}
                data = self.run_cli(a, b, extra=(CONFIRM,))
                self.out.unlink()
                row = data["modules"]["layer2-vlan"]
                self.assertEqual(row["local"]["state"], "match")
                self.assertEqual(row["effective"]["state"], "unresolved")
                self.assertTrue(row["effective"]["gaps"])

    def test_competing_scope_metadata_or_conflicting_persona_is_unselectable(self):
        for case in ("function", "scope-metadata"):
            with self.subTest(case=case):
                a, b = captures()
                scopes = b["results"][PERSONA]["scopes"]
                if case == "function":
                    scopes[2]["metadata"]["deviceFunction"] = "CAMPUS_AP"
                    b["inventory"][0]["inventory"]["deviceFunction"] = "CAMPUS_AP"
                else:
                    scopes[3]["metadata"]["scopeId"] = 3
                self.run_cli(a, b, extra=(CONFIRM,), expected=1)
                self.assertFalse(self.out.exists())

    def test_does_not_export_malformed_scope_name_or_status_object(self):
        a, b = captures()
        b["results"][PERSONA]["scopes"][2]["name"] = {"raw": "DO_NOT_EXPORT"}
        layer2(b)["local_view"]["status"] = {"raw": "DO_NOT_EXPORT"}
        report = self.run_cli(a, b, extra=(CONFIRM,))
        self.assertEqual(report["replacement"]["name"], "3")
        self.assertEqual(report["modules"]["layer2-vlan"]["local"]["state"], "unresolved")
        self.assertNotIn("DO_NOT_EXPORT", self.out.read_text(encoding="utf-8"))

    def test_vlan_source_annotation_binds_local_scope_and_effective_function(self):
        for case, scope, function, side, inherited, verdict in (
            ("native local", 3, PERSONA, "local", False, "match"),
            ("wrong local scope", 4, PERSONA, "local", False, "unresolved"),
            ("wrong local function", 3, "CAMPUS_AP", "local", False, "unresolved"),
            ("wrong effective local scope", 4, PERSONA, "effective", False, "unresolved"),
            ("right inherited effective scope", 1, PERSONA, "effective", True, "match"),
            ("wrong inherited function", 1, "CAMPUS_AP", "effective", True, "unresolved"),
        ):
            with self.subTest(case=case):
                a, b = captures()
                layer2(b)[side + "_view"]["profiles"]["10"].pop("enable")
                profile = {"vlan": 10, "enable": True}
                raw = {**profile, "@": {"aruba-annotation:object_type": "LOCAL",
                       "aruba-annotation:inherited": inherited, "aruba-annotation:scope_id": scope,
                       "aruba-annotation:device_function": function}}
                b["vlan_instance_details"] = {PERSONA: {"3": {"10": {
                    side: {"status": "observed", "profile": profile, "raw": raw},
                }}}}
                report = self.run_cli(a, b, extra=(CONFIRM,))
                self.out.unlink()
                row = report["modules"]["layer2-vlan"]
                self.assertEqual(row[side]["state"], verdict)
                self.assertEqual(row["local" if side == "effective" else "effective"]["state"], "match")

    def test_invalid_vlan_detail_key_is_not_copied(self):
        a, b = captures()
        b["vlan_instance_details"] = {PERSONA: {"3": {"PRIVATE_NOT_AN_ID": {
            "local": {"status": "read_failed"},
        }}}}
        report = self.run_cli(a, b, extra=(CONFIRM,))
        self.assertEqual(report["modules"]["layer2-vlan"]["local"]["state"], "unresolved")
        self.assertNotIn("PRIVATE_NOT_AN_ID", self.out.read_text(encoding="utf-8"))

    def test_conflicting_collection_tags_also_quarantine_a_profile(self):
        for side, annotation in (
            ("local", {"aruba-annotation:scope_id": "4"}),
            ("local", {"aruba-annotation:inherited": True}),
            ("local", {"aruba-annotation:object_type": "SHARED"}),
            ("effective", {"aruba-annotation:device_function": "CAMPUS_AP"}),
        ):
            with self.subTest(side=side, annotation=annotation):
                a, b = captures()
                layer2(b)[side + "_view"]["profiles"]["10"]["@"] = annotation
                report = self.run_cli(a, b, extra=(CONFIRM,))
                self.out.unlink()
                row = report["modules"]["layer2-vlan"]
                self.assertEqual(row[side]["state"], "unresolved")
                self.assertEqual(row["local" if side == "effective" else "effective"]["state"], "match")

    def test_inherited_detail_cannot_fill_from_a_different_explicit_source(self):
        for other_scope, verdict in ((1, "match"), (2, "unresolved")):
            with self.subTest(other_scope=other_scope):
                a, b = captures()
                body = layer2(b)["effective_view"]["profiles"]["10"]
                body.pop("enable")
                body["@"] = {"aruba-annotation:object_type": "LOCAL", "aruba-annotation:inherited": True,
                             "aruba-annotation:scope_id": "1", "aruba-annotation:device_function": PERSONA}
                detail = {"vlan": 10, "enable": True}
                raw = {**detail, "@": {**body["@"], "aruba-annotation:scope_id": other_scope}}
                b["vlan_instance_details"] = {PERSONA: {"3": {"10": {
                    "effective": {"status": "observed", "profile": detail, "raw": raw},
                }}}}
                report = self.run_cli(a, b, extra=(CONFIRM,))
                self.out.unlink()
                row = report["modules"]["layer2-vlan"]
                self.assertEqual(row["effective"]["state"], verdict)
                self.assertEqual(row["local"]["state"], "match")

    def test_refuses_overwriting_report_or_source(self):
        a, b = captures()
        self.out.write_bytes(b"existing private output")
        for path in (self.old, self.new, self.out):
            with self.subTest(path=path):
                self.run_cli(a, b, extra=(CONFIRM,), output=path, expected=1)
        self.assertEqual(self.out.read_bytes(), b"existing private output")


if __name__ == "__main__":
    unittest.main()
