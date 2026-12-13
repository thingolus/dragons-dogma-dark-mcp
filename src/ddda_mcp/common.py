"""Shared contracts. Copyright (c) 2026 Thingolus. MIT."""

import functools
import hashlib
import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class ToolFailure(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@functools.lru_cache(maxsize=64)
def _resolved_root(root: Path) -> Path:
    return root.resolve()


def contained(root: Path, path: Path) -> Path:
    # The root is resolved once: a root later swapped for a link then fails the check, never passes it.
    root, path = _resolved_root(root), path.resolve()
    if not path.is_relative_to(root):
        raise ToolFailure("invalid_path", "Path escapes its configured root (including links/junctions).")
    return path


def identifier(value: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ToolFailure("invalid_id", "Expected a 32-character artifact/job identifier.")
    return value


def fsync_file(path: Path) -> None:
    """Flush an already written file before a journal relies on it as a recovery copy."""
    with path.open("rb+") as stream:
        os.fsync(stream.fileno())


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def atomic_bytes(path: Path, value: bytes) -> None:
    """Write a new binary file completely or not at all, flushed before it gets its final name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def read_json(path: Path, max_bytes: int = 10 * 1024 * 1024) -> Any:
    if path.stat().st_size > max_bytes:
        raise ToolFailure("result_too_large", "JSON exceeds the configured read bound.")
    return json.loads(path.read_text(encoding="utf-8-sig"))
