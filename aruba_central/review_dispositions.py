"""Private snapshot-bound review dispositions. These are not approvals."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from contextlib import contextmanager
from datetime import datetime, timezone

from .central_tool import canonical
from .config_app import snapshot_fingerprint

STATES = {"open": "Open", "reviewed": "Reviewed", "intentional": "Intentional",
          "deferred": "Deferred", "investigate": "Investigate"}
ID = re.compile(r"[0-9a-f]{64}")
DATABASE = "review-dispositions.db"


class DispositionStoreError(OSError):
    """Local review storage is unavailable or invalid."""

    def __init__(self):
        super().__init__("Local review records could not be accessed. Check the workspace and retry.")


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def snapshot_binding(workspace, name, bundle):
    before = snapshot_fingerprint(workspace.directory, name)
    if workspace.reviewed_snapshot(name) is not bundle or snapshot_fingerprint(workspace.directory, name) != before:
        raise ValueError("Snapshot changed; reopen the worklist")
    return digest(before)


def finding_key(binding, row):
    return digest([binding, row])


def record_path(directory, key):
    if not isinstance(key, str) or not ID.fullmatch(key):
        raise ValueError("Invalid review identity")
    return Path(directory) / f"review-disposition-{key}.json"


@contextmanager
def disposition_database(directory, *, write=False):
    path = Path(directory).absolute() / DATABASE
    if write:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        except OSError:
            raise DispositionStoreError() from None
        else:
            os.close(fd)
    try:
        info = path.lstat()
    except FileNotFoundError:
        if write:
            raise DispositionStoreError() from None
        yield None
        return
    except OSError:
        raise DispositionStoreError() from None
    if not stat.S_ISREG(info.st_mode):
        raise DispositionStoreError()
    uri = path.as_uri() + ("?mode=rw" if write else "?mode=ro")
    try:
        db = sqlite3.connect(uri, uri=True)
        try:
            with db:
                # Serialize note reads and updates with other writers.
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                if write:
                    db.execute("CREATE TABLE IF NOT EXISTS dispositions (key TEXT PRIMARY KEY NOT NULL, payload TEXT NOT NULL)")
                elif not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'dispositions' AND type = 'table'").fetchone():
                    # A first write may have created the file and still be committing the schema.
                    yield None
                    return
                yield db
        finally:
            db.close()
    except sqlite3.Error:
        raise DispositionStoreError() from None


def _validated_record(key, record):
    if (not isinstance(record, dict) or record.get("schema") != 1
            or record.get("key") != key or record.get("state") not in STATES
            or not isinstance(record.get("note"), str)):
        raise ValueError("Invalid review disposition")
    return record


def _read_record(db, directory, key):
    path = record_path(directory, key)
    if db is not None:
        row = db.execute("SELECT payload FROM dispositions WHERE key = ?", (key,)).fetchone()
        if row is not None:
            return _validated_record(key, json.loads(row[0]))
    if not path.is_file() or path.is_symlink():
        return {"state": "open", "note": ""}
    return _validated_record(key, json.loads(path.read_text(encoding="utf-8")))


def read_dispositions(directory, keys):
    with disposition_database(directory) as db:
        return {key: _read_record(db, directory, key) for key in keys}


def read_disposition(directory, key):
    return read_dispositions(directory, [key])[key]


def read_database_dispositions(directory, keys):
    """Batch-read keys for workflows that have never used legacy JSON records."""
    records = {key: {"state": "open", "note": ""} for key in keys}
    if not records:
        return records
    with disposition_database(directory) as db:
        if db is not None:
            ordered = list(records)
            for start in range(0, len(ordered), 300):
                batch = ordered[start:start + 300]
                placeholders = ",".join("?" for _ in batch)
                for key, payload in db.execute(f"SELECT key, payload FROM dispositions WHERE key IN ({placeholders})", batch):
                    records[key] = _validated_record(key, json.loads(payload))
    return records


def _validate_update(state, note):
    if state not in STATES or not isinstance(note, str) or len(note) > 500 or any(ord(c) < 32 for c in note):
        raise ValueError("Invalid review disposition")


def _write_record(db, key, state, note):
    record = {"schema": 1, "key": key, "state": state, "note": note,
              "updated_at": datetime.now(timezone.utc).isoformat(), "safe_to_apply": False}
    db.execute("INSERT OR REPLACE INTO dispositions (key, payload) VALUES (?, ?)",
               (key, json.dumps(record, ensure_ascii=False)))
    return record


def save_disposition(directory, key, state, note):
    record_path(directory, key)
    _validate_update(state, note)
    with disposition_database(directory, write=True) as db:
        return _write_record(db, key, state, note)


def update_dispositions(workspace, snapshot, keys, state, note, *, replace_notes=False):
    """Validate every selected finding before writing any local review record."""
    if (not isinstance(keys, list) or not 1 <= len(keys) <= 200
            or any(not isinstance(key, str) or not ID.fullmatch(key) for key in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError("Select one to 200 distinct current findings")
    _validate_update(state, note)
    bundle = workspace.reviewed_snapshot(snapshot)
    binding = snapshot_binding(workspace, snapshot, bundle)
    rows = workspace.optimization_worklist(bundle)
    if not set(keys) <= {finding_key(binding, row) for row in rows}:
        raise ValueError("Finding changed or unavailable")
    with disposition_database(workspace.directory, write=True) as db:
        updates = [(key, note if replace_notes else _read_record(db, workspace.directory, key)["note"])
                   for key in keys]
        if snapshot_binding(workspace, snapshot, bundle) != binding:
            raise ValueError("Snapshot changed")
        return [_write_record(db, key, state, value) for key, value in updates]


def update_disposition(workspace, snapshot, key, state, note):
    return update_dispositions(workspace, snapshot, [key], state, note, replace_notes=True)[0]


def review_return_filters(category, state):
    """Allow only known local worklist filters, never a caller-supplied URL."""
    if category not in ("", "remove_override", "promote_local", "reuse_library", "duplicates", "ports"):
        raise ValueError("Invalid return category")
    if state and state not in STATES:
        raise ValueError("Invalid return state")
    return {key: value for key, value in (("category", category), ("state", state)) if value}
