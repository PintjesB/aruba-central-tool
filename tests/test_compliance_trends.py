import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
from aruba_central.compliance_trends import historical_approvals, compliance_trends
from aruba_central.local_standards import create_standard, evaluate_standard, exception_candidates
from test_configuration_history import snapshot


class TrendTests(unittest.TestCase):
    def test_approvals_only_at_capture_time(self):
        approval = {"id": "a", "standard": "s", "candidate": "c",
                    "created_at": "2026-01-02T00:00:00+00:00", "expiry": "2026-01-10"}
        revoke = {"exception": "a", "standard": "s", "created_at": "2026-01-05T00:00:00+00:00"}
        def at(day, revocations):
            return historical_approvals([approval], revocations, "s", {"c": {}},
                                        datetime(2026, 1, day, tzinfo=timezone.utc))
        self.assertFalse(at(1, [revoke]))
        self.assertEqual(at(3, [revoke]), {"c": [approval]})
        self.assertFalse(at(6, [revoke]))
        self.assertFalse(at(11, []))

    def test_mixed_capture_only_applies_approvals_valid_throughout_known_window(self):
        for approved_at, expiry, revoked_at, expected in (
            ("2026-01-02T18:00:00+00:00", "2026-01-04", None, (1, 0)),
            ("2026-01-02T09:00:00+00:00", "2026-01-03", None, (1, 1)),
            ("2026-01-02T08:59:59+00:00", "2026-01-04", "2026-01-03T10:20:00+00:00", (0, 0)),
            ("2026-01-02T08:59:59+00:00", "2026-01-04", "2026-01-03T10:20:01+00:00", (1, 1)),
            ("2026-01-02T08:59:59+00:00", "2026-01-02", None, (0, 0)),
        ):
            with self.subTest(approved_at=approved_at, expiry=expiry, revoked_at=revoked_at):
                self.exercise_approval_timing({"mixed_capture_times": True,
                                               "started_at": "2026-01-02T10:00:00+01:00"},
                                              approved_at, expiry, revoked_at, expected, "checkpoint_window")

    def test_unqualified_mixed_window_keeps_content_without_attributing_approval(self):
        for checkpoint in (
            {"mixed_capture_times": True},
            {"mixed_capture_times": True, "started_at": "2026-01-02T08:00:00"},
            {"mixed_capture_times": True, "started_at": "2026-01-03T10:20:00+00:00"},
            {"mixed_capture_times": True, "started_at": "2026-01-04T10:20:00+00:00"},
            {"mixed_capture_times": "yes", "started_at": "2026-01-02T07:00:00+00:00"},
            {"enabled": False, "mixed_capture_times": True, "started_at": "2026-01-02T07:00:00+00:00"},
            {"enabled": "true", "mixed_capture_times": True, "started_at": "2026-01-02T07:00:00+00:00"},
            {"mixed_capture_times": True, "started_at": "0001-01-01T00:00:00+01:00"},
            None,
        ):
            with self.subTest(checkpoint=checkpoint):
                self.exercise_approval_timing(checkpoint, "2026-01-01T10:00:00+00:00", "2026-01-05",
                                              None, (1, 0), "unverified_window")

    def test_explicit_reuse_cannot_be_hidden_by_a_false_mixed_flag(self):
        self.exercise_approval_timing({"mixed_capture_times": False, "reused_pairs": 2,
                                       "started_at": "2026-01-02T09:00:00+00:00"},
                                      "2026-01-02T09:00:01+00:00", "2026-01-05", None,
                                      (1, 0), "checkpoint_window")

    def test_explicit_disabled_checkpoint_remains_ordinary(self):
        self.exercise_approval_timing({"enabled": False, "mixed_capture_times": False},
                                      "2026-01-02T09:00:01+00:00", "2026-01-05", None,
                                      (1, 1), "capture_timestamp")

    def test_unqualified_revocation_only_blocks_the_affected_exception(self):
        stamp = datetime(2026, 1, 3, 10, 20, tzinfo=timezone.utc)
        oldest = datetime(2026, 1, 2, 9, tzinfo=timezone.utc)
        rows = [{"id": key, "standard": "fixture", "candidate": key,
                 "created_at": "2026-01-01T00:00:00+00:00", "expiry": "2026-01-05"} for key in ("a", "b")]
        for fields in ({}, {"created_at": "invalid"}, {"created_at": "2026-01-02T10:00:00"}):
            with self.subTest(fields=fields):
                revocations = [{"standard": "fixture", "exception": "a", **fields},
                               {"standard": "unrelated", "exception": "b"}]
                result = historical_approvals(rows, revocations, "fixture", {"a": {}, "b": {}}, stamp,
                                              observed_since=oldest)
                self.assertEqual(list(result), ["b"])

    def test_selected_baseline_uses_the_same_read_for_digest_and_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            name = "config-audit-reference.json"
            base, replaced = snapshot(), snapshot("Replaced")
            base["captured_at"] = "2026-01-02T09:00:00+00:00"
            replaced["captured_at"] = "2026-01-02T10:00:00+00:00"
            (directory / name).write_text(json.dumps(base), encoding="utf-8")
            standard = create_standard(directory, name="Synthetic standard", snapshot=name,
                                       baseline_name=name, persona="ACCESS_SWITCH", reference="3",
                                       module="layer2-vlan", target="2", confirmed=True)
            with patch("aruba_central.config_app.read_audit", side_effect=[base, replaced]) as read:
                bundle, result = evaluate_standard(directory, standard, name, confirmed=True)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(bundle["captured_at"], base["captured_at"])
            self.assertTrue(all(f["status"] in ("matches_reference", "membership_unverified")
                                for f in result["findings"]))

    def exercise_approval_timing(self, checkpoint, approved_at, expiry, revoked_at, expected, basis):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            base, clean, resumed = snapshot(), snapshot("Changed"), snapshot("Changed")
            base["captured_at"] = "2026-01-01T10:10:00+00:00"
            clean["captured_at"] = resumed["captured_at"] = "2026-01-03T10:20:00+00:00"
            resumed["collection_checkpoint"] = checkpoint
            names = ("config-audit-reference.json", "config-audit-clean.json", "config-audit-resumed.json")
            for name, saved in zip(names, (base, clean, resumed)):
                (directory / name).write_text(json.dumps(saved), encoding="utf-8")
            standard = create_standard(directory, name="Synthetic timing standard", snapshot=names[1],
                                       baseline_name=names[0], persona="ACCESS_SWITCH",
                                       reference="3", module="layer2-vlan", target="2", confirmed=True)
            bundle, evaluation = evaluate_standard(directory, standard, names[1], confirmed=True)
            candidate = next(iter(exception_candidates(bundle, standard, evaluation)))
            approvals = [{"id": "test-approval", "standard": standard["id"], "candidate": candidate,
                          "created_at": approved_at, "expiry": expiry}]
            revocations = ([{"standard": standard["id"], "exception": "test-approval", "created_at": revoked_at}]
                           if revoked_at else [])
            with patch("aruba_central.compliance_trends.records",
                       side_effect=lambda _, kind: approvals if kind == "exception" else revocations):
                result = compliance_trends(directory, standard, list(names[1:]), confirmed=True)
            clean, resumed = result["entries"]
            self.assertEqual((clean["active_approval_count"], resumed["active_approval_count"]), expected)
            self.assertEqual(clean.get("approval_time_basis"), "capture_timestamp")
            self.assertEqual(resumed.get("approval_time_basis"), basis)
            self.assertEqual(resumed.get("approval_window_started_at"),
                             "2026-01-02T09:00:00+00:00" if basis == "checkpoint_window" else None)
            self.assertEqual(resumed["counts"].get("differences_observed", 0), 0 if expected[1] else 1)
            finding = next(row for row in resumed["findings"] if row["scope"] == "4")
            self.assertEqual(finding["differences"][0]["status"], "changed")
            self.assertFalse(result["safe_to_apply"])

    def test_frozen_standard_across_captures_and_timestamp_gaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            base, current = snapshot(), snapshot("Changed")
            base["captured_at"] = "2026-01-01T12:00:00+00:00"
            current["captured_at"] = "2026-01-02T12:00:00+00:00"
            names = ["config-audit-base.json", "config-audit-current.json", "config-audit-unknown.json"]
            for name, data in zip(names, (base, current, snapshot())):
                (directory / name).write_text(json.dumps(data))
            standard = create_standard(directory, name="Test", snapshot=names[1],
                                       baseline_name=names[0], persona="ACCESS_SWITCH",
                                       reference="3", module="all", target="2", confirmed=True)
            result = compliance_trends(directory, standard, list(reversed(names)), confirmed=True)
            self.assertEqual([v["snapshot"] for v in result["entries"]], names[:2])
            self.assertEqual(result["entries"][0]["counts"]["matches_reference"], 2)
            self.assertEqual(result["entries"][1]["counts"]["differences_observed"], 1)
            self.assertEqual(result["skipped"][0]["snapshot"], names[2])
            self.assertFalse(result["safe_to_apply"])
            from aruba_central.config_app import Workspace
            html = Workspace(directory).trends({"snapshot": names[1], "standard": standard["id"], "confirmed": "yes"})
            self.assertIn("Historical compliance observations", html)
            self.assertIn("Skipped snapshots", html)
