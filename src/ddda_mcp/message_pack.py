"""The packed message file: the text the game shows at run time.

`nativePC/rom/message/message.pck` is a loose file: magic 0x58284039, an entry count, then one
(key, offset, size) row of three 32-bit words per entry, sorted by key, and the entries stored
back to back in that order. Each of the 9,684 entries is a GMD text table of the usual layout,
whose word at byte 8 is its language. The file is read from asset bytes only; what the key is
computed from is not known, and nothing here needs it.

Verified in game (11 December 2026, NC72-NC75): the place-name banner takes its text from this
file, not from the `map_placelist` tables inside `bbs_rpg.arc` and `bbsrpg_core.arc`. With slot 27
changed in both archives the banner still read "Gran Soren"; a new name written only to the
archives showed the banner's dark band with no text.
"""

import hashlib
import struct

from .common import ToolFailure

MESSAGE_PACK = "nativePC/rom/message/message.pck"
PACK_FORMAT = "ddda_message_pack_v1"
MAGIC = 0x58284039
MAX_ENTRIES = 65536
PLACE_LABEL = b"map_list_area"


def parse_pack(raw):
    """[(key, entry bytes)] of a message pack, checked to be exactly the layout described above."""
    if len(raw) < 8 or struct.unpack_from("<I", raw, 0)[0] != MAGIC:
        raise ToolFailure("asset_invalid", "Not a message pack.")
    count = struct.unpack_from("<I", raw, 4)[0]
    if not 1 <= count <= MAX_ENTRIES or 8 + 12 * count > len(raw):
        raise ToolFailure("asset_invalid", "Message pack entry count is out of range.")
    entries, cursor, last = [], 8 + 12 * count, -1
    for i in range(count):
        key, offset, size = struct.unpack_from("<III", raw, 8 + 12 * i)
        if key <= last or offset != cursor or offset + size > len(raw):
            raise ToolFailure("asset_invalid", "Message pack entries are not sorted and back to back.")
        entries.append((key, raw[offset : offset + size]))
        cursor, last = offset + size, key
    if cursor != len(raw):
        raise ToolFailure("asset_invalid", "Message pack has bytes after its last entry.")
    return entries


def build_pack(entries):
    """The inverse of parse_pack."""
    head = bytearray(struct.pack("<II", MAGIC, len(entries)))
    cursor = 8 + 12 * len(entries)
    for key, blob in entries:
        head += struct.pack("<III", key, cursor, len(blob))
        cursor += len(blob)
    raw = bytes(head) + b"".join(blob for _key, blob in entries)
    if parse_pack(raw) != list(entries):
        raise ToolFailure("asset_invalid", "The message pack did not read back as written.")
    return raw


def place_name_tables(entries):
    """[(entry index, language code, strings)] of the pack's place-name tables (labels map_list_area<N>)."""
    from .assets import gmd_layout

    found = []
    for index, (_key, blob) in enumerate(entries):
        if PLACE_LABEL not in blob or blob[:4] != b"GMD\0":
            continue
        _start, strings, labels = gmd_layout(blob)
        # every label is map_list_area<N>, but for one map_list_colon in the longer list
        if labels and sum(not str(v).startswith(PLACE_LABEL.decode()) for v in labels.values()) <= 1:
            found.append((index, struct.unpack_from("<I", blob, 8)[0], strings))
    return found


def write_place_name(assets, config, slot, texts, default, tables, base=None):
    """Put a place name into every place-name table of the message pack that has the slot.

    tables is {language: strings} of the archive tables before the edit: a pack table gets the
    text of the language whose archive table it equals, or of a pack table of the same language
    code that does (the pack also holds an older, shorter list per language). base is (archive
    id, bytes) of an earlier candidate of the pack. Returns the candidate row, or None when the
    installation has no message pack.
    """
    from .assets import gmd_edit

    path = config.game / MESSAGE_PACK
    if not path.is_file():
        return None
    installed = path.read_bytes()
    raw = base[1] if base else installed
    entries = parse_pack(raw)
    found = place_name_tables(entries)
    language_of = {}
    for _index, code, strings in found:
        for language, listed in tables.items():
            if strings == listed:
                language_of[code] = language
    changed = []
    for index, code, strings in found:
        if slot >= len(strings):
            continue
        language = language_of.get(code)
        value = texts.get(language, default) if language else default
        if strings[slot] == value:
            continue
        key, blob = entries[index]
        entries[index] = (key, gmd_edit(blob, [{"index": slot, "expected": strings[slot], "text": value}]))
        changed.append({"entry": index, "language": language, "strings": len(strings)})
    if not changed:
        return None
    packed = build_pack(entries)
    stored = assets.blob(
        packed,
        {
            "game_path": MESSAGE_PACK,
            "format": PACK_FORMAT,
            "installed_sha256": hashlib.sha256(installed).hexdigest(),
            "tables_changed": changed,
        },
        "asset_archive",
    )
    return {
        "target": MESSAGE_PACK,
        "repacked_archive_id": stored["artifact_id"],
        "continued_from": base[0] if base else None,
        "tables_changed": len(changed),
        "verdict": "clean",
        "new_findings": [],
    }


def check_pack(raw, installed, limit=64):
    """Problems of a message-pack candidate against the installed pack: only text may differ, in few tables."""
    from .assets import gmd_layout

    try:
        new, old = parse_pack(raw), parse_pack(installed)
    except ToolFailure as exc:
        return [str(exc)], []
    if [k for k, _ in new] != [k for k, _ in old]:
        return ["the entry keys differ from the installed pack's"], []
    problems, changed = [], []
    for index, ((_key, a), (_k, b)) in enumerate(zip(new, old, strict=True)):
        if a == b:
            continue
        changed.append(index)
        try:
            _s, strings, labels = gmd_layout(a)
            _s2, before, labels_before = gmd_layout(b)
        except ToolFailure:
            problems.append(f"entry {index} is not a readable text table")
            continue
        if len(strings) != len(before) or labels != labels_before or a[:20] != b[:20]:
            problems.append(f"entry {index} changed in more than its text")
    if len(changed) > limit:
        problems.append(f"{len(changed)} tables changed; at most {limit}")
    return problems, changed
