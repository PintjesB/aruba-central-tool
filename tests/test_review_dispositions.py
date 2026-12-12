import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from aruba_central.config_app import Workspace
from aruba_central.consolidation import profile_recommendations
from aruba_central.optimization_worklist import optimization_worklist
from aruba_central.review_dispositions import (
    DATABASE, snapshot_binding, finding_key, read_disposition, read_dispositions,
    record_path, update_disposition, update_dispositions,
)
from test_consolidation import fixture


class ReviewDispositionTests(unittest.TestCase):
    def test_disposition_survives_restart_but_not_snapshot_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            path = Path(directory) / name
            path.write_text(json.dumps(fixture()))
            workspace = Workspace(directory)
            bundle = workspace.reviewed_snapshot(name)
            rows = optimization_worklist(bundle, profile_recommendations(bundle), workspace.advanced_snapshot(bundle))
            key = finding_key(snapshot_binding(workspace, name, bundle), rows[0])
            self.assertEqual(read_disposition(directory, key)["state"], "open")
            update_disposition(workspace, name, key, "intentional", "Retain this exception")
            reopened = Workspace(directory)
            self.assertEqual(read_disposition(directory, key)["state"], "intentional")
            html = reopened.assessment({"snapshot": name, "state": "intentional"})
            self.assertIn("Retain this exception", html)
            self.assertIn("Set status", html)
            self.assertFalse(read_disposition(directory, key)["safe_to_apply"])
            path.write_text(path.read_text() + " ")
            with self.assertRaises(ValueError):
                update_disposition(reopened, name, key, "reviewed", "")
            new_bundle = reopened.reviewed_snapshot(name)
            new_key = finding_key(snapshot_binding(reopened, name, new_bundle), rows[0])
            self.assertNotEqual(new_key, key)
            self.assertEqual(read_disposition(directory, new_key)["state"], "open")
            with self.assertRaises(ValueError):
                read_disposition(directory, "../invalid")

    def test_bulk_preserves_notes_and_rejects_invalid_selection_before_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()))
            workspace = Workspace(directory)
            bundle = workspace.reviewed_snapshot(name)
            rows = optimization_worklist(bundle, profile_recommendations(bundle), workspace.advanced_snapshot(bundle))
            keys = [finding_key(snapshot_binding(workspace, name, bundle), row) for row in rows][:2]
            self.assertEqual(len(keys), 2)
            update_disposition(workspace, name, keys[0], "intentional", "Keep this note")
            with self.assertRaises(ValueError):
                update_dispositions(workspace, name, [keys[0], "0" * 64], "reviewed", "")
            self.assertEqual(read_disposition(directory, keys[0])["state"], "intentional")
            update_dispositions(workspace, name, keys, "deferred", "Ignored by default")
            self.assertEqual(read_disposition(directory, keys[0])["note"], "Keep this note")
            self.assertEqual(read_disposition(directory, keys[1])["note"], "")
            update_dispositions(workspace, name, keys, "reviewed", "Shared", replace_notes=True)
            self.assertTrue(all(read_disposition(directory, key)["note"] == "Shared" for key in keys))
            html = workspace.assessment({"snapshot": name})
            self.assertIn("Select visible page", html)
            self.assertIn("Confirm local status update only", html)
            self.assertIn("Preserve existing notes", html)
            self.assertIn("bulk-review-disposition", html)

    def test_bulk_persistence_failure_rolls_back_every_record_and_can_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            name = "config-audit-example.json"
            (Path(directory) / name).write_text(json.dumps(fixture()), encoding="utf-8")
            workspace = Workspace(directory)
            bundle = workspace.reviewed_snapshot(name)
            binding = snapshot_binding(workspace, name, bundle)
            keys = [finding_key(binding, row) for row in workspace.optimization_worklist(bundle)][:2]
            self.assertEqual(len(keys), 2)

            old = {"schema": 1, "key": keys[0], "state": "intentional", "note": "Legacy note"}
            record_path(directory, keys[0]).write_text(json.dumps(old), encoding="utf-8")
            update_disposition(workspace, name, keys[1], "reviewed", "Existing note")
            before = read_dispositions(directory, keys)
            self.assertEqual(before[keys[0]], old)

            with closing(sqlite3.connect(Path(directory) / DATABASE)) as db, db:
                # The second row fails after SQLite has accepted the first row.
                db.execute("CREATE TRIGGER reject_update BEFORE INSERT ON dispositions "
                           "WHEN NEW.key IN (SELECT key FROM dispositions) "
                           "BEGIN SELECT RAISE(ABORT, 'simulated persistence failure'); END")
            with self.assertRaisesRegex(OSError, "Local review records could not be accessed"):
                update_dispositions(workspace, name, keys, "deferred", "")
            self.assertEqual(read_dispositions(directory, keys), before)
            self.assertEqual(json.loads(record_path(directory, keys[0]).read_text(encoding="utf-8")), old)

            with closing(sqlite3.connect(Path(directory) / DATABASE)) as db, db:
                db.execute("DROP TRIGGER reject_update")
            update_dispositions(Workspace(directory), name, keys, "deferred", "")
            after = read_dispositions(directory, keys)
            self.assertEqual([after[key]["state"] for key in keys], ["deferred", "deferred"])
            self.assertEqual([after[key]["note"] for key in keys], ["Legacy note", "Existing note"])
