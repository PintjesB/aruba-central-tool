"""Explicit, immutable network samples in an existing private workspace."""

import json
import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path

from .central_tool import canonical
from .network_twin import digest, summary
from .private_files import publish_text

PATTERN = re.compile(r"network-sample-[0-9]{8}-[0-9]{12}-[a-f0-9]{20}\.json")
MAX_SIZE = 32 * 1024 * 1024


def save(directory, model):
    data = canonical(model)
    if len(data.encode()) > MAX_SIZE:
        raise ValueError("Network sample too large")
    name = f"network-sample-{datetime.now(UTC):%Y%m%d-%H%M%S%f}-{digest(model)[:20]}.json"
    publish_text(Path(directory) / name, data)
    return name


def files(directory):
    return sorted(
        (
            p.name
            for p in Path(directory).glob("network-sample-*.json")
            if PATTERN.fullmatch(p.name) and not p.is_symlink() and p.is_file()
        ),
        reverse=True,
    )


def read_json(path):
    if path.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Select a regular private file")
    with os.fdopen(
        os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)), "rb"
    ) as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SIZE:
            raise ValueError("Invalid sample")
        data = f.read(MAX_SIZE + 1)
        if len(data) > MAX_SIZE:
            raise ValueError("Invalid sample")
        return json.loads(data)


def load(directory, name):
    if not PATTERN.fullmatch(name):
        raise ValueError("Invalid sample name")
    model = read_json(Path(directory) / name)
    if not isinstance(model, dict) or model.get("schema") != 1 or not name.endswith(digest(model)[:20] + ".json"):
        raise ValueError("Invalid sample contents")
    return model


def timeline(directory, limit=30):
    for name in files(directory)[:limit]:
        try:
            yield name, summary(load(directory, name))
        except (ValueError, TypeError, KeyError, OSError, AttributeError, RecursionError):
            yield name, None
