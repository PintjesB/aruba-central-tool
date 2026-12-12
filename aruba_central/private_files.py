"""Publish confidential local files after the complete payload is written."""
import errno
import os
import stat
import tempfile
from contextlib import contextmanager, nullcontext
from pathlib import Path


class WorkspaceBusyError(RuntimeError):
    """Another process holds the collection lock."""


class CheckpointBusyError(RuntimeError):
    """Another process is collecting against the same checkpoint."""


def workspace_collection_lock(directory):
    return _collection_lock(directory / ".audit-collection.lock",
                            WorkspaceBusyError("Another collection is already running in this workspace"))


def checkpoint_collection_lock(path):
    if path is None:
        return nullcontext()
    path = Path(path)
    if path.is_symlink():
        raise ValueError("Checkpoint must not be a symlink")
    return _collection_lock(path.with_name(path.name + ".lock"),
                            CheckpointBusyError("Another collection is already using this checkpoint"))


@contextmanager
def _collection_lock(path, busy_error):
    """Keep the same lock file across runs so every process locks the same inode."""
    if path.is_symlink():
        raise ValueError("Invalid collection lock")
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Invalid collection lock")
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            raise busy_error from None
        yield
    finally:
        os.close(fd)


def publish_text(path, payload):
    """Write privately and publish atomically with exclusive destination creation."""
    publish_bytes(path, payload.encode("utf-8"))


def publish_bytes(path, payload):
    """Publish a complete binary report with the same private file guarantees."""
    path = Path(path)
    fd, temporary = tempfile.mkstemp(prefix=".central-", suffix=".partial", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        if os.name == "nt":
            # Windows rename fails if the destination already exists.
            os.rename(temporary, path)
        else:
            os.link(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
