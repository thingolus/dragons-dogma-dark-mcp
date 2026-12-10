"""Private ARC v7 workspaces and conservative GMD text editing. MIT, Thingolus.

ARC layout verified against Gibbed.MT ArchiveFile.cs and local DDDA containers.
This is an independent Python implementation, not a bundled external executable.
"""

import hashlib
import re
import struct
import zlib
from pathlib import PurePosixPath

from .common import ToolFailure, atomic_bytes, contained, digest

MAX_ARCHIVE = 512 * 1024 * 1024
MAX_ENTRY = 32 * 1024 * 1024


def relative_name(value):
    parts = value.split("/")
    if (
        not value
        or len(value) > 240
        or "\\" in value
        or any(
            not re.fullmatch(r"[A-Za-z0-9_. -]+", p)
            or p in {".", ".."}
            or p.endswith((".", " "))
            or p.split(".")[0].upper()
            in {"CON", "PRN", "AUX", "NUL", *[f"COM{i}" for i in range(10)], *[f"LPT{i}" for i in range(10)]}
            for p in parts
        )
    ):
        raise ToolFailure("invalid_path", "Use a regular relative path without device names or traversal.")
    return str(PurePosixPath(value))


def native_root(config):
    root = contained(config.game, config.game / "nativePC")
    if not root.is_dir():
        raise ToolFailure("game_missing", "The configured game directory has no nativePC folder.")
    return root


def arc_table(raw):
    if len(raw) < 8 or len(raw) > MAX_ARCHIVE or raw[:6] != b"ARC\0\x07\0":
        raise ToolFailure("archive_unsupported", "Only little-endian unencrypted DDDA ARC v7 is supported.")
    count = struct.unpack_from("<H", raw, 6)[0]
    end = 8 + 80 * count
    if not 1 <= count <= 8192 or end > len(raw):
        raise ToolFailure("archive_invalid", "Invalid archive index.")
    rows, keys, spans = [], set(), []
    for i in range(count):
        name, kind, packed, flags, offset = struct.unpack_from("<64sIIII", raw, 8 + i * 80)
        try:
            name = name.split(b"\0", 1)[0].decode("ascii")
        except UnicodeError as exc:
            raise ToolFailure("archive_invalid", "Non-ASCII archive name.") from exc
        key = (name.casefold(), kind)
        size = flags & 0x1FFFFFFF
        if not name or key in keys or offset < end or packed < 1 or offset + packed > len(raw):
            raise ToolFailure("archive_invalid", "Duplicate entry or invalid payload range.")
        keys.add(key)
        spans.append((offset, offset + packed))
        rows.append(
            {
                "index": i,
                "name": name,
                "type_hash": kind,
                "packed_size": packed,
                "size": size,
                "quality": flags >> 29,
                "offset": offset,
            }
        )
    spans.sort()
    if any(a[1] > b[0] for a, b in zip(spans, spans[1:], strict=False)):
        raise ToolFailure("archive_invalid", "Overlapping archive payloads.")
    return rows


def unpack_entry(raw, entry):
    if entry["size"] > MAX_ENTRY:
        raise ToolFailure("asset_too_large", "Entry exceeds the 32 MiB decompression limit.")
    compressed = raw[entry["offset"] : entry["offset"] + entry["packed_size"]]
    decoder = zlib.decompressobj()
    try:
        value = decoder.decompress(compressed, entry["size"] + 1)
    except zlib.error as exc:
        raise ToolFailure("archive_invalid", "Invalid compressed entry.") from exc
    if len(value) != entry["size"] or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ToolFailure("archive_invalid", "Compressed entry size or stream boundary differs.")
    return value


def gmd_layout(raw):
    """Parse a DDDA GMD 0x10201 text table: (text start, strings, {string index: label}).

    Two layouts are accepted. Without labels the strings follow the table
    name. With labels (1,824 of the game's 8,572 distinct tables, all of
    one shape) the name is followed by one (string index, pointer word)
    pair per label, the label names, then the strings; the pointer words
    are a load address plus the label's offset in the name block. Labels
    are only read here; edits rewrite the string block alone.
    """
    if len(raw) < 41 or raw[:8] != b"GMD\0\x01\x02\x01\0":
        raise ToolFailure("text_unsupported", "Expected DDDA GMD version 0x10201.")
    labels, count, label_bytes, text_bytes, name_size = struct.unpack_from("<5I", raw, 20)
    table = 40 + name_size + 1
    if count > 100000 or labels > count or name_size > 256 or label_bytes > len(raw):
        raise ToolFailure("text_unsupported", "GMD table sizes are out of bounds.")
    if bool(labels) != bool(label_bytes):
        raise ToolFailure("text_unsupported", "GMD label count and label bytes disagree.")
    names_at = table + 8 * labels
    start = names_at + label_bytes
    if start + text_bytes != len(raw) or not text_bytes:
        raise ToolFailure("text_unsupported", "GMD sections do not account for the complete table.")
    if raw[table - 1] != 0 or not raw[start:].endswith(b"\0"):
        raise ToolFailure("text_invalid", "Missing GMD terminator.")
    try:
        strings = raw[start:-1].decode("utf-8").split("\0")
    except UnicodeError as exc:
        raise ToolFailure("text_unsupported", "GMD text is not valid UTF-8.") from exc
    if len(strings) != count:
        raise ToolFailure("text_invalid", "GMD string count differs.")
    named = {}
    if labels:
        block = raw[names_at:start]
        try:
            names = block[:-1].decode("ascii").split("\0")
        except UnicodeError as exc:
            raise ToolFailure("text_unsupported", "GMD labels are not ASCII.") from exc
        if block[-1] != 0 or len(names) != labels:
            raise ToolFailure("text_invalid", "GMD label count differs.")
        base = struct.unpack_from("<I", raw, table + 4)[0]
        offset = 0
        for number, name in enumerate(names):
            index, pointer = struct.unpack_from("<II", raw, table + 8 * number)
            if index >= count or index in named or pointer != (base + offset) & 0xFFFFFFFF or not name:
                raise ToolFailure("text_unsupported", "GMD label table has an unknown layout.")
            named[index] = name
            offset += len(name) + 1
    return start, strings, named


def gmd_read(raw):
    start, strings, _labels = gmd_layout(raw)
    return start, strings


def gmd_edit(raw, edits):
    start, strings = gmd_read(raw)
    seen = set()
    if not 1 <= len(edits) <= 100:
        raise ToolFailure("invalid_parameters", "Edit 1–100 text entries per patch.")
    for edit in edits:
        index, value = edit["index"], edit["text"]
        if type(index) is not int or not 0 <= index < len(strings) or index in seen:
            raise ToolFailure("text_invalid", "Duplicate or invalid text index.")
        if strings[index] != edit["expected"]:
            raise ToolFailure("text_conflict", "Text differs from the expected original.")
        if not isinstance(value, str) or "\0" in value or len(value.encode("utf-8")) > 65536:
            raise ToolFailure("text_invalid", "Invalid replacement text.")
        seen.add(index)
        strings[index] = value
    payload = ("\0".join(strings) + "\0").encode("utf-8")
    result = bytearray(raw[:start])
    struct.pack_into("<I", result, 32, len(payload))
    result.extend(payload)
    gmd_read(result)
    return bytes(result)


class Assets:
    def __init__(self, config, artifacts):
        self.config, self.artifacts = config, artifacts
        self.root = config.artifacts / "assets"

    def blob(self, raw, metadata=None, kind="asset_blob"):
        if len(raw) > MAX_ARCHIVE:
            raise ToolFailure("asset_too_large", "Asset exceeds the workspace limit.")
        sha = hashlib.sha256(raw).hexdigest()
        path = self.root / (sha + ".bin")
        if path.exists():
            if digest(path) != sha:
                raise ToolFailure("asset_changed", "Stored content-addressed blob changed.")
        else:
            # An interrupted write must not leave a truncated file under the final hash name.
            atomic_bytes(path, raw)
        receipt = self.artifacts.put(
            kind,
            {
                "sha256": sha,
                "bytes": len(raw),
                **(metadata or {}),
                "summary": {"bytes": len(raw), "sha256": sha},
            },
            {"evidence_class": "local_asset", "private": True},
        )
        # receipt["sha256"] hashes the artifact record; content_sha256 hashes the stored bytes
        # and is what repack_asset_archive compares as expected_sha256.
        return {**receipt, "content_sha256": sha, "bytes": len(raw)}

    def read(self, artifact_id, kind=None):
        doc = self.artifacts.get(artifact_id)
        if doc["kind"] not in {"asset_blob", "asset_archive"} or (kind and doc["kind"] != kind):
            raise ToolFailure("asset_invalid", "Expected an asset workspace artifact.")
        data = doc["data"]
        sha = data["sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ToolFailure("asset_invalid", "Invalid blob identity.")
        path = contained(self.root, self.root / (sha + ".bin"))
        if not path.is_file():
            raise ToolFailure("asset_missing", "The private blob for this artifact is no longer stored.")
        if path.stat().st_size > MAX_ARCHIVE or digest(path) != sha:
            raise ToolFailure("asset_changed", "Stored asset hash differs.")
        return data, path.read_bytes()

    def catalog(self, query="", offset=0, limit=20):
        if len(query) > 120 or not 0 <= offset <= 10000 or not 1 <= limit <= 100:
            raise ToolFailure("invalid_parameters", "Bounded archive query required.")
        root = native_root(self.config)
        paths = sorted(
            p.relative_to(self.config.game).as_posix()
            for p in root.rglob("*.arc")
            if query.casefold() in p.as_posix().casefold()
        )
        return {
            "archives": paths[offset : offset + limit],
            "total": len(paths),
            "next_offset": offset + limit if offset + limit < len(paths) else None,
        }

    def open(self, relative_path):
        self.config.require_development()
        name = relative_name(relative_path)
        if not name.startswith("nativePC/") or not name.lower().endswith(".arc"):
            raise ToolFailure("asset_invalid", "Select a nativePC ARC archive.")
        path = contained(self.config.game, self.config.game / name)
        if path.stat().st_size > MAX_ARCHIVE:
            raise ToolFailure("asset_too_large", "Archive exceeds 512 MiB.")
        raw = path.read_bytes()
        rows = arc_table(raw)
        receipt = self.blob(raw, {"game_path": name, "entries": rows}, "asset_archive")
        return {**receipt, "entry_count": len(rows), "entries": rows[:20]}

    def entries(self, archive_id, query="", offset=0, limit=20):
        data, raw = self.read(archive_id, "asset_archive")
        rows = [r for r in arc_table(raw) if query.casefold() in r["name"].casefold()]
        return {
            "entries": rows[offset : offset + limit],
            "total": len(rows),
            "next_offset": offset + limit if offset + limit < len(rows) else None,
        }

    def extract(self, archive_id, index):
        data, raw = self.read(archive_id, "asset_archive")
        rows = arc_table(raw)
        if type(index) is not int or not 0 <= index < len(rows):
            raise ToolFailure("asset_invalid", "Entry index is out of range.")
        entry = rows[index]
        value = unpack_entry(raw, entry)
        receipt = self.blob(
            value,
            {
                "archive_id": archive_id,
                "archive_sha256": data["sha256"],
                "entry": entry,
                "game_path": data["game_path"],
            },
        )
        # Everything a later repack replacement needs, without paging the artifact.
        return {
            **receipt,
            "archive_id": archive_id,
            "entry_index": entry["index"],
            "entry_name": entry["name"],
            "type_hash": entry["type_hash"],
            "game_path": data["game_path"],
        }

    def text(self, entry_id, offset=0, limit=20, query=""):
        if len(query) > 120 or not 0 <= offset <= 100000 or not 1 <= limit <= 100:
            raise ToolFailure("invalid_parameters", "Use a query up to 120 characters and bounded paging.")
        _, raw = self.read(entry_id, "asset_blob")
        _, strings, labels = gmd_layout(raw)
        needle = query.casefold()
        # Offsets page the matching strings; indexes always refer to the original table.
        rows = [
            (i, s)
            for i, s in enumerate(strings)
            if needle in s.casefold() or needle in labels.get(i, "").casefold()
        ]
        return {
            "format": "gmd_labelled_v1" if labels else "gmd_unlabelled_v1",
            "total": len(rows),
            "string_count": len(strings),
            "label_count": len(labels),
            "query": query,
            "entries": [
                {"index": i, "text": s, **({"label": labels[i]} if i in labels else {})}
                for i, s in rows[offset : offset + limit]
            ],
            "next_offset": offset + limit if offset + limit < len(rows) else None,
        }

    def text_diff(self, before_id, after_id, offset=0, limit=20):
        if not 0 <= offset <= 100000 or not 1 <= limit <= 50:
            raise ToolFailure("invalid_parameters", "Use offset 0–100000 and limit 1–50.")
        a, before = self.read(before_id, "asset_blob")
        b, after = self.read(after_id, "asset_blob")
        first_start, first = gmd_read(before)
        second_start, second = gmd_read(after)
        # gmd_edit only rewrites the text-size word at offset 32; any other header change is a new layout.
        header = bytearray(before[:first_start])
        header[32:36] = after[32:36]
        if first_start != second_start or len(first) != len(second) or bytes(header) != after[:second_start]:
            raise ToolFailure(
                "text_incompatible",
                "GMD tables differ in header, name or string count; compare like entries.",
            )

        def shown(value):
            return {"text": value[:500], "truncated": len(value) > 500, "utf8_bytes": len(value.encode())}

        changes = [
            {"index": index, "before": shown(old), "after": shown(new)}
            for index, (old, new) in enumerate(zip(first, second, strict=True))
            if old != new
        ]
        return {
            "format": "gmd_labelled_v1" if gmd_layout(before)[2] else "gmd_unlabelled_v1",
            "before_sha256": a["sha256"],
            "after_sha256": b["sha256"],
            "string_count": len(first),
            "changes": changes[offset : offset + limit],
            "total": len(changes),
            "next_offset": offset + limit if offset + limit < len(changes) else None,
            "header_changed_outside_text_size": False,
            "native_acceptance": "unverified; in-game font coverage and line layout are not checked",
        }

    def edit_text(self, entry_id, edits):
        self.config.require_development()
        data, raw = self.read(entry_id, "asset_blob")
        changed = gmd_edit(raw, edits)
        return self.blob(
            changed,
            {
                "base_id": entry_id,
                "base_sha256": data["sha256"],
                "format": "gmd_labelled_v1" if gmd_layout(raw)[2] else "gmd_unlabelled_v1",
                "edits": edits,
                "entry": data.get("entry"),
                "game_path": data.get("game_path"),
            },
        )

    def repack(self, archive_id, replacements, in_place=False):
        """A copy of an archive with some entries replaced, laid out as shipped archives are.

        Every shipped archive stores its streams contiguously in table order from the first
        offset. In-game (10 December 2026), archives with a replaced stream appended at the
        end stopped loading: the entries after it in the table were not read. So the whole
        data area is rewritten in table order; untouched streams are copied as stored.
        in_place is accepted for older callers and no longer changes the result.
        """
        self.config.require_development()
        data, original = self.read(archive_id, "asset_archive")
        rows = arc_table(original)
        if len(replacements) > 100:
            raise ToolFailure("asset_invalid", "At most 100 replacements per archive.")
        seen, changes, streams = set(), [], {}
        for replacement in replacements:
            index = replacement["index"]
            if type(index) is not int or not 0 <= index < len(rows) or index in seen:
                raise ToolFailure("asset_invalid", "Duplicate or invalid replacement index.")
            seen.add(index)
            entry = rows[index]
            blob, value = self.read(replacement["artifact_id"], "asset_blob")
            before = unpack_entry(original, entry)
            expected = hashlib.sha256(before).hexdigest()
            if replacement["expected_sha256"] != expected or len(value) > MAX_ENTRY:
                raise ToolFailure("asset_conflict", "Original entry differs or replacement is too large.")
            # zlib's default level, as every shipped entry (header 0x78 0x9c)
            streams[index] = (zlib.compress(value, 6), len(value))
            changes.append(
                {
                    "index": index,
                    "name": entry["name"],
                    "type_hash": entry["type_hash"],
                    "before": expected,
                    "after": blob["sha256"],
                    "replacement": replacement["artifact_id"],
                }
            )
        start = min(row["offset"] for row in rows)
        result = bytearray(original[:start])
        for index, entry in enumerate(rows):
            if index in streams:
                packed, size = streams[index]
            else:
                packed, size = (
                    original[entry["offset"] : entry["offset"] + entry["packed_size"]],
                    entry["size"],
                )
            struct.pack_into(
                "<III", result, 8 + index * 80 + 68, len(packed), size | (entry["quality"] << 29), len(result)
            )
            result += packed
        reparsed = arc_table(result)
        for change in changes:
            if hashlib.sha256(unpack_entry(result, reparsed[change["index"]])).hexdigest() != change["after"]:
                raise ToolFailure("asset_invalid", "Repacked payload did not verify.")
        return self.blob(
            bytes(result),
            {
                "game_path": data["game_path"],
                "entries": reparsed,
                "base_id": archive_id,
                "base_sha256": data["sha256"],
                "changes": changes,
            },
            "asset_archive",
        )
